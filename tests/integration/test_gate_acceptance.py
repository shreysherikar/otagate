"""Integration tests asserting Phase 4 gate acceptance criteria."""

import re
from pathlib import Path

import pytest

from otagate.gate import Gate, replay
from otagate.service.schemas import VerdictEvent

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"


@pytest.fixture(scope="module")
def gate():
    return Gate(repo=REPO_ROOT, corpus_path=CORPUS_PATH)


def test_golden_anchor_r11_reproduction(gate):
    """Verify release/r11 with seed 1 produces NO-GO at run 39 matching Section 4.9 golden anchor."""
    events = list(gate.run("baseline", "release/r11-lowgrip-trigger-floor", seed=1))
    verdict_evts = [e for e in events if isinstance(e, VerdictEvent)]
    assert len(verdict_evts) == 1
    verdict = verdict_evts[0]

    assert verdict.verdict == "NO-GO"
    assert verdict.first_failure_run == 39
    assert verdict.runs == 39

    # Verify run 39 payload
    run_39 = next(e for e in events if getattr(e, "index", None) == 39)
    sc = run_39.scenario

    # Golden anchor: v0=56.571, gap0=24.312, vl_frac=0.337, a_lead=3.088, mu=0.415, lat=0.673, sigma=0.21, p_drop=0.208
    assert abs(sc["v0"] - 56.571) < 1e-2
    assert abs(sc["gap0"] - 24.312) < 1e-2
    assert abs(sc["vl_frac"] - 0.337) < 1e-2
    assert abs(sc["a_lead"] - 3.088) < 1e-2
    assert abs(sc["mu"] - 0.415) < 1e-2
    assert abs(sc["lat"] - 0.673) < 1e-2
    assert abs(sc["sigma"] - 0.210) < 1e-2
    assert abs(sc["p_drop"] - 0.208) < 1e-2

    # Baseline min_gap ~1.07 (no collision), candidate impact ~3.42 m/s
    assert abs(run_39.baseline.min_gap - 1.07) < 0.05
    assert not run_39.baseline.collided
    assert run_39.candidate.collided
    assert abs(run_39.candidate.impact - 3.42) < 0.05

    # Check evidence directory structure
    ev_dir = Path(verdict.evidence_dir)
    assert ev_dir.exists()
    assert (ev_dir / "verdict.json").exists()
    assert (ev_dir / "diff.patch").exists()
    assert (ev_dir / "impact.json").exists()
    assert (ev_dir / "runs.jsonl").exists()
    assert (ev_dir / "provenance.json").exists()
    assert (ev_dir / "REPRODUCE.md").exists()
    assert (ev_dir / "report.html").exists()

    ce_dir = ev_dir / "counterexamples" / "1"
    assert ce_dir.exists()
    assert (ce_dir / "scenario.json").exists()
    assert (ce_dir / "baseline.npz").exists()
    assert (ce_dir / "candidate.npz").exists()
    assert (ce_dir / "coast.npz").exists()
    assert (ce_dir / "plot.svg").exists()
    assert (ce_dir / "shrunk.json").exists()

    # Verify report.html has no external URLs
    html_content = (ev_dir / "report.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html_content), (
        "report.html must contain no external network links"
    )

    # Verify replay succeeds
    res_replay = replay(ev_dir)
    assert res_replay.success is True
    assert res_replay.status == "REPRODUCED"


def test_refactor_r00_produces_go(gate):
    """Verify release/r00 produces GO after exactly 20 runs with zero behaviour differences."""
    events = list(gate.run("baseline", "release/r00-refactor", seed=1))
    verdict_evts = [e for e in events if isinstance(e, VerdictEvent)]
    assert len(verdict_evts) == 1
    verdict = verdict_evts[0]

    assert verdict.verdict == "GO"
    assert verdict.runs == 20
    assert verdict.first_failure_run is None

    cov_evt = [e for e in events if getattr(e, "type", "") == "coverage"][-1]
    assert cov_evt.coverage.behaviour_differed_from_baseline == 0
    assert cov_evt.coverage.runs == 20


def test_replay_does_not_modify_working_tree(gate, tmp_path):
    """Verify that replay works with uncommitted working tree changes without modifying the tree."""
    # Create an evidence pack first by running r11
    events = list(gate.run("baseline", "release/r11-lowgrip-trigger-floor", seed=1))
    verdict = next(e for e in events if isinstance(e, VerdictEvent))
    ev_dir = Path(verdict.evidence_dir)

    # Introduce a dummy uncommitted change in the working tree
    dirty_file = REPO_ROOT / "firmware" / "aeb" / "dirty_test_marker.txt"
    dirty_file.write_text("uncommitted dirty marker", encoding="utf-8")

    try:
        # Run replay
        res = replay(ev_dir, repo_root=REPO_ROOT)
        assert res.success is True
        assert res.status == "REPRODUCED"

        # Assert working tree still has the exact uncommitted dirty file and status
        assert dirty_file.exists()
        assert dirty_file.read_text(encoding="utf-8") == "uncommitted dirty marker"
    finally:
        if dirty_file.exists():
            dirty_file.unlink()
