"""Unit tests for the lockstep strategy race and multi-seed batch harness."""

import json
from pathlib import Path

import pytest

from otagate.corpus.corpus import Corpus
from otagate.experiments.race import list_race_faults, race, run_race, run_race_batch
from otagate.experiments.runner import ExperimentHarness
from otagate.gate.config import GateConfig

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def race_env() -> tuple[Corpus, ExperimentHarness]:
    """Load corpus and experiment harness once for race tests."""
    cfg = GateConfig.load_default(REPO_ROOT)
    corpus = Corpus.load(REPO_ROOT / "golden" / "corpus.npz")
    harness = ExperimentHarness(
        repo_root=REPO_ROOT,
        cache_dir=cfg.cache_dir,
        corpus=corpus,
        automut_path=REPO_ROOT / "golden" / "automut_screen.json",
    )
    return corpus, harness


def test_race_fault_catalogue_lists_hand_and_auto(
    race_env: tuple[Corpus, ExperimentHarness],
) -> None:
    """Fault catalogue exposes 12 hand-made and 26 held-out faults with rarity metadata."""
    _, harness = race_env
    faults = list_race_faults(harness)
    assert len(faults) == 38
    by_id = {f["fault_id"]: f for f in faults}
    assert by_id[11]["rare"] is True
    assert by_id[11]["kind"] == "hand"
    rare_auto = [f for f in faults if f["kind"] == "auto" and f["rare"]]
    assert len(rare_auto) == 7


def test_race_reproducible_and_lockstep_equal_runs(
    race_env: tuple[Corpus, ExperimentHarness],
) -> None:
    """Race yields reproducible ticks and executes equal runs per round until a lane detects."""
    corpus, harness = race_env
    ticks_a, summary_a = run_race(
        fault_id=11,
        corpus=corpus,
        harness=harness,
        methods=("random", "ours"),
        budget=250,
        seeds=(3005, 3005),
    )
    ticks_b, summary_b = run_race(
        fault_id=11,
        corpus=corpus,
        harness=harness,
        methods=("random", "ours"),
        budget=250,
        seeds=(3005, 3005),
    )

    assert ticks_a == ticks_b
    assert summary_a == summary_b
    assert summary_a["type"] == "race_summary"
    assert summary_a["fault_id"] == 11

    # Verify lockstep invariant: before either lane stops, both emit once per round index
    by_round: dict[int, list[str]] = {}
    for t in ticks_a:
        by_round.setdefault(t["index"], []).append(t["method"])

    first_r = summary_a["first"]["random"] or 250
    first_o = summary_a["first"]["ours"] or 250
    both_active_until = min(first_r, first_o)
    for k in range(1, both_active_until + 1):
        assert by_round[k] == ["random", "ours"], f"Expected both methods at round {k}"


def test_race_invalid_args_raise(race_env: tuple[Corpus, ExperimentHarness]) -> None:
    """Invalid race arguments fail clearly."""
    corpus, harness = race_env
    with pytest.raises(ValueError, match="budget"):
        list(race(11, corpus, harness, budget=0))


def test_race_batch_summary_shape(race_env: tuple[Corpus, ExperimentHarness]) -> None:
    """Batch race executes across seeds and aggregates detection rates and medians."""
    corpus, harness = race_env
    out = run_race_batch(
        fault_id=11,
        corpus=corpus,
        harness=harness,
        methods=("random", "ours"),
        budget=200,
        n_seeds=6,
        seed_start=3000,
    )
    assert out["n_seeds"] == 6
    assert len(out["results"]) == 6
    assert set(out["caught_rate"].keys()) == {"random", "ours"}
    assert 0.0 <= out["caught_rate"]["ours"] <= 1.0
    assert out["median_runs"]["ours"] is None or out["median_runs"]["ours"] >= 1.0


def test_race_batch_40_seeds_matches_golden_r11(race_env: tuple[Corpus, ExperimentHarness]) -> None:
    """40-seed batch (3000-3039) reproduces golden/results.json per-seed outcomes for fault 11."""
    corpus, harness = race_env
    batch = run_race_batch(
        fault_id=11,
        corpus=corpus,
        harness=harness,
        methods=("random", "ours"),
        budget=500,
        n_seeds=40,
        seed_start=3000,
    )
    golden_results = json.loads((REPO_ROOT / "golden" / "results.json").read_text(encoding="utf-8"))
    golden_r11 = {
        (row["method"], row["seed"]): row["first"] for row in golden_results if row["mut"] == 11
    }
    assert len(batch["results"]) == 40
    for item in batch["results"]:
        seed = item["seed"]
        assert 3000 <= seed <= 3039
        assert item["first"]["ours"] == golden_r11[("ours", seed)]
        assert item["first"]["random"] == golden_r11[("random", seed)]

    # Head-to-head derived independently from golden/results.json
    ours_earlier = 0
    rand_earlier = 0
    ties = 0
    ours_missed = 0
    rand_missed = 0
    for s in range(3000, 3040):
        o = golden_r11[("ours", s)]
        r = golden_r11[("random", s)]
        if o is None:
            ours_missed += 1
        if r is None:
            rand_missed += 1
        ov = 501 if o is None else o
        rv = 501 if r is None else r
        if ov < rv:
            ours_earlier += 1
        elif rv < ov:
            rand_earlier += 1
        else:
            ties += 1

    h2h = batch["head_to_head"]
    assert h2h["earlier_counts"] == {"ours": ours_earlier, "random": rand_earlier}
    assert h2h["ties"] == ties
    assert h2h["missed_counts"] == {"ours": ours_missed, "random": rand_missed}
    assert h2h["earlier_counts"] == {"ours": 29, "random": 11}
    assert h2h["ties"] == 0
    assert h2h["missed_counts"] == {"ours": 0, "random": 9}
