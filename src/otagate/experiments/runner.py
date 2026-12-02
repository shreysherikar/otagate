"""Experiment runner and evaluation harness reproducing research experiments from real release branches."""

import json
import subprocess
import warnings
from pathlib import Path
from typing import Any

from otagate.corpus.corpus import Corpus, wrong_func
from otagate.git_refs import RefResolutionError, resolve_git_ref
from otagate.sim.build import Engine, build_engine
from otagate.sim.oracle import Judgement, OracleConfig, judge
from otagate.sim.scenario import RunResult, Scenario
from otagate.strategies.base import (
    BoundaryStrategy,
    OursStrategy,
    RandomStrategy,
    SearchStrategy,
    Strategy,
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
    """Read file content from git ref (local or origin fallback) without checking out."""
    try:
        _, resolved_sha = resolve_git_ref(repo_root, ref)
    except RefResolutionError as exc:
        raise RuntimeError(
            f"Missing git ref '{ref}' while reading '{filepath}' in {repo_root} ({exc}). "
            "Ensure local release/* branches and the 'baseline' tag exist, e.g. run: "
            "git fetch origin '+refs/heads/release/*:refs/heads/release/*' "
            "refs/tags/baseline:refs/tags/baseline"
        ) from exc

    res = subprocess.run(
        ["git", "show", f"{resolved_sha}:{filepath}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        stderr = res.stderr.strip() or f"git show exited with code {res.returncode}"
        raise RuntimeError(
            f"Missing git ref '{ref}' while reading '{filepath}' in {repo_root} ({stderr}). "
            "Ensure local release/* branches and the 'baseline' tag exist, e.g. run: "
            "git fetch origin '+refs/heads/release/*:refs/heads/release/*' "
            "refs/tags/baseline:refs/tags/baseline"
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

    def build_strategy(
        self,
        method: str,
        mid: int,
        seed: int,
        budget: int,
        func: str,
    ) -> Strategy:
        """Instantiate an incremental scenario generation strategy."""
        if method == "suite":
            return SuiteStrategy(budget=budget)
        if method == "random":
            return RandomStrategy(seed=seed, mid=mid, budget=budget)
        if method == "boundary":
            return BoundaryStrategy(corpus=self.corpus, seed=seed, mid=mid, budget=budget)
        if method == "ours":
            return OursStrategy(
                corpus=self.corpus,
                changed_block=func,
                seed=seed,
                mid=mid,
                budget=budget,
                engine_baseline=self.engine_baseline,
            )
        if method == "ours_wrongdiff":
            return OursStrategy(
                corpus=self.corpus,
                changed_block=wrong_func(func),
                seed=seed,
                mid=mid,
                budget=budget,
                engine_baseline=self.engine_baseline,
            )
        if method == "ours_1500":
            return OursStrategy(
                corpus=self.corpus,
                changed_block=func,
                seed=seed,
                mid=mid,
                budget=budget,
                corpus_limit=1500,
                engine_baseline=self.engine_baseline,
            )
        if method == "search":
            return SearchStrategy(changed_block=func, seed=seed, mid=mid, budget=budget)
        raise ValueError(f"Unknown method: {method}")

    def evaluate_scenario(
        self,
        cand_engine: Engine,
        scenario: Scenario,
        noise_seed: int,
    ) -> Judgement:
        """Run baseline, candidate, and coasting engines with identical scenario and seed."""
        x_arr = scenario.as_array()
        g = self.engine_baseline.run_arr(x_arr, noise_seed, role=0)
        c = cand_engine.run_arr(x_arr, noise_seed, role=0)
        n = self.engine_baseline.run_arr(x_arr, noise_seed, role=-1)

        def _to_run_result(arr: Any) -> RunResult:
            return RunResult(
                min_gap=float(arr[0]),
                collided=bool(arr[1]),
                impact=float(arr[2]),
                peak_decel=float(arr[3]),
                m_trig=float(arr[4]),
                m_gate=float(arr[5]),
                m_lat=float(arr[6]),
            )

        return judge(
            scenario,
            _to_run_result(g),
            _to_run_result(c),
            _to_run_result(n),
            self.oracle_cfg,
        )

    def run_trial(self, method: str, mid: int, seed: int) -> dict[str, Any]:
        """Execute a single experiment trial matching research/experiment.py."""
        cand_engine, func = self.get_candidate(mid)
        budget = 150 if method == "search" else 500
        strategy = self.build_strategy(method=method, mid=mid, seed=seed, budget=budget, func=func)

        first_failure: int | None = None
        count = 0
        is_search = method == "search"

        while not strategy.exhausted():
            scenario, noise_seed, _ = strategy.propose()
            count += 1
            jdg = self.evaluate_scenario(cand_engine, scenario, noise_seed)

            if is_search:
                strategy.observe(jdg)

            if jdg.violated and first_failure is None:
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
