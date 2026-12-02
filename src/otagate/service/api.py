"""FastAPI REST and Server-Sent Events service for OTA-Gate."""

import csv
import hashlib
import html
import io
import json
import re
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import anyio
import fastapi
import numba
import numpy as np
import pydantic
import yaml
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from otagate.corpus.corpus import Corpus, verify_corpus_baseline_match
from otagate.diff.astmap import ControllerASTMapper
from otagate.diff.gitdiff import changed_files
from otagate.experiments.coverage import run_coverage_report
from otagate.experiments.race import (
    RARE_HAND_FAULT_IDS,
    list_race_faults,
    race,
    run_race_batch,
)
from otagate.experiments.runner import HAND_BRANCHES, ExperimentHarness
from otagate.gate.config import GateConfig
from otagate.gate.engine import Gate
from otagate.gate.evidence import compute_file_hash
from otagate.gate.replay import replay
from otagate.git_refs import (
    RefResolutionError,
    list_release_refs,
    list_repo_refs,
    resolve_git_ref,
)
from otagate.risk.graph import ImpactGraph
from otagate.risk.score import TierConfig, risk
from otagate.service.schemas import (
    SIMULATOR_DISCLAIMER,
    ArtifactFileMeta,
    CoverageComparisonResponse,
    CoverageDict,
    CoverageEvent,
    DiffEvent,
    EvidenceFileItem,
    EvidenceMetadataResponse,
    ExperimentSummaryResponse,
    ExperimentSummaryRow,
    FaultRateStats,
    GateEvent,
    GateRunCreateResponse,
    GateRunRequest,
    GateRunSummary,
    HealthResponse,
    ImpactGraphEdge,
    ImpactGraphNode,
    ImpactGraphResponse,
    NonRareAggregate,
    RaceBatchRequest,
    RaceBatchResponse,
    RaceBatchSeedResult,
    RaceEvent,
    RaceFaultInfo,
    RaceHeadToHead,
    RaceStartRequest,
    RaceStartResponse,
    RaceSummaryEvent,
    RaceTickEvent,
    ReleaseInfo,
    ReplayVerifyResponse,
    RiskEvent,
    ShrunkScenarioResponse,
    StatusResponse,
    TraceResponse,
    VerdictEvent,
)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_TRACE_SERIES = (
    "t",
    "ego_x",
    "lead_x",
    "ego_v",
    "lead_v",
    "gap",
    "decel_cmd",
    "decel_applied",
    "brake_on",
    "a_req",
    "track_ok",
)


def _list_repo_refs(repo_root: Path) -> dict[str, tuple[str, str]]:
    """Return mapping of short ref name -> (commit_sha, subject) for branches, tags, and origin."""
    return list_repo_refs(repo_root)


def _validate_and_resolve_ref(repo_root: Path, ref: str) -> str:
    """Validate ref against repository branches/tags/origin/commits to prevent traversal."""
    try:
        _, sha = resolve_git_ref(repo_root, ref, strict_repo_refs=True)
        return sha
    except RefResolutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _get_git_content(repo_root: Path, rev: str, path: str) -> str:
    """Retrieve file text from git at a given revision."""
    res = subprocess.run(
        ["git", "show", "--end-of-options", f"{rev}:{path}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def _release_group(ref: str) -> str:
    """Classify a release branch name into a display group."""
    short = ref.removeprefix("release/")
    if short.startswith("r00"):
        return "No functional change"
    if short.startswith("auto-"):
        return "Auto-generated faults"
    if re.match(r"^r\d{2}", short):
        return "Hand-made faults"
    return "Other releases"


def _markdown_to_html(md_text: str) -> str:
    """Render simple Markdown text into self-contained HTML without external dependencies."""
    lines = md_text.splitlines()
    out: list[str] = []
    in_list = False
    in_code = False

    def _close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    def _inline(text: str) -> str:
        escaped = html.escape(text)
        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
        return escaped

    for line in lines:
        if line.strip().startswith("```"):
            _close_list()
            if in_code:
                out.append("</code></pre>")
                in_code = False
            else:
                out.append("<pre><code>")
                in_code = True
            continue

        if in_code:
            out.append(html.escape(line))
            continue

        stripped = line.strip()
        if not stripped:
            _close_list()
            continue

        if stripped.startswith("# "):
            _close_list()
            out.append(f"<h1>{_inline(stripped[2:])}</h1>")
        elif stripped.startswith("## "):
            _close_list()
            out.append(f"<h2>{_inline(stripped[3:])}</h2>")
        elif stripped.startswith("### "):
            _close_list()
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
        elif stripped.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(stripped[2:])}</li>")
        else:
            _close_list()
            out.append(f"<p>{_inline(stripped)}</p>")

    _close_list()
    if in_code:
        out.append("</code></pre>")

    body = "\n".join(out)
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>OTA-Gate Limitations</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 16px;"
        "line-height:1.6;color:#14213d;}code{background:#f1f5f9;padding:2px 5px;border-radius:4px;}"
        "pre{background:#0f172a;color:#e2e8f0;padding:12px;border-radius:6px;overflow:auto;}</style>"
        f"</head><body>{body}</body></html>"
    )


