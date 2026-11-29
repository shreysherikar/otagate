"""100-release stream simulation replicating research/stream.py."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from otagate.experiments.runner import HAND_BRANCHES

CRIT = {"R1": 5.0, "R2": 4.0}
GRAPH = {
    "ttc_trigger": {"R1": 1.0, "R2": 1.0},
    "speed_gate": {"R1": 1.0, "R2": 2.0},
    "brake_actuation": {"R1": 1.0},
    "sensor_filter": {"R1": 2.0, "R2": 2.0},
    "lateral_gate": {"R2": 1.0, "R1": 2.0},
    "track_mgmt": {"R2": 1.0, "R1": 2.0},
}


def score(func: str) -> float:
    """Calculate safety risk score from shortest distance to top-level requirements."""
    return sum(CRIT[r] / d for r, d in GRAPH[func].items())


def budget(func: str) -> int:
    """Assign test budget based on quantitative risk score."""
    sc = score(func)
    return 20 if sc < 3.0 else (100 if sc < 7.0 else 500)


def run_stream_simulation(
    results: list[dict[str, Any]],
    automut_path: Path | str,
    rng_seed: int = 11,
    n_iter: int = 2000,
    output_file: Path | str | None = None,
) -> dict[str, Any]:
    """Simulate release stream of 100 releases (60 benign, 40 faulty) matching research/stream.py."""
    df = pd.DataFrame(results)
    df["first"] = df["first"].fillna(np.inf)
    ours_df = df[df["method"] == "ours"]

    with open(automut_path, "r", encoding="utf-8") as f:
        auto_all = json.load(f)
    kept_auto = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]

    ids = list(range(1, 13)) + [101 + i for i in range(len(kept_auto))]

    func_map = {}
    for m in ids:
        if m <= 12:
            func_map[m] = HAND_BRANCHES[m][1]
        else:
            func_map[m] = kept_auto[m - 101]["func"]

    first = {m: np.asarray(ours_df[ours_df["mut"] == m]["first"].values, dtype=float) for m in ids}

    rng = np.random.default_rng(rng_seed)
    policy_names = (
        "fixed 20",
        "fixed 100",
        "fixed 500",
        "tiered",
        "tiered, 10% diffs mislabelled benign",
    )
    sim_results: dict[str, list[tuple[float, float]]] = {k: [] for k in policy_names}

    for _ in range(n_iter):
        fm = rng.choice(ids, 40)
        fs = [rng.choice(first[m]) for m in fm]
        tot = {k: 0.0 for k in policy_names}
        hit = {k: 0.0 for k in policy_names}

        for k, b_fixed in (("fixed 20", 20), ("fixed 100", 100), ("fixed 500", 500)):
            tot[k] += 60 * b_fixed
            for f in fs:
                tot[k] += min(f, b_fixed)
                hit[k] += float(f <= b_fixed)

        tot["tiered"] += 60 * 20
        tot["tiered, 10% diffs mislabelled benign"] += 60 * 20

        for m, f in zip(fm, fs):
            b_val = budget(func_map[m])
            tot["tiered"] += min(f, b_val)
            hit["tiered"] += float(f <= b_val)

            b2_val = 20 if rng.random() < 0.10 else b_val
            tot["tiered, 10% diffs mislabelled benign"] += min(f, b2_val)
            hit["tiered, 10% diffs mislabelled benign"] += float(f <= b2_val)

        for k in policy_names:
            sim_results[k].append((tot[k], hit[k] / 40.0))

    summary: dict[str, Any] = {
        "n_iterations": n_iter,
        "rng_seed": rng_seed,
        "n_releases_per_stream": 100,
        "n_clean": 60,
        "n_faulty": 40,
        "policies": {},
    }

    for k in policy_names:
        arr = np.array(sim_results[k])
        mean_runs = float(arr[:, 0].mean())
        caught_rate = float(arr[:, 1].mean())
        summary["policies"][k] = {
            "mean_total_runs": round(mean_runs, 1),
            "caught_rate": round(caught_rate, 4),
        }

    if output_file is not None:
        out_p = Path(output_file)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

    return summary
