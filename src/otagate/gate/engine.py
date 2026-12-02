"""Gate engine orchestrating diff analysis, risk scoring, simulation, and evidence pack generation."""

import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from otagate.corpus.corpus import HI, LO, Corpus
from otagate.diff.astmap import ControllerASTMapper
from otagate.diff.gitdiff import changed_files, unified_patch
from otagate.gate.config import GateConfig
from otagate.gate.coverage import CoverageTracker
from otagate.gate.evidence import compute_file_hash, write_evidence_pack
from otagate.gate.shrink import shrink_counterexample
from otagate.git_refs import resolve_git_ref
from otagate.risk.graph import ImpactGraph
from otagate.risk.score import TierConfig, risk
from otagate.service.schemas import (
    CoverageEvent,
    DiffEvent,
    DiffFile,
    GateEvent,
    GateStartedEvent,
    ImpactEvent,
    ReachableRequirement,
    RiskEvent,
    RiskTermItem,
    RunEvent,
    RunResultDict,
    StageEvent,
    VerdictEvent,
)
from otagate.sim.build import Engine, build_engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.sim.scenario import Scenario
from otagate.sim.trace import trace
from otagate.strategies.base import schedule_slot

REACH_KIND: dict[str, int] = {
    "ttc_trigger": 0,
    "brake_actuation": 1,
    "track_mgmt": 2,
    "speed_gate": 3,
    "lateral_gate": 3,
    "sensor_filter": 3,
}


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _get_git_content(repo_root: Path, rev: str, path: str) -> str:
    """Retrieve file content from git at a given revision."""
    cmd = ["git", "show", "--end-of-options", f"{rev}:{path}"]
    res = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def _resolve_rev(repo_root: Path, rev: str) -> str:
    """Resolve a git reference or branch name (local or origin fallback) to its commit SHA."""
    _, sha = resolve_git_ref(repo_root, rev)
    return sha


def _reached(x: np.ndarray, seed: int, kind: int, engine_base: Engine) -> bool:
    """Check reach predicate matching legacy aebsim.reached()."""
    if kind == 3:
        return True
    g = engine_base.run_arr(x, seed, role=0)
    if kind == 0:
        return bool(g[4] < 999.0)
    if kind == 1:
        return bool(g[3] > 0.0)
    if kind == 2:
        return bool(x[7] > 0.02)
    return True