@dataclass
class GateRunRecord:
    """In-memory record and synchronization primitives for a background gate run."""

    run_id: str
    base: str
    head: str
    base_sha: str
    head_sha: str
    seed: int
    budget_override: int | None
    pace_ms: int
    full: bool
    status: Literal["running", "completed", "failed"] = "running"
    error: str | None = None
    events: list[GateEvent] = field(default_factory=list)
    condition: threading.Condition = field(default_factory=threading.Condition)
    verdict: Literal["GO", "NO-GO"] | None = None
    tier: int | None = None
    budget: int | None = None
    risk_score: float | None = None
    runs: int = 0
    first_failure_run: int | None = None
    blocks: list[str] = field(default_factory=list)
    coverage: CoverageDict | None = None
    evidence_dir: str | None = None
    elapsed_ms: float | None = None


@dataclass
class RaceRecord:
    """In-memory record and synchronization primitives for a lockstep race."""

    race_id: str
    fault_id: int
    methods: tuple[str, str]
    budget: int
    seeds: tuple[int, int]
    status: Literal["running", "completed", "failed"] = "running"
    error: str | None = None
    events: list[RaceEvent] = field(default_factory=list)
    condition: threading.Condition = field(default_factory=threading.Condition)


class RunManager:
    """Manages active/cached gate runs and loads shared read-only corpus lazily."""

    def __init__(
        self,
        repo_root: Path,
        corpus_path: Path,
        cfg: GateConfig,
        *,
        max_workers: int = 4,
        max_stored_records: int = 64,
    ) -> None:
        self.repo_root = repo_root
        self.corpus_path = corpus_path
        self.cfg = cfg
        self._lock = threading.Lock()
        self._runs: dict[str, GateRunRecord] = {}
        self._races: dict[str, RaceRecord] = {}
        self._cache: dict[tuple[str, str, int, int | None, bool], str] = {}
        self._corpus: Corpus | None = None
        self._harness: ExperimentHarness | None = None
        self._coverage_cache: dict[str, dict[str, float]] | None = None
        self._releases_cache_key: tuple[str, tuple[tuple[str, str], ...]] | None = None
        self._releases_cache_val: list[ReleaseInfo] | None = None
        self._max_stored_records = max(1, max_stored_records)
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, max_workers),
            thread_name_prefix="otagate-api",
        )

    def _prune_completed_runs_locked(self) -> None:
        """Bound in-memory run records by evicting oldest completed/failed entries."""
        while len(self._runs) >= self._max_stored_records:
            victim_id = next(
                (rid for rid, rec in self._runs.items() if rec.status != "running"),
                None,
            )
            if victim_id is None:
                break
            self._runs.pop(victim_id, None)
            stale_keys = [k for k, v in self._cache.items() if v == victim_id]
            for k in stale_keys:
                self._cache.pop(k, None)

    def _prune_completed_races_locked(self) -> None:
        """Bound in-memory race records by evicting oldest completed/failed entries."""
        while len(self._races) >= self._max_stored_records:
            victim_id = next(
                (rid for rid, rec in self._races.items() if rec.status != "running"),
                None,
            )
            if victim_id is None:
                break
            self._races.pop(victim_id, None)

    def get_corpus(self) -> Corpus:
        """Load and cache the baseline scenario corpus in memory."""
        with self._lock:
            if self._corpus is None:
                if not self.corpus_path.exists():
                    raise HTTPException(
                        status_code=503,
                        detail=(
                            f"Corpus file not found: {self.corpus_path}. "
                            f"Build one with: otagate corpus build --out {self.corpus_path}"
                        ),
                    )
                try:
                    self._corpus = Corpus.load(self.corpus_path)
                except (OSError, KeyError, ValueError) as exc:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Unable to load corpus {self.corpus_path}: {exc}",
                    ) from exc
            return self._corpus

    def get(self, run_id: str) -> GateRunRecord | None:
        """Retrieve a gate run record by ID."""
        with self._lock:
            return self._runs.get(run_id)

    def get_harness(self) -> ExperimentHarness:
        """Build and cache the experiment harness backed by compiled release engines."""
        corpus = self.get_corpus()
        automut_path = self.repo_root / "golden" / "automut_screen.json"
        if not automut_path.is_file():
            raise HTTPException(
                status_code=503,
                detail=f"Auto-mutant catalogue not found: {automut_path}",
            )
        with self._lock:
            if self._harness is None:
                self._harness = ExperimentHarness(
                    repo_root=self.repo_root,
                    cache_dir=self.cfg.cache_dir,
                    corpus=corpus,
                    automut_path=automut_path,
                )
            return self._harness

    def get_race(self, race_id: str) -> RaceRecord | None:
        """Retrieve a lockstep race record by ID."""
        with self._lock:
            return self._races.get(race_id)

    def validate_fault_id(self, fault_id: int) -> None:
        """Validate fault_id against configured hand-made and screened auto faults."""
        harness = self.get_harness()
        valid_auto = {101 + i for i in range(len(harness.auto_mutants))}
        if fault_id not in HAND_BRANCHES and fault_id not in valid_auto:
            raise HTTPException(status_code=400, detail=f"Unknown fault_id: {fault_id}")

    def start_race(self, req: RaceStartRequest) -> RaceStartResponse:
        """Start an asynchronous lockstep strategy race emitting SSE ticks."""
        valid_methods = {
            "random",
            "ours",
            "boundary",
            "ours_wrongdiff",
            "ours_1500",
            "suite",
            "search",
        }
        for method in req.methods:
            if method not in valid_methods:
                raise HTTPException(status_code=400, detail=f"Unknown strategy: {method}")
        self.validate_fault_id(req.fault_id)
        corpus = self.get_corpus()
        harness = self.get_harness()

        race_id = uuid.uuid4().hex[:12]
        record = RaceRecord(
            race_id=race_id,
            fault_id=req.fault_id,
            methods=req.methods,
            budget=req.budget,
            seeds=req.seeds,
        )
        with self._lock:
            self._prune_completed_races_locked()
            self._races[race_id] = record

        self._executor.submit(self._execute_race, record, corpus, harness)
        return RaceStartResponse(race_id=race_id, status="running")

    def _execute_race(
        self,
        record: RaceRecord,
        corpus: Corpus,
        harness: ExperimentHarness,
    ) -> None:
        """Execute lockstep race generator and publish serialized SSE events."""
        try:
            for raw_evt in race(
                fault_id=record.fault_id,
                corpus=corpus,
                harness=harness,
                methods=record.methods,
                budget=record.budget,
                seeds=record.seeds,
            ):
                evt: RaceEvent
                if raw_evt["type"] == "race_summary":
                    evt = RaceSummaryEvent(**raw_evt)
                else:
                    evt = RaceTickEvent(**raw_evt)
                with record.condition:
                    record.events.append(evt)
                    record.condition.notify_all()
            with record.condition:
                record.status = "completed"
                record.condition.notify_all()
        except Exception as exc:  # noqa: BLE001
            with record.condition:
                record.status = "failed"
                record.error = str(exc)
                record.condition.notify_all()

    def get_coverage_comparison(self) -> dict[str, dict[str, float]]:
        """Compute and cache empirical scenario coverage comparison (random vs ours)."""
        corpus = self.get_corpus()
        harness = self.get_harness()
        with self._lock:
            if self._coverage_cache is not None:
                return self._coverage_cache
        report = run_coverage_report(corpus=corpus, engine_baseline=harness.engine_baseline)
        with self._lock:
            self._coverage_cache = report
        return report

    def list_releases(self) -> list[ReleaseInfo]:
        """List release branches with diffed blocks and risk score against baseline."""
        refs = _list_repo_refs(self.repo_root)
        if "baseline" in refs:
            base_ref = "baseline"
            base_sha = refs["baseline"][0]
        elif "main" in refs:
            base_ref = "main"
            base_sha = refs["main"][0]
        else:
            return []

        release_items = list_release_refs(self.repo_root)
        cache_key = (base_sha, tuple((r, sha) for r, sha, _ in release_items))
        with self._lock:
            if self._releases_cache_key == cache_key and self._releases_cache_val is not None:
                return self._releases_cache_val

        mapper = ControllerASTMapper(self.cfg.blocks_yaml)
        graph = ImpactGraph(self.cfg.impact_graph_yaml)
        tier_config = TierConfig.from_yaml(self.cfg.tiers_yaml)

        results: list[ReleaseInfo] = []
        for ref, sha, subject in release_items:
            cf = changed_files(self.repo_root, base=base_sha, head=sha)
            old_srcs: dict[str, str] = {}
            new_srcs: dict[str, str] = {}
            for fc in cf:
                if fc.path.endswith(".py"):
                    try:
                        old_srcs[fc.path] = _get_git_content(self.repo_root, base_sha, fc.path)
                    except subprocess.CalledProcessError:
                        old_srcs[fc.path] = ""
                    try:
                        new_srcs[fc.path] = _get_git_content(self.repo_root, sha, fc.path)
                    except subprocess.CalledProcessError:
                        new_srcs[fc.path] = ""

            map_res = mapper.map_changes(cf, old_srcs, new_srcs)
            risk_res = risk(
                blocks=map_res.blocks,
                graph=graph,
                tier_config=tier_config,
                unmapped=map_res.unmapped,
                is_non_functional=map_res.is_non_functional,
            )
            results.append(
                ReleaseInfo(
                    ref=ref,
                    sha=sha[:12],
                    subject=subject or f"Diff against {base_ref}",
                    blocks=sorted(map_res.blocks),
                    score=risk_res.score,
                    tier=risk_res.tier,
                    budget=risk_res.budget,
                    group=_release_group(ref),
                )
            )

        with self._lock:
            self._releases_cache_key = cache_key
            self._releases_cache_val = results
        return results

    def start_run(
        self,
        req: GateRunRequest,
        fresh: bool = False,
    ) -> GateRunCreateResponse:
        """Start or return a cached gate run in a background worker thread."""
        base_sha = _validate_and_resolve_ref(self.repo_root, req.base)
        head_sha = _validate_and_resolve_ref(self.repo_root, req.head)
        try:
            base_ctrl_src = _get_git_content(self.repo_root, base_sha, "firmware/aeb/controller.py")
        except subprocess.CalledProcessError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Base ref {req.base!r} does not contain firmware/aeb/controller.py",
            ) from exc

        base_ctrl_hash = hashlib.sha256(base_ctrl_src.encode("utf-8")).hexdigest()
        corpus = self.get_corpus()
        try:
            verify_corpus_baseline_match(
                corpus,
                corpus_path=self.corpus_path,
                repo_root=self.repo_root,
                base_ref_label=req.base,
                base_ctrl_hash=base_ctrl_hash,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        cache_key = (base_sha, head_sha, req.seed, req.budget, req.full)
        with self._lock:
            if not fresh and cache_key in self._cache:
                existing_id = self._cache[cache_key]
                existing = self._runs.get(existing_id)
                if existing is not None and existing.status in ("running", "completed"):
                    return GateRunCreateResponse(
                        gate_run_id=existing_id,
                        status=existing.status,
                        cached=True,
                    )

            self._prune_completed_runs_locked()
            run_id = uuid.uuid4().hex[:12]
            record = GateRunRecord(
                run_id=run_id,
                base=req.base,
                head=req.head,
                base_sha=base_sha,
                head_sha=head_sha,
                seed=req.seed,
                budget_override=req.budget,
                pace_ms=req.pace_ms,
                full=req.full,
            )
            self._runs[run_id] = record
            self._cache[cache_key] = run_id

        self._executor.submit(self._execute_run, record, corpus)

        return GateRunCreateResponse(
            gate_run_id=run_id,
            status="running",
            cached=False,
        )

    def _execute_run(self, record: GateRunRecord, corpus: Corpus) -> None:
        """Execute Gate.run in background and stream events into the record buffer."""
        t0 = time.perf_counter()
        try:
            gate = Gate(
                repo=self.repo_root,
                corpus_path=self.corpus_path,
                cfg=self.cfg,
                corpus=corpus,
            )
            for evt in gate.run(
                base=record.base,
                head=record.head,
                seed=record.seed,
                budget=record.budget_override,
                full=record.full,
                pace_ms=record.pace_ms,
                gate_run_id=record.run_id,
            ):
                with record.condition:
                    record.events.append(evt)
                    if isinstance(evt, DiffEvent):
                        blocks = {b for f in evt.files for b in f.blocks_touched}
                        record.blocks = sorted(blocks)
                    elif isinstance(evt, RiskEvent):
                        record.risk_score = evt.score
                        record.tier = evt.tier
                        record.budget = evt.budget
                    elif isinstance(evt, CoverageEvent):
                        record.coverage = evt.coverage
                        record.runs = evt.coverage.runs
                    elif isinstance(evt, VerdictEvent):
                        record.verdict = evt.verdict
                        record.runs = evt.runs
                        record.first_failure_run = evt.first_failure_run
                        record.evidence_dir = evt.evidence_dir
                    record.condition.notify_all()

            with record.condition:
                record.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                record.status = "completed"
                record.condition.notify_all()
        except Exception as exc:  # noqa: BLE001
            with record.condition:
                record.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                record.status = "failed"
                record.error = str(exc)
                record.condition.notify_all()


def create_app(
    repo_root: Path | str | None = None,
    corpus_path: Path | str | None = None,
    cfg: GateConfig | None = None,
) -> FastAPI:
    """Construct and configure the OTA-Gate FastAPI application."""
    root = (
        Path(repo_root).resolve()
        if repo_root is not None
        else Path(__file__).resolve().parent.parent.parent.parent
    )
    resolved_cfg = cfg if cfg is not None else GateConfig.load_default(root)
    resolved_corpus = (
        Path(corpus_path).resolve()
        if corpus_path is not None
        else (root / "golden" / "corpus.npz").resolve()
    )

    manager = RunManager(repo_root=root, corpus_path=resolved_corpus, cfg=resolved_cfg)

    application = FastAPI(
        title="OTA-Gate API",
        description="Diff-driven safety gate REST and Server-Sent Events service.",
        version="0.1.0",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.manager = manager

    def _resolve_evidence_dir(evidence_id: str) -> Path:
        if not _SAFE_ID_RE.match(evidence_id):
            raise HTTPException(status_code=400, detail=f"Invalid evidence id: {evidence_id!r}")

        ev_root = resolved_cfg.evidence_dir.resolve()
        rec = manager.get(evidence_id)
        if rec is not None and rec.evidence_dir is not None:
            cand = Path(rec.evidence_dir).resolve()
            if cand.is_dir() and cand.is_relative_to(ev_root):
                return cand

        direct = (ev_root / evidence_id).resolve()
        if direct.is_dir() and direct.is_relative_to(ev_root):
            return direct

        if ev_root.is_dir():
            suffix = f"-{evidence_id}"
            for entry in ev_root.iterdir():
                if entry.is_dir() and entry.name.endswith(suffix):
                    resolved = entry.resolve()
                    if resolved.is_relative_to(ev_root):
                        return resolved

        raise HTTPException(status_code=404, detail=f"Evidence pack not found: {evidence_id}")

    @application.get("/api/health", response_model=HealthResponse)
    def get_health() -> HealthResponse:
        corpus_hash: str | None = None
        if resolved_corpus.is_file():
            corpus_hash = getattr(application.state, "corpus_hash", None)
            if corpus_hash is None:
                corpus_hash = compute_file_hash(resolved_corpus)
                application.state.corpus_hash = corpus_hash

        baseline_sha: str | None = getattr(application.state, "baseline_sha", None)
        if baseline_sha is None:
            try:
                refs = _list_repo_refs(root)
            except (subprocess.CalledProcessError, OSError):
                refs = {}
            if "baseline" in refs:
                baseline_sha = refs["baseline"][0]
            elif "main" in refs:
                baseline_sha = refs["main"][0]
            application.state.baseline_sha = baseline_sha

        return HealthResponse(
            status="ok",
            simulator_label=SIMULATOR_DISCLAIMER,
            versions={
                "otagate": "0.1.0",
                "python": sys.version.split()[0],
                "numpy": np.__version__,
                "numba": numba.__version__,
                "fastapi": fastapi.__version__,
                "pydantic": pydantic.__version__,
            },
            corpus_available=resolved_corpus.is_file(),
            corpus_hash=corpus_hash,
            baseline_sha=baseline_sha,
            repo_root=root.as_posix(),
        )

    @application.get("/api/releases", response_model=list[ReleaseInfo])
    def get_releases() -> list[ReleaseInfo]:
        return manager.list_releases()

    @application.post("/api/gate/runs", response_model=GateRunCreateResponse)
    def create_gate_run(
        req: GateRunRequest,
        fresh: bool = Query(default=False, description="Bypass cached result for same inputs"),
    ) -> GateRunCreateResponse:
        return manager.start_run(req, fresh=fresh)

    @application.get("/api/gate/runs/{run_id}", response_model=GateRunSummary)
    def get_gate_run(run_id: str) -> GateRunSummary:
        rec = manager.get(run_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Gate run not found: {run_id}")
        evidence_id = Path(rec.evidence_dir).name if rec.evidence_dir else None
        return GateRunSummary(
            gate_run_id=rec.run_id,
            status=rec.status,
            base=rec.base,
            head=rec.head,
            base_sha=rec.base_sha,
            head_sha=rec.head_sha,
            seed=rec.seed,
            verdict=rec.verdict,
            tier=rec.tier,
            budget=rec.budget,
            risk_score=rec.risk_score,
            runs=rec.runs,
            first_failure_run=rec.first_failure_run,
            blocks=rec.blocks,
            coverage=rec.coverage,
            evidence_dir=rec.evidence_dir,
            evidence_id=evidence_id,
            elapsed_ms=rec.elapsed_ms,
            simulator_label=SIMULATOR_DISCLAIMER,
            error=rec.error,
        )

    def _stream_record_events(
        rec: Any,
        request: Request,
        terminal_cls: type[Any],
    ) -> StreamingResponse:
        """Stream ordered Pydantic event models over SSE with Last-Event-ID resume."""
        start_idx = 0
        last_id_hdr = request.headers.get("last-event-id")
        if last_id_hdr is not None:
            try:
                start_idx = int(last_id_hdr) + 1
            except ValueError:
                start_idx = 0

        def _wait_for_events(cursor: int) -> tuple[list[tuple[int, Any]], str, str | None]:
            with rec.condition:
                while len(rec.events) <= cursor and rec.status == "running":
                    rec.condition.wait(timeout=0.25)
                batch = [(i, rec.events[i]) for i in range(cursor, len(rec.events))]
                return batch, rec.status, rec.error

        async def event_generator() -> AsyncIterator[str]:
            cursor = max(0, start_idx)
            while True:
                if await request.is_disconnected():
                    break

                batch, status, err = await anyio.to_thread.run_sync(_wait_for_events, cursor)
                if await request.is_disconnected():
                    break
                saw_terminal = False
                for idx, evt in batch:
                    cursor = idx + 1
                    payload = evt.model_dump_json()
                    yield f"id: {idx}\ndata: {payload}\n\n"
                    if isinstance(evt, terminal_cls):
                        saw_terminal = True

                if saw_terminal:
                    break

                if status == "failed":
                    err_payload = json.dumps({"type": "error", "detail": err or "Run failed"})
                    yield f"event: error\ndata: {err_payload}\n\n"
                    break

                if status == "completed" and cursor >= len(rec.events):
                    break

        headers = {
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
        return StreamingResponse(event_generator(), media_type="text/event-stream", headers=headers)

    @application.get(
        "/api/gate/runs/{run_id}/events",
        responses={200: {"model": GateEvent}},
    )
    async def stream_gate_events(run_id: str, request: Request) -> StreamingResponse:
        rec = manager.get(run_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Gate run not found: {run_id}")
        return _stream_record_events(rec, request, VerdictEvent)

    @application.post("/api/gate/runs/{run_id}/verify", response_model=ReplayVerifyResponse)
    def verify_gate_run(
        run_id: str,
        counterexample: int = Query(default=1, ge=1),
    ) -> ReplayVerifyResponse:
        rec = manager.get(run_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Gate run not found: {run_id}")
        if rec.status == "running":
            raise HTTPException(status_code=409, detail="Gate run is still in progress")
        if rec.evidence_dir is None:
            raise HTTPException(status_code=400, detail="Gate run produced no evidence directory")

        ev_path = Path(rec.evidence_dir)
        ce_scenario = ev_path / "counterexamples" / str(counterexample) / "scenario.json"
        if rec.verdict == "GO" and not ce_scenario.exists():
            return ReplayVerifyResponse(
                success=True,
                status="NO_COUNTEREXAMPLE",
                counterexample_index=0,
                differences=[],
                details={"note": "GO verdict produced no counterexamples to replay."},
            )

        res = replay(ev_path, counterexample_index=counterexample, repo_root=root)
        return ReplayVerifyResponse(
            success=res.success,
            status=res.status,
            counterexample_index=res.counterexample_index,
            differences=res.differences,
            details=res.details,
        )

    @application.get("/api/evidence/{evidence_id}/report")
    def get_evidence_report(evidence_id: str) -> HTMLResponse:
        ev_dir = _resolve_evidence_dir(evidence_id)
        report_file = ev_dir / "report.html"
        if not report_file.is_file():
            raise HTTPException(status_code=404, detail="report.html not found in evidence pack")
        return HTMLResponse(content=report_file.read_text(encoding="utf-8"))

    @application.get("/api/evidence/{evidence_id}/download")
    def download_evidence_zip(evidence_id: str) -> Response:
        ev_dir = _resolve_evidence_dir(evidence_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(ev_dir.rglob("*")):
                if file_path.is_file():
                    arcname = file_path.relative_to(ev_dir).as_posix()
                    zf.write(file_path, arcname=arcname)
        buf.seek(0)
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{ev_dir.name}.zip"'},
        )

    @application.get("/api/evidence/{evidence_id}/files", response_model=EvidenceMetadataResponse)
    def get_evidence_files(evidence_id: str) -> EvidenceMetadataResponse:
        ev_dir = _resolve_evidence_dir(evidence_id)
        files = [
            EvidenceFileItem(
                path=file_path.relative_to(ev_dir).as_posix(),
                size_bytes=file_path.stat().st_size,
            )
            for file_path in sorted(ev_dir.rglob("*"))
            if file_path.is_file()
        ]
        prov: dict[str, Any] = {}
        prov_file = ev_dir / "provenance.json"
        if prov_file.is_file():
            with open(prov_file, encoding="utf-8") as f:
                prov = json.load(f)

        repro_md = ""
        repro_cmds: list[str] = []
        repro_file = ev_dir / "REPRODUCE.md"
        rel_pack = f"evidence/{ev_dir.name}"
        if repro_file.is_file():
            raw_md = repro_file.read_text(encoding="utf-8")
            repro_md = re.sub(r"otagate replay \S+", f"otagate replay {rel_pack}", raw_md)
            repro_md = re.sub(
                r"replay\(['\"][^'\"]+['\"]",
                f"replay('{rel_pack}'",
                repro_md,
            )
            for line in repro_md.splitlines():
                stripped = line.strip()
                if stripped.startswith(("otagate replay ", "otagate gate ")):
                    repro_cmds.append(stripped)

        return EvidenceMetadataResponse(
            evidence_id=ev_dir.name,
            files=files,
            provenance=prov,
            reproduce_md=repro_md,
            reproduce_commands=repro_cmds,
        )

    @application.get("/api/evidence/{evidence_id}/shrunk", response_model=ShrunkScenarioResponse)
    def get_evidence_shrunk(
        evidence_id: str,
        n: int = Query(default=1, ge=1),
    ) -> ShrunkScenarioResponse:
        ev_dir = _resolve_evidence_dir(evidence_id)
        shrunk_path = ev_dir / "counterexamples" / str(n) / "shrunk.json"
        if not shrunk_path.is_file():
            return ShrunkScenarioResponse(exists=False, counterexample_index=n, data=None)
        with open(shrunk_path, encoding="utf-8") as f:
            shrunk_data = json.load(f)
        return ShrunkScenarioResponse(exists=True, counterexample_index=n, data=shrunk_data)

    @application.get("/api/evidence/{evidence_id}/trace", response_model=TraceResponse)
    def get_evidence_trace(
        evidence_id: str,
        n: int = Query(default=1, ge=1),
        role: Literal["baseline", "candidate", "coast"] = Query(default="candidate"),
        full: int = Query(default=0),
    ) -> TraceResponse:
        ev_dir = _resolve_evidence_dir(evidence_id)
        ce_dir = ev_dir / "counterexamples" / str(n)
        npz_path = ce_dir / f"{role}.npz"
        if not npz_path.is_file():
            raise HTTPException(status_code=404, detail=f"Trace file not found: {role}.npz")

        data = np.load(npz_path)
        full_length = len(data["t"])
        use_full = bool(full)
        if not use_full and full_length > 600:
            indices = np.linspace(0, full_length - 1, 600, dtype=int)
            downsampled = True
        else:
            indices = np.arange(full_length, dtype=int)
            downsampled = False

        series_dict: dict[str, list[Any]] = {}
        for key in _TRACE_SERIES:
            arr = data[key][indices]
            if key in ("brake_on", "track_ok"):
                series_dict[key] = [int(v) for v in arr]
            else:
                series_dict[key] = [float(v) for v in arr]

        scalars: dict[str, Any] = {}
        scen_file = ce_dir / "scenario.json"
        if scen_file.is_file():
            with open(scen_file, encoding="utf-8") as f:
                ce_meta = json.load(f)
            role_meta = ce_meta.get(role, {})
            scalars["min_gap"] = role_meta.get("min_gap")
            scalars["collided"] = role_meta.get("collided")
            scalars["impact"] = role_meta.get("impact")
            scalars["peak_decel"] = role_meta.get("peak_decel")

        return TraceResponse(
            role=role,
            counterexample_index=n,
            length=len(indices),
            full_length=full_length,
            downsampled=downsampled,
            simulator_label=SIMULATOR_DISCLAIMER,
            t=series_dict["t"],
            ego_x=series_dict["ego_x"],
            lead_x=series_dict["lead_x"],
            ego_v=series_dict["ego_v"],
            lead_v=series_dict["lead_v"],
            gap=series_dict["gap"],
            decel_cmd=series_dict["decel_cmd"],
            decel_applied=series_dict["decel_applied"],
            brake_on=series_dict["brake_on"],
            a_req=series_dict["a_req"],
            track_ok=series_dict["track_ok"],
            min_gap=scalars.get("min_gap"),
            collided=scalars.get("collided"),
            impact=scalars.get("impact"),
            peak_decel=scalars.get("peak_decel"),
        )

    @application.get("/api/impact-graph", response_model=ImpactGraphResponse)
    def get_impact_graph() -> ImpactGraphResponse:
        with open(resolved_cfg.impact_graph_yaml, encoding="utf-8") as f:
            ig_data = yaml.safe_load(f)
        with open(resolved_cfg.blocks_yaml, encoding="utf-8") as f:
            blk_data = yaml.safe_load(f)

        nodes: list[ImpactGraphNode] = []
        seen_ids: set[str] = set()

        for b_id, b_info in blk_data.get("blocks", {}).items():
            nodes.append(
                ImpactGraphNode(
                    id=b_id,
                    kind="block",
                    label=b_id,
                    description=b_info.get("description"),
                )
            )
            seen_ids.add(b_id)

        reqs = ig_data.get("requirements", {})
        criticalities: dict[str, int] = {}
        for r_id, r_info in reqs.items():
            crit = int(r_info["criticality"])
            criticalities[r_id] = crit
            nodes.append(
                ImpactGraphNode(
                    id=r_id,
                    kind="requirement",
                    label=r_info.get("name", r_id),
                    description=r_info.get("description"),
                    criticality=crit,
                )
            )
            seen_ids.add(r_id)

        for h_id, h_info in ig_data.get("hazards", {}).items():
            nodes.append(
                ImpactGraphNode(
                    id=h_id,
                    kind="hazard",
                    label=h_info.get("name", h_id),
                    severity=h_info.get("severity"),
                )
            )
            seen_ids.add(h_id)

        edges: list[ImpactGraphEdge] = []
        for edge in ig_data.get("edges", []):
            u, v = edge["from"], edge["to"]
            edges.append(ImpactGraphEdge(source=u, target=v))
            for node_id in (u, v):
                if node_id not in seen_ids:
                    nodes.append(ImpactGraphNode(id=node_id, kind="signal", label=node_id))
                    seen_ids.add(node_id)

        return ImpactGraphResponse(
            nodes=nodes,
            edges=edges,
            criticalities=criticalities,
        )

    @application.get("/api/experiments/summary", response_model=ExperimentSummaryResponse)
    def get_experiments_summary() -> ExperimentSummaryResponse:
        results_dir = root / "results"
        summary_csv = results_dir / "summary.csv"
        if not summary_csv.is_file():
            raise HTTPException(
                status_code=404,
                detail="Experiment summary file not found at results/summary.csv",
            )

        rows: list[ExperimentSummaryRow] = []
        with open(summary_csv, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append(
                    ExperimentSummaryRow(
                        set=row["set"],
                        N=int(row["N"]),
                        method=row["method"],
                        rate=float(row["rate"]),
                        lo=float(row["lo"]),
                        hi=float(row["hi"]),
                    )
                )

        files_meta: list[ArtifactFileMeta] = []

        def _record_meta(p: Path) -> None:
            stat = p.stat()
            files_meta.append(
                ArtifactFileMeta(
                    path=p.relative_to(root).as_posix(),
                    sha256=compute_file_hash(p),
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                )
            )

        _record_meta(summary_csv)

        stream_data: dict[str, Any] | None = None
        stream_json = results_dir / "stream.json"
        if stream_json.is_file():
            with open(stream_json, encoding="utf-8") as f:
                stream_data = json.load(f)
            _record_meta(stream_json)

        sens_data: dict[str, Any] | None = None
        sens_json = results_dir / "sensitivity.json"
        if sens_json.is_file():
            with open(sens_json, encoding="utf-8") as f:
                sens_data = json.load(f)
            _record_meta(sens_json)

        non_rare_summary: list[NonRareAggregate] = []
        fault_stats: dict[str, FaultRateStats] = {}
        results_json = results_dir / "results.json"
        automut_json = root / "golden" / "automut_screen.json"
        if results_json.is_file() and automut_json.is_file():
            with open(results_json, encoding="utf-8") as f:
                raw_results: list[dict[str, Any]] = json.load(f)
            with open(automut_json, encoding="utf-8") as f:
                auto_all: list[dict[str, Any]] = json.load(f)
            kept_auto = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]
            auto_ids = {101 + i for i in range(len(kept_auto))}
            auto_rare = {
                101 + i for i, m in enumerate(kept_auto) if float(m.get("screen_rate", 0)) < 0.01
            }
            hand_common = set(range(1, 13)) - set(RARE_HAND_FAULT_IDS)
            auto_common = auto_ids - auto_rare

            def _subset_rate(fids: set[int], method: str, budget_n: int) -> float:
                matching = [
                    r for r in raw_results if r["method"] == method and int(r["mut"]) in fids
                ]
                if not matching:
                    return 0.0
                hits = sum(
                    1 for r in matching if r["first"] is not None and int(r["first"]) <= budget_n
                )
                return round(hits / len(matching), 6)

            for s_id, s_label, fset in (
                ("hand_common", "Non-rare hand-made faults", hand_common),
                ("auto_common", "Non-rare held-out faults", auto_common),
            ):
                non_rare_summary.append(
                    NonRareAggregate(
                        set_id=s_id,
                        label=s_label,
                        fault_count=len(fset),
                        budget=100,
                        rates={
                            m: _subset_rate(fset, m, 100)
                            for m in ("random", "ours", "ours_wrongdiff", "search")
                        },
                    )
                )

            all_fids = sorted(set(range(1, 13)) | auto_ids)
            for fid in all_fids:
                fset = {fid}
                fault_stats[str(fid)] = FaultRateStats(
                    fault_id=fid,
                    rare=(fid in RARE_HAND_FAULT_IDS) or (fid in auto_rare),
                    n100_ours=_subset_rate(fset, "ours", 100),
                    n100_random=_subset_rate(fset, "random", 100),
                    n500_ours=_subset_rate(fset, "ours", 500),
                    n500_random=_subset_rate(fset, "random", 500),
                )

        return ExperimentSummaryResponse(
            summary_rows=rows,
            non_rare_summary=non_rare_summary,
            fault_stats=fault_stats,
            stream=stream_data,
            sensitivity=sens_data,
            files=files_meta,
            simulator_label=SIMULATOR_DISCLAIMER,
        )

    @application.get("/api/experiments/faults", response_model=list[RaceFaultInfo])
    def get_race_faults() -> list[RaceFaultInfo]:
        harness = manager.get_harness()
        return [RaceFaultInfo(**item) for item in list_race_faults(harness)]

    @application.post("/api/experiments/race", response_model=RaceStartResponse)
    def start_strategy_race(req: RaceStartRequest) -> RaceStartResponse:
        return manager.start_race(req)

    @application.get(
        "/api/experiments/race/{race_id}/events",
        responses={200: {"model": RaceEvent}},
    )
    async def stream_race_events(race_id: str, request: Request) -> StreamingResponse:
        rec = manager.get_race(race_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Race not found: {race_id}")
        return _stream_record_events(rec, request, RaceSummaryEvent)

    @application.post("/api/experiments/race/batch", response_model=RaceBatchResponse)
    async def execute_race_batch(req: RaceBatchRequest) -> RaceBatchResponse:
        manager.validate_fault_id(req.fault_id)
        valid_methods = {
            "random",
            "ours",
            "boundary",
            "ours_wrongdiff",
            "ours_1500",
            "suite",
            "search",
        }
        for method in req.methods:
            if method not in valid_methods:
                raise HTTPException(status_code=400, detail=f"Unknown strategy: {method}")
        corpus = manager.get_corpus()
        harness = manager.get_harness()

        def _run() -> RaceBatchResponse:
            t0 = time.perf_counter()
            out = run_race_batch(
                fault_id=req.fault_id,
                corpus=corpus,
                harness=harness,
                methods=req.methods,
                budget=req.budget,
                n_seeds=req.n_seeds,
                seed_start=req.seed_start,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return RaceBatchResponse(
                fault_id=out["fault_id"],
                methods=out["methods"],
                budget=out["budget"],
                n_seeds=out["n_seeds"],
                elapsed_ms=elapsed_ms,
                results=[RaceBatchSeedResult(**r) for r in out["results"]],
                caught_rate=out["caught_rate"],
                median_runs=out["median_runs"],
                head_to_head=RaceHeadToHead(**out["head_to_head"]),
                simulator_label=SIMULATOR_DISCLAIMER,
            )

        return await anyio.to_thread.run_sync(_run)

    @application.get("/api/experiments/coverage", response_model=CoverageComparisonResponse)
    async def get_experiment_coverage() -> CoverageComparisonResponse:
        methods_cov = await anyio.to_thread.run_sync(manager.get_coverage_comparison)
        return CoverageComparisonResponse(
            methods=methods_cov,
            simulator_label=SIMULATOR_DISCLAIMER,
        )

    @application.get("/api/status", response_model=StatusResponse)
    def get_status() -> StatusResponse:
        status_path = root / "docs" / "STATUS.yaml"
        if not status_path.is_file():
            raise HTTPException(status_code=404, detail="docs/STATUS.yaml not found")
        with open(status_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return StatusResponse(
            implemented=[str(x) for x in data.get("implemented", [])],
            planned=[str(x) for x in data.get("planned", [])],
            source_file="docs/STATUS.yaml",
        )

    @application.get("/api/limitations")
    def get_limitations() -> HTMLResponse:
        lim_path = root / "LIMITATIONS.md"
        if not lim_path.is_file():
            raise HTTPException(status_code=404, detail="LIMITATIONS.md not found")
        return HTMLResponse(content=_markdown_to_html(lim_path.read_text(encoding="utf-8")))

    dist_dir = (root / "web" / "dist").resolve()
    if not (dist_dir.is_dir() and (dist_dir / "index.html").is_file()):
        bundled_dist = (Path(__file__).resolve().parent.parent / "web_dist").resolve()
        if bundled_dist.is_dir() and (bundled_dist / "index.html").is_file():
            dist_dir = bundled_dist
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API endpoint not found")
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                if candidate.is_file() and candidate.is_relative_to(dist_dir):
                    return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return application


app = create_app()
