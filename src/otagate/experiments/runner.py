"""Experiment runner and evaluation harness reproducing research experiments from real release branches."""

import json
import subprocess
import warnings
from pathlib import Path
from typing import Any

from otagate.corpus.corpus import Corpus, wrong_func
from otagate.sim.build import Engine, build_engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.strategies.base import (
    BoundaryStrategy,
    OursStrategy,
    RandomStrategy,
    SearchStrategy,
    SuiteStrategy,
)

warnings.filterwarnings("ignore")

HAND_BRANCHES: dict[int, tuple[str, str]] = {
    1: ("release/r01-trigger-threshold-late", "ttc_trigger"),
    2: ("release/r02-required-decel-ego-speed", "ttc_trigger"),
    3: ("release/r03-speed-gate-upper-bound-50", "speed_gate"),
    4: ("release/r04-speed-gate-unit-slip", "speed_gate"),
    5: ("release/r05-brake-demand-reduced", "brake_actuation"),
    6: ("release/r06-rate-filter-sluggish", "sensor_filter"),
    7: ("release/r07-lateral-limit-expanded", "lateral_gate"),
    8: ("release/r08-brake-release-early", "brake_actuation"),
    9: ("release/r09-range-quantised", "sensor_filter"),
    10: ("release/r10-track-drop-on-miss", "track_mgmt"),
    11: ("release/r11-lowgrip-trigger-floor", "ttc_trigger"),
    12: ("release/r12-speed-gate-upper-bound-56", "speed_gate"),
}


