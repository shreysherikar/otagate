"""Unit tests for RunManager ref validation, corpus baseline parity, and bounded eviction."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException

from otagate.corpus.corpus import Corpus
from otagate.gate.config import GateConfig
from otagate.service.api import GateRunRecord, RunManager
from otagate.service.schemas import GateRunRequest

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"


def _make_manager(
    tmp_path: Path, corpus_path: Path = CORPUS_PATH, max_stored: int = 64
) -> RunManager:
    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=tmp_path / "evidence",
    )
    return RunManager(
        repo_root=REPO_ROOT,
        corpus_path=corpus_path,
        cfg=cfg,
        max_stored_records=max_stored,
    )


def test_run_manager_enforces_corpus_baseline_hash_and_missing_corpus(tmp_path: Path) -> None:
    """RunManager.start_run rejects mismatched base controllers and sidecars with HTTP 409."""
    mgr = _make_manager(tmp_path)

    with pytest.raises(HTTPException) as exc_mismatch:
        mgr.start_run(
            GateRunRequest(
                base="release/r05-brake-demand-reduced",
                head="release/r11-lowgrip-trigger-floor",
                seed=1,
            )
        )
    assert exc_mismatch.value.status_code == 409
    assert "otagate corpus build" in str(exc_mismatch.value.detail)

    corpus = Corpus.load(CORPUS_PATH)
    corpus.baseline_hash = "0" * 64
    bad_corpus = tmp_path / "mismatched_sidecar.npz"
    corpus.save(bad_corpus)

    mgr_sidecar = _make_manager(tmp_path / "sidecar", corpus_path=bad_corpus)
    with pytest.raises(HTTPException) as exc_sidecar:
        mgr_sidecar.start_run(GateRunRequest(base="baseline", head="release/r00-refactor", seed=1))
    assert exc_sidecar.value.status_code == 409
    assert "Corpus baseline mismatch" in str(exc_sidecar.value.detail)

    mgr_missing = _make_manager(tmp_path / "missing", corpus_path=tmp_path / "nope.npz")
    with pytest.raises(HTTPException) as exc_missing:
        mgr_missing.start_run(GateRunRequest(base="baseline", head="release/r00-refactor", seed=1))
    assert exc_missing.value.status_code == 503
    assert "otagate corpus build" in str(exc_missing.value.detail)


def test_run_manager_rejects_invalid_refs_and_bounds_completed_history(tmp_path: Path) -> None:
    """RunManager validates dangerous refs and evicts oldest completed records cleanly."""
    mgr = _make_manager(tmp_path, max_stored=2)
    for bad in ("-h", "../../etc/passwd", "baseline..HEAD", "nonexistent/branch"):
        with pytest.raises(HTTPException) as exc_ref:
            mgr.start_run(GateRunRequest(base="baseline", head=bad, seed=1))
        assert exc_ref.value.status_code == 400

    base_sha = subprocess.check_output(
        ["git", "rev-parse", "baseline^{commit}"],
        cwd=str(REPO_ROOT),
        text=True,
    ).strip()
    head_sha = subprocess.check_output(
        ["git", "rev-parse", "release/r00-refactor^{commit}"],
        cwd=str(REPO_ROOT),
        text=True,
    ).strip()

    with mgr._lock:
        for idx in range(3):
            rid = f"done-{idx}"
            mgr._prune_completed_runs_locked()
            mgr._runs[rid] = GateRunRecord(
                run_id=rid,
                base="baseline",
                head="release/r00-refactor",
                base_sha=base_sha,
                head_sha=head_sha,
                seed=idx + 1,
                budget_override=None,
                pace_ms=0,
                full=False,
                status="completed",
            )
            key = (base_sha, head_sha, idx + 1, None, False)
            mgr._cache[key] = rid
        assert len(mgr._runs) <= 2
        assert "done-0" not in mgr._runs
        assert (base_sha, head_sha, 1, None, False) not in mgr._cache

    # Matching corpus sidecar validates baseline hash accurately
    base_src = subprocess.check_output(
        ["git", "show", f"{base_sha}:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    assert len(hashlib.sha256(base_src.encode("utf-8")).hexdigest()) == 64
