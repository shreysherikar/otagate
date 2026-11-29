"""Complete research reproduction script generating all results/ artifacts."""

import json
import sys
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from otagate.corpus import Corpus
from otagate.experiments import (
    generate_summary_csv,
    run_all_experiments,
    run_coverage_report,
    run_sensitivity_study,
    run_stream_simulation,
)
from otagate.sim.build import build_engine

CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"
AUTOMUT_PATH = REPO_ROOT / "research" / "automut_screen.json"
GOLDEN_RESULTS = REPO_ROOT / "golden" / "results.json"
GOLDEN_SUMMARY = REPO_ROOT / "golden" / "summary.csv"
RESULTS_DIR = REPO_ROOT / "results"


def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=== Step 1: Loading Corpus ===", flush=True)
    corpus = Corpus.load(REPO_ROOT / "golden" / "corpus.npz")
    print(f"Loaded corpus of {len(corpus)} scenarios.", flush=True)

    print("\n=== Step 2: Running Full Experiment (9,158 trials) ===", flush=True)
    t0 = time.time()
    results = run_all_experiments(
        repo_root=REPO_ROOT,
        cache_dir=CACHE_DIR,
        corpus=corpus,
        automut_path=AUTOMUT_PATH,
        n_jobs=6,
        output_file=RESULTS_DIR / "results.json",
    )
    t_exp = time.time() - t0
    print(f"Completed 9,158 trials in {t_exp:.2f} s ({t_exp / 60:.2f} min).", flush=True)

    print("\n=== Step 3: Verifying results.json with golden/results.json ===", flush=True)
    with open(GOLDEN_RESULTS, "r", encoding="utf-8") as f:
        golden_res = json.load(f)

    assert len(results) == len(golden_res), f"Length mismatch: {len(results)} vs {len(golden_res)}"
    mismatches = 0
    for idx, (act, exp) in enumerate(zip(results, golden_res)):
        assert (act["method"], act["mut"], act["seed"]) == (
            exp["method"],
            exp["mut"],
            exp["seed"],
        ), f"Key mismatch at {idx}: {act} vs {exp}"
        if act["first"] != exp["first"]:
            mismatches += 1
            print(f"Mismatch at {idx}: act={act} vs exp={exp}", flush=True)

    print(
        f"Comparison with golden/results.json: {mismatches} mismatches out of {len(results)}.",
        flush=True,
    )
    assert mismatches == 0, f"Found {mismatches} mismatches against golden/results.json!"

    print("\n=== Step 4: Generating results/summary.csv ===", flush=True)
    summary_df = generate_summary_csv(
        results=results,
        automut_path=AUTOMUT_PATH,
        output_csv=RESULTS_DIR / "summary.csv",
        rng_seed=1,
    )
    golden_df = pd.read_csv(GOLDEN_SUMMARY)

    max_rate_diff = float((summary_df["rate"] - golden_df["rate"]).abs().max())
    max_lo_diff = float((summary_df["lo"] - golden_df["lo"]).abs().max())
    max_hi_diff = float((summary_df["hi"] - golden_df["hi"]).abs().max())

    print(f"Summary comparison: max rate diff = {max_rate_diff:.2e}", flush=True)
    print(f"Summary comparison: max lo diff   = {max_lo_diff:.2e}", flush=True)
    print(f"Summary comparison: max hi diff   = {max_hi_diff:.2e}", flush=True)
    assert max_rate_diff < 1e-9, f"Rate difference {max_rate_diff} exceeds 1e-9"

    print("\n=== Step 5: Running 100-Release Stream Simulation ===", flush=True)
    t0_stream = time.time()
    stream_results = run_stream_simulation(
        results=results,
        automut_path=AUTOMUT_PATH,
        rng_seed=11,
        n_iter=2000,
        output_file=RESULTS_DIR / "stream.json",
    )
    t_stream = time.time() - t0_stream
    print(f"Stream simulation completed in {t_stream:.2f} s.", flush=True)
    for pol, pol_stats in stream_results["policies"].items():
        print(
            f"  {pol:42s}: {pol_stats['mean_total_runs']:7.1f} runs | {pol_stats['caught_rate']:.1%} caught",
            flush=True,
        )

    print("\n=== Step 6: Running Coverage Report ===", flush=True)
    from otagate.experiments.runner import get_git_file_content

    base_src = get_git_file_content(REPO_ROOT, "baseline", "firmware/aeb/controller.py")
    engine_baseline = build_engine(base_src, CACHE_DIR)
    cov_results = run_coverage_report(corpus=corpus, engine_baseline=engine_baseline, n_seeds=20)
    for meth, metrics in cov_results.items():
        print(
            f"  {meth:7s}: cells={metrics['operating_domain_cell_coverage']:.1%} | "
            f"near={metrics['near_collision_scenarios']:.1%} | "
            f"reach={metrics['reach_changed_code']:.1%} | "
            f"fa={metrics['false_activation_checks']:.1%}",
            flush=True,
        )

    print("\n=== Step 7: Running Corpus-Size Sensitivity Study ===", flush=True)
    t0_sens = time.time()
    sens_results = run_sensitivity_study(
        repo_root=REPO_ROOT,
        cache_dir=CACHE_DIR,
        engine_baseline=engine_baseline,
        automut_path=AUTOMUT_PATH,
        sizes=(300, 600, 1000, 1500, 6000),
        n_corpora=5,
        n_seeds=10,
        seed_base=7000,
        output_file=RESULTS_DIR / "sensitivity.json",
    )
    t_sens = time.time() - t0_sens
    print(f"Sensitivity study completed in {t_sens:.2f} s ({t_sens / 60:.2f} min).", flush=True)
    for sz, metrics_by_budget in sens_results["summary"].items():
        print(
            f"  Size {sz:4s}: N=100 all={metrics_by_budget['100']['all_faults_mean']:.2f} "
            f"({metrics_by_budget['100']['all_faults_min']:.2f}-{metrics_by_budget['100']['all_faults_max']:.2f}), "
            f"rare={metrics_by_budget['100']['rare_faults_mean']:.2f} "
            f"({metrics_by_budget['100']['rare_faults_min']:.2f}-{metrics_by_budget['100']['rare_faults_max']:.2f})",
            flush=True,
        )

    print("\n=== All Steps Completed Successfully ===", flush=True)


if __name__ == "__main__":
    main()
