"""Integration test asserting exact integer reproduction of experiment trials against golden/results.json."""

import json
from pathlib import Path

import pytest

from otagate.corpus import Corpus
from otagate.experiments.analysis import compute_summary_table
from otagate.experiments.runner import ExperimentHarness

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOLDEN_RESULTS_PATH = REPO_ROOT / "golden" / "results.json"
GOLDEN_CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"
GOLDEN_SUMMARY_PATH = REPO_ROOT / "golden" / "summary.csv"
AUTOMUT_PATH = REPO_ROOT / "research" / "automut_screen.json"
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


@pytest.fixture(scope="module")
def golden_results():
    assert GOLDEN_RESULTS_PATH.exists(), f"Missing {GOLDEN_RESULTS_PATH}"
    with open(GOLDEN_RESULTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def harness():
    corpus = Corpus.load(GOLDEN_CORPUS_PATH)
    return ExperimentHarness(REPO_ROOT, CACHE_DIR, corpus, AUTOMUT_PATH)


def test_experiment_fixed_subset_reproduction(harness, golden_results):
    """Verify exact first-failure matching for the fixed acceptance subset:

    Faults: 1, 2, 9, 11, 103, 110
    Methods: random, suite, boundary, ours, ours_wrongdiff, search
    Seeds: 3000 to 3004 (and 0 for suite)
    """
    fault_ids = [1, 2, 9, 11, 103, 110]
    methods = ["random", "suite", "boundary", "ours", "ours_wrongdiff", "search"]
    seeds = list(range(3000, 3005))

    # Build lookup table of golden results
    golden_map = {}
    for r in golden_results:
        key = (r["method"], r["mut"], r["seed"])
        golden_map[key] = r["first"]

    for mid in fault_ids:
        for m in methods:
            test_seeds = [0] if m == "suite" else seeds
            for s in test_seeds:
                key = (m, mid, s)
                assert key in golden_map, f"Missing key in golden: {key}"
                expected_first = golden_map[key]

                trial_res = harness.run_trial(m, mid, s)
                actual_first = trial_res["first"]

                assert actual_first == expected_first, (
                    f"Mismatch on trial {m} mut={mid} seed={s}: "
                    f"expected first={expected_first}, got {actual_first}"
                )


def test_summary_table_reproduction(golden_results):
    """Verify that compute_summary_table matches golden/summary.csv detection rates to within 1e-9."""
    summary_df = compute_summary_table(golden_results, AUTOMUT_PATH)

    import pandas as pd

    golden_df = pd.read_csv(GOLDEN_SUMMARY_PATH)

    for _, row in golden_df.iterrows():
        s_name = row["set"]
        N = int(row["N"])
        m = row["method"]
        exp_rate = float(row["rate"])

        match = summary_df[(summary_df["subset"] == s_name) & (summary_df["N"] == N)]
        assert len(match) == 1, f"Missing entry for {s_name} at N={N}"
        assert m in match.columns, f"Missing method {m} in summary_df"

        act_rate = float(match[m].iloc[0])
        assert abs(exp_rate - act_rate) < 1e-9, (
            f"Rate mismatch for {m} in {s_name} N={N}: expected {exp_rate}, got {act_rate}"
        )
