"""Operating domain coverage and scenario distribution analysis replicating research/cover_report.py."""

import numpy as np

from otagate.corpus.corpus import (
    FUNCS,
    REACH_KIND,
    Corpus,
    denorm,
    reached,
)
from otagate.sim.build import Engine
from otagate.strategies.base import schedule_slot

TOTAL_CELLS = 4 * 4 * 4 * 3 * 3  # 576 cells


def partition_cells(x_arr: np.ndarray) -> set[tuple[int, int, int, int, int]]:
    """Partition scenarios into grid cells over (v0, gap0, vl_frac, mu, lat)."""

    def bin_idx(val: np.ndarray, lo: float, hi: float, n_bins: int) -> np.ndarray:
        return np.minimum(((val - lo) / (hi - lo) * n_bins).astype(int), n_bins - 1)

    v0_b = bin_idx(x_arr[:, 0], 15.0, 60.0, 4)
    gap0_b = bin_idx(x_arr[:, 1], 15.0, 80.0, 4)
    vl_b = bin_idx(x_arr[:, 2], 0.0, 1.1, 4)
    mu_b = bin_idx(x_arr[:, 4], 0.4, 1.0, 3)
    lat_b = bin_idx(x_arr[:, 5], 0.0, 3.2, 3)

    return set(zip(v0_b, gap0_b, vl_b, mu_b, lat_b))


def select_scenarios(
    method: str,
    func: str,
    seed: int,
    corpus: Corpus,
    engine_baseline: Engine,
    n: int = 100,
) -> tuple[list[np.ndarray], list[int | None]]:
    """Select n scenarios using method ('random' or 'ours') matching research/cover_report.py."""
    rng = np.random.default_rng(seed)
    kind = REACH_KIND[func]

    if method == "random":
        return [denorm(rng.random(8)) for _ in range(n)], [None] * n

    pool = [
        j
        for j in rng.permutation(corpus.collision_boundary())
        if reached(corpus.X[j], int(corpus.S[j]), kind, engine_baseline)
    ]
    fpool = list(rng.permutation(corpus.false_activation_pool()))
    xs: list[np.ndarray] = []
    ss: list[int | None] = []

    for k in range(n):
        sl = schedule_slot(k)
        if sl == "fa" and fpool:
            j = fpool.pop()
            xs.append(corpus.X[j])
            ss.append(int(corpus.S[j]))
        elif sl == "nm" and pool:
            j = pool.pop()
            xs.append(corpus.X[j])
            ss.append(int(corpus.S[j]))
        else:
            while True:
                x = denorm(rng.random(8))
                s = int(seed * 100003 + k)
                if reached(x, s, kind, engine_baseline):
                    break
            xs.append(x)
            ss.append(s)

    return xs, ss


def run_coverage_report(
    corpus: Corpus,
    engine_baseline: Engine,
    n_seeds: int = 20,
    n_scenarios: int = 100,
) -> dict[str, dict[str, float]]:
    """Compute operating-domain cell coverage, near-miss share, reach share, and false-activation checks."""
    results: dict[str, dict[str, float]] = {}

    for method in ("random", "ours"):
        cov_list = []
        near_list = []
        reach_list = []
        fa_check_list = []

        for func in FUNCS:
            for seed in range(n_seeds):
                xs, ss = select_scenarios(
                    method=method,
                    func=func,
                    seed=seed,
                    corpus=corpus,
                    engine_baseline=engine_baseline,
                    n=n_scenarios,
                )
                x_mat = np.array(xs)
                cov_list.append(len(partition_cells(x_mat)) / TOTAL_CELLS)

                # Evaluate baseline margins for near-miss and coasting
                rgs = []
                coasting_safes = []
                reaches = []

                for i, (x, s) in enumerate(zip(xs, ss)):
                    actual_s = int(seed * 31 + i) if s is None else int(s)
                    g = engine_baseline.run_arr(x, actual_s, role=0)
                    overlap = abs(x[5]) < 1.8
                    rg = 30.0 if not overlap else (g[0] if g[1] == 0 else -g[2])
                    rgs.append(rg)

                    c = engine_baseline.run_arr(x, actual_s, role=-1)
                    safe_coast = (c[1] == 0) and (c[0] > 5.0 or not overlap)
                    coasting_safes.append(1.0 if safe_coast else 0.0)

                    reaches.append(float(reached(x, actual_s, REACH_KIND[func], engine_baseline)))

                rgs_arr = np.array(rgs)
                near_mask = ((rgs_arr >= 0.0) & (rgs_arr < 1.5)) | (
                    (rgs_arr < 0.0) & (rgs_arr > -2.0)
                )
                near_list.append(float(np.mean(near_mask)))
                fa_check_list.append(float(np.mean(coasting_safes)))
                reach_list.append(float(np.mean(reaches)))

        results[method] = {
            "operating_domain_cell_coverage": float(np.mean(cov_list)),
            "near_collision_scenarios": float(np.mean(near_list)),
            "reach_changed_code": float(np.mean(reach_list)),
            "false_activation_checks": float(np.mean(fa_check_list)),
        }

    return results