def get_git_file_content(repo_root: Path, ref: str, filepath: str) -> str:
    """Read file content from git ref without checking out."""
    res = subprocess.run(
        ["git", "show", f"{ref}:{filepath}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


class ExperimentHarness:
    """Manages compiled release engines and executes reproduction runs."""

    def __init__(self, repo_root: Path, cache_dir: Path, corpus: Corpus, automut_path: Path):
        self.repo_root = repo_root
        self.cache_dir = cache_dir
        self.corpus = corpus

        with open(automut_path, "r", encoding="utf-8") as f:
            auto_all = json.load(f)
        self.auto_mutants = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]

        # Load baseline engine
        base_src = get_git_file_content(repo_root, "baseline", "firmware/aeb/controller.py")
        self.engine_baseline = build_engine(base_src, cache_dir)
        self.oracle_cfg = OracleConfig.load_default()

        # Engine cache
        self.candidate_engines: dict[int, Engine] = {}
        self.mutant_funcs: dict[int, str] = {}

    def preload_engines(self) -> None:
        """Pre-load and cache all 38 candidate engines."""
        ids = list(range(1, 13)) + [101 + i for i in range(len(self.auto_mutants))]
        for mid in ids:
            self.get_candidate(mid)

    def get_candidate(self, mid: int) -> tuple[Engine, str]:
        """Obtain candidate engine and changed block for mutant id mid."""
        if mid in self.candidate_engines:
            return self.candidate_engines[mid], self.mutant_funcs[mid]

        if mid <= 12:
            branch_name, func = HAND_BRANCHES[mid]
        else:
            idx = mid - 101
            branch_name = f"release/auto-{mid}"
            func = self.auto_mutants[idx]["func"]

        src = get_git_file_content(self.repo_root, branch_name, "firmware/aeb/controller.py")
        eng = build_engine(src, self.cache_dir)
        self.candidate_engines[mid] = eng
        self.mutant_funcs[mid] = func
        return eng, func

    def run_trial(self, method: str, mid: int, seed: int) -> dict[str, Any]:
        """Execute a single experiment trial matching research/experiment.py."""
        cand_engine, func = self.get_candidate(mid)
        budget = 150 if method == "search" else 500

        # Instantiate strategy
        strategy: Any
        if method == "suite":
            strategy = SuiteStrategy(budget=budget)
        elif method == "random":
            strategy = RandomStrategy(seed=seed, mid=mid, budget=budget)
        elif method == "boundary":
            strategy = BoundaryStrategy(corpus=self.corpus, seed=seed, mid=mid, budget=budget)
        elif method == "ours":
            strategy = OursStrategy(
                corpus=self.corpus,
                changed_block=func,
                seed=seed,
                mid=mid,
                budget=budget,
                engine_baseline=self.engine_baseline,
            )
        elif method == "ours_wrongdiff":
            strategy = OursStrategy(
                corpus=self.corpus,
                changed_block=wrong_func(func),
                seed=seed,
                mid=mid,
                budget=budget,
                engine_baseline=self.engine_baseline,
            )
        elif method == "ours_1500":
            strategy = OursStrategy(
                corpus=self.corpus,
                changed_block=func,
                seed=seed,
                mid=mid,
                budget=budget,
                corpus_limit=1500,
                engine_baseline=self.engine_baseline,
            )
        elif method == "search":
            strategy = SearchStrategy(changed_block=func, seed=seed, mid=mid, budget=budget)
        else:
            raise ValueError(f"Unknown method: {method}")

        first_failure: int | None = None
        count = 0
        is_search = method == "search"

        while not strategy.exhausted():
            scenario, noise_seed, _ = strategy.propose()
            count += 1

            x_arr = scenario.as_array()
            g = self.engine_baseline.run_arr(x_arr, noise_seed, role=0)
            c = cand_engine.run_arr(x_arr, noise_seed, role=0)
            n = self.engine_baseline.run_arr(x_arr, noise_seed, role=-1)

            overlap = abs(x_arr[5]) < self.oracle_cfg.lateral_overlap_threshold
            req01 = bool(
                overlap
                and c[1]
                and ((not g[1]) or (c[2] > g[2] + self.oracle_cfg.impact_tolerance))
            )
            safe_coast = bool(
                (not n[1]) and (n[0] > self.oracle_cfg.safe_coast_min_gap or not overlap)
            )
            req02 = bool(
                safe_coast
                and (c[3] > self.oracle_cfg.peak_decel_threshold)
                and (g[3] <= self.oracle_cfg.peak_decel_threshold)
            )
            violated = req01 or req02

            if is_search:
                from otagate.sim.scenario import RunResult

                r_base = RunResult(
                    min_gap=float(g[0]),
                    collided=bool(g[1]),
                    impact=float(g[2]),
                    peak_decel=float(g[3]),
                    m_trig=float(g[4]),
                    m_gate=float(g[5]),
                    m_lat=float(g[6]),
                )
                r_cand = RunResult(
                    min_gap=float(c[0]),
                    collided=bool(c[1]),
                    impact=float(c[2]),
                    peak_decel=float(c[3]),
                    m_trig=float(c[4]),
                    m_gate=float(c[5]),
                    m_lat=float(c[6]),
                )
                r_coast = RunResult(
                    min_gap=float(n[0]),
                    collided=bool(n[1]),
                    impact=float(n[2]),
                    peak_decel=float(n[3]),
                    m_trig=float(n[4]),
                    m_gate=float(n[5]),
                    m_lat=float(n[6]),
                )
                jdg = judge(scenario, r_base, r_cand, r_coast, self.oracle_cfg)
                strategy.observe(jdg)

            if violated and first_failure is None:
                first_failure = count
                break

        return {
            "method": method,
            "mut": mid,
            "seed": seed,
            "first": first_failure,
        }


_GLOBAL_HARNESS: ExperimentHarness | None = None


def _init_worker(repo_root: Path, cache_dir: Path, corpus: Corpus, automut_path: Path) -> None:
    """Worker process initializer loading harness once per process."""
    global _GLOBAL_HARNESS
    warnings.filterwarnings("ignore")
    _GLOBAL_HARNESS = ExperimentHarness(repo_root, cache_dir, corpus, automut_path)
    _GLOBAL_HARNESS.preload_engines()


def _worker_run(args: tuple[str, int, int]) -> dict[str, Any]:
    """Worker task execution with zero argument serialization overhead."""
    assert _GLOBAL_HARNESS is not None
    method, mid, seed = args
    return _GLOBAL_HARNESS.run_trial(method, mid, seed)


def run_all_experiments(
    repo_root: Path,
    cache_dir: Path,
    corpus: Corpus,
    automut_path: Path,
    n_jobs: int = 6,
    output_file: Path | None = None,
) -> list[dict[str, Any]]:
    """Run all 9,158 experimental trials in parallel."""
    from concurrent.futures import ProcessPoolExecutor

    with open(automut_path, "r", encoding="utf-8") as f:
        auto_all = json.load(f)
    kept_auto = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]

    ids = list(range(1, 13)) + [101 + i for i in range(len(kept_auto))]

    methods = ("random", "boundary", "ours", "ours_wrongdiff", "ours_1500", "search")
    jobs = [(m, mu, 3000 + s) for m in methods for mu in ids for s in range(40)]
    jobs += [("suite", mu, 0) for mu in ids]

    with ProcessPoolExecutor(
        max_workers=n_jobs,
        initializer=_init_worker,
        initargs=(repo_root, cache_dir, corpus, automut_path),
    ) as pool:
        results = list(pool.map(_worker_run, jobs, chunksize=32))

    if output_file is not None:
        out_p = Path(output_file)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)

    return results