class Gate:
    """The complete decision pipeline evaluating safety risk and dynamic regressions."""

    def __init__(
        self,
        repo: Path | str,
        corpus_path: Path | str,
        cfg: GateConfig | None = None,
        corpus: Corpus | None = None,
    ) -> None:
        self.repo = Path(repo).resolve()
        self.corpus_path = Path(corpus_path).resolve()
        self.cfg = cfg if cfg is not None else GateConfig.load_default(self.repo)
        self.corpus = corpus if corpus is not None else Corpus.load(self.corpus_path)
        self._lock = threading.Lock()

    def run(
        self,
        base: str,
        head: str,
        *,
        seed: int = 1,
        budget: int | None = None,
        full: bool = False,
        pace_ms: int = 0,
        gate_run_id: str | None = None,
        pr_base_sha: str | None = None,
        pr_head_sha: str | None = None,
    ) -> Iterator[GateEvent]:
        """Execute the gate pipeline from diff to verdict, emitting structured events.

        Parameters
        ----------
        base : str
            Base git reference (e.g., 'baseline' or commit SHA).
        head : str
            Candidate git reference (e.g., 'release/r11-lowgrip-trigger-floor').
        seed : int, default 1
            RNG seed for scenario selection and candidate exploration.
        budget : int, optional
            Explicit override for scenario budget.
        full : bool, default False
            If True, continue simulation to the end of the budget even after violations.
        pace_ms : int, default 0
            Optional delay in milliseconds between simulation events for UI pacing.
        gate_run_id : str, optional
            Optional caller-supplied run identifier.

        Yields
        ------
        GateEvent
            Streaming sequence of lifecycle and evaluation events.
        """
        with self._lock:
            yield from self._run_pipeline(
                base=base,
                head=head,
                seed=seed,
                budget_override=budget,
                full=full,
                pace_ms=pace_ms,
                gate_run_id=gate_run_id,
                pr_base_sha=pr_base_sha,
                pr_head_sha=pr_head_sha,
            )

    def _run_pipeline(
        self,
        base: str,
        head: str,
        seed: int,
        budget_override: int | None,
        full: bool,
        pace_ms: int,
        gate_run_id: str | None = None,
        pr_base_sha: str | None = None,
        pr_head_sha: str | None = None,
    ) -> Iterator[GateEvent]:
        run_id = gate_run_id if gate_run_id is not None else uuid.uuid4().hex[:12]
        gate_run_id = run_id
        base_sha = _resolve_rev(self.repo, base)
        head_sha = _resolve_rev(self.repo, head)

        # 1. Gate started
        yield GateStartedEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            base=base,
            head=head,
            base_sha=base_sha,
            head_sha=head_sha,
            seed=seed,
            budget_override=budget_override,
        )

        # 2. Stage: diff
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="diff", status="started")

        cf = changed_files(self.repo, base=base_sha, head=head_sha)
        full_patch_text = unified_patch(self.repo, base=base_sha, head=head_sha)
        stream_patch_text = full_patch_text
        truncated_patch = False
        max_patch_bytes = 200 * 1024
        full_patch_bytes = full_patch_text.encode("utf-8")
        if len(full_patch_bytes) > max_patch_bytes:
            stream_patch_text = full_patch_bytes[:max_patch_bytes].decode("utf-8", errors="ignore")
            truncated_patch = True

        old_srcs: dict[str, str] = {}
        new_srcs: dict[str, str] = {}
        for f in cf:
            if f.path.endswith(".py"):
                try:
                    old_srcs[f.path] = _get_git_content(self.repo, base_sha, f.path)
                except subprocess.CalledProcessError:
                    old_srcs[f.path] = ""
                try:
                    new_srcs[f.path] = _get_git_content(self.repo, head_sha, f.path)
                except subprocess.CalledProcessError:
                    new_srcs[f.path] = ""

        mapper = ControllerASTMapper(self.cfg.blocks_yaml)
        map_res = mapper.map_changes(cf, old_srcs, new_srcs)

        diff_files: list[DiffFile] = []
        for f in cf:
            norm_path = f.path.replace("\\", "/")
            touched = (
                sorted(map_res.blocks)
                if norm_path in ("firmware/aeb/controller.py", "controller.py")
                else []
            )
            diff_files.append(
                DiffFile(
                    path=f.path,
                    added=f.added_lines,
                    removed=f.deleted_lines,
                    blocks_touched=touched,
                )
            )

        yield DiffEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            files=diff_files,
            patch=stream_patch_text,
            truncated=truncated_patch,
        )
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="diff", status="done")

        # 3. Stage: impact
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="impact", status="started")

        graph = ImpactGraph(self.cfg.impact_graph_yaml)
        reachable_map = graph.reachable_requirements(map_res.blocks)
        reachable_reqs: list[ReachableRequirement] = []
        for req_id, (dist, via_b) in reachable_map.items():
            crit = graph.requirements[req_id].criticality
            reachable_reqs.append(ReachableRequirement(id=req_id, distance=dist, criticality=crit))

        active_nodes = sorted(set(map_res.blocks) | set(reachable_map.keys()))
        sub_edges = [
            {"source": u, "target": v}
            for u in active_nodes
            for v in graph.adj.get(u, [])
            if v in active_nodes or v in graph.requirements
        ]
        graph_subset = {
            "nodes": [
                {"id": n, "kind": "requirement" if n in graph.requirements else "block"}
                for n in active_nodes
            ],
            "edges": sub_edges,
        }

        blocks_sorted = sorted(map_res.blocks)
        impact_data: dict[str, Any] = {
            "blocks": blocks_sorted,
            "changed_symbols": map_res.changed_symbols,
            "unmapped": map_res.unmapped,
            "reachable_requirements": [r.model_dump() for r in reachable_reqs],
            "graph_subset": graph_subset,
        }

        yield ImpactEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            blocks=blocks_sorted,
            reachable_requirements=reachable_reqs,
            graph_subset=graph_subset,
        )
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="impact", status="done")

        # 4. Stage: risk
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="risk", status="started")

        tier_config = TierConfig.from_yaml(self.cfg.tiers_yaml)
        risk_res = risk(
            blocks=map_res.blocks,
            graph=graph,
            tier_config=tier_config,
            unmapped=map_res.unmapped,
            is_non_functional=map_res.is_non_functional,
        )

        effective_budget = budget_override if budget_override is not None else risk_res.budget

        risk_terms_models = [
            RiskTermItem(
                requirement=t.requirement,
                criticality=t.criticality,
                distance=t.distance,
                via_block=t.via_block,
                contribution=t.contribution,
            )
            for t in risk_res.terms
        ]

        yield RiskEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            score=risk_res.score,
            terms=risk_terms_models,
            tier=risk_res.tier,
            budget=effective_budget,
        )
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="risk", status="done")

        # 5. Stage: select
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="select", status="started")

        # Build simulation engines
        base_controller_src = _get_git_content(self.repo, base_sha, "firmware/aeb/controller.py")
        head_controller_src = _get_git_content(self.repo, head_sha, "firmware/aeb/controller.py")
        engine_base = build_engine(base_controller_src, self.cfg.cache_dir)
        engine_cand = build_engine(head_controller_src, self.cfg.cache_dir)

        # Select reach filter kind
        if not map_res.blocks or map_res.is_non_functional:
            reach_kind = 3
        else:
            # If multiple blocks changed, use block with highest risk score
            best_block = max(
                map_res.blocks,
                key=lambda b: risk({b}, graph, tier_config).score,
            )
            reach_kind = REACH_KIND.get(best_block, 3)

        # Replicate legacy demo.py RNG and pool selection
        rng = np.random.default_rng(seed)
        cb_indices = self.corpus.collision_boundary()
        pool = [
            j
            for j in rng.permutation(cb_indices)
            if _reached(self.corpus.X[j], int(self.corpus.S[j]), reach_kind, engine_base)
        ]
        fa_indices = self.corpus.false_activation_pool(q=0.25)
        fpool = list(rng.permutation(fa_indices))

        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="select", status="done")

        # 6. Stage: simulate & oracle loop
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="simulate", status="started")

        coverage_tracker = CoverageTracker()
        oracle_cfg = OracleConfig.load_default(self.cfg.oracle_yaml)
        counterexamples: list[dict[str, Any]] = []
        run_events: list[RunEvent] = []

        for k in range(effective_budget):
            if pace_ms > 0:
                time.sleep(pace_ms / 1000.0)

            sl = schedule_slot(k)
            if sl == "fa" and fpool:
                jj = fpool.pop()
                x_vec = self.corpus.X[jj]
                s_seed = int(self.corpus.S[jj])
                src_label = "false_activation_probe"
            elif sl == "nm" and pool:
                jj = pool.pop()
                x_vec = self.corpus.X[jj]
                s_seed = int(self.corpus.S[jj])
                src_label = "near_miss"
            else:
                while True:
                    u = rng.random(8)
                    x_vec = LO + (HI - LO) * u
                    s_seed = int(seed * 99991 + k)
                    if _reached(x_vec, s_seed, reach_kind, engine_base):
                        break
                src_label = "fresh"

            scen = Scenario.from_array(x_vec)
            res_base = engine_base.run(scen, s_seed, role=0)
            res_cand = engine_cand.run(scen, s_seed, role=0)
            res_coast = engine_base.run(scen, s_seed, role=-1)

            judgement = judge(scen, res_base, res_cand, res_coast, oracle_cfg)

            req01_app = bool(abs(x_vec[5]) < 1.8)
            req02_app = bool(
                (not res_coast.collided) and (res_coast.min_gap > 5.0 or not req01_app)
            )

            coverage_tracker.record_run(
                scenario=scen,
                source=src_label,
                behaviour_differed=judgement.behaviour_differed,
                req01_applicable=req01_app,
                req02_applicable=req02_app,
            )

            param_dict = {
                name: float(v)
                for name, v in zip(
                    ["v0", "gap0", "vl_frac", "a_lead", "mu", "lat", "sigma", "p_drop"],
                    x_vec,
                    strict=True,
                )
            }

            def _to_run_dict(rr: Any) -> RunResultDict:
                return RunResultDict(
                    min_gap=float(rr.min_gap),
                    collided=bool(rr.collided),
                    impact=float(rr.impact),
                    peak_decel=float(rr.peak_decel),
                    m_trig=float(rr.m_trig),
                    m_gate=float(rr.m_gate),
                    m_lat=float(rr.m_lat),
                )

            run_evt = RunEvent(
                ts=_iso_now(),
                gate_run_id=gate_run_id,
                index=k + 1,
                source=src_label,  # type: ignore[arg-type]
                scenario=param_dict,
                seed=s_seed,
                baseline=_to_run_dict(res_base),
                candidate=_to_run_dict(res_cand),
                coast=_to_run_dict(res_coast),
                req01=judgement.req01,
                req02=judgement.req02,
                violated=judgement.violated,
            )
            run_events.append(run_evt)
            yield run_evt

            # Periodic coverage update (every 10 runs)
            if (k + 1) % 10 == 0:
                yield CoverageEvent(
                    ts=_iso_now(),
                    gate_run_id=gate_run_id,
                    coverage=coverage_tracker.to_schema(),
                )

            if judgement.violated:
                tb = trace(engine_base, scen, s_seed, role=0)
                tc = trace(engine_cand, scen, s_seed, role=0)
                tn = trace(engine_base, scen, s_seed, role=-1)

                shrunk_out = shrink_counterexample(
                    scenario=scen,
                    seed=s_seed,
                    engine_base=engine_base,
                    engine_cand=engine_cand,
                    engine_coast=engine_base,
                    oracle_cfg=oracle_cfg,
                )

                counterexamples.append(
                    {
                        "run": k + 1,
                        "seed": s_seed,
                        "source": src_label,
                        "scenario": param_dict,
                        "baseline": _to_run_dict(res_base).model_dump(),
                        "candidate": _to_run_dict(res_cand).model_dump(),
                        "coast": _to_run_dict(res_coast).model_dump(),
                        "trace_baseline": tb,
                        "trace_candidate": tc,
                        "trace_coast": tn,
                        "shrunk_result": shrunk_out,
                    }
                )

                if not full:
                    break

        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="simulate", status="done")
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="oracle", status="started")
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="oracle", status="done")

        # 7. Stage: verdict
        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="verdict", status="started")

        verdict_str = "NO-GO" if counterexamples else "GO"
        first_failure = counterexamples[0]["run"] if counterexamples else None

        evidence_dir = self.cfg.evidence_dir / f"{head_sha[:8]}-{gate_run_id}"

        # Write evidence pack
        config_paths = {
            "blocks.yaml": self.cfg.blocks_yaml,
            "impact_graph.yaml": self.cfg.impact_graph_yaml,
            "tiers.yaml": self.cfg.tiers_yaml,
            "oracle.yaml": self.cfg.oracle_yaml,
        }
        oracle_thresholds = {
            "impact_tolerance": oracle_cfg.impact_tolerance,
            "lateral_overlap_threshold": oracle_cfg.lateral_overlap_threshold,
            "peak_decel_threshold": oracle_cfg.peak_decel_threshold,
            "safe_coast_min_gap": oracle_cfg.safe_coast_min_gap,
        }

        write_evidence_pack(
            evidence_dir=evidence_dir,
            base_ref=base,
            head_ref=head,
            base_sha=base_sha,
            head_sha=head_sha,
            seed=seed,
            verdict=verdict_str,
            tier=risk_res.tier,
            budget=effective_budget,
            risk_score=risk_res.score,
            risk_terms=[t.model_dump() for t in risk_terms_models],
            diff_files=[df.model_dump() for df in diff_files],
            unified_patch_text=full_patch_text,
            impact_data=impact_data,
            coverage_dict=coverage_tracker.to_schema(),
            run_events=run_events,
            counterexamples=counterexamples,
            corpus_hash=compute_file_hash(self.corpus_path),
            config_paths=config_paths,
            oracle_thresholds=oracle_thresholds,
            pr_base_sha=pr_base_sha,
            pr_head_sha=pr_head_sha,
        )

        yield CoverageEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            coverage=coverage_tracker.to_schema(),
        )

        yield StageEvent(ts=_iso_now(), gate_run_id=gate_run_id, name="verdict", status="done")

        yield VerdictEvent(
            ts=_iso_now(),
            gate_run_id=gate_run_id,
            verdict=verdict_str,  # type: ignore[arg-type]
            runs=len(run_events),
            first_failure_run=first_failure,
            evidence_dir=evidence_dir.as_posix(),
        )
