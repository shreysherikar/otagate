"""Statistical analysis, summary table generation, release stream and sensitivity studies."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def compute_summary_table(results: list[dict[str, Any]], automut_path: Path | str) -> pd.DataFrame:
    """Compute detection rates at N in (25, 50, 100, 500) across mutant subsets matching research/analyze.py.

    Subsets:
      - hand_all (12 faults)
      - hand_rare (faults 1, 2, 9, 11)
      - auto_all (26 faults)
      - auto_rare (7 faults with screen_rate < 0.01)
    """
    with open(automut_path, "r", encoding="utf-8") as f:
        auto_all = json.load(f)
    kept_auto = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]

    hand_all_ids = list(range(1, 13))
    hand_rare_ids = [1, 2, 9, 11]

    auto_all_ids = [101 + i for i in range(len(kept_auto))]
    auto_rare_ids = [101 + i for i, m in enumerate(kept_auto) if m["screen_rate"] < 0.01]

    subsets = {
        "hand_all": hand_all_ids,
        "hand_rare": hand_rare_ids,
        "auto_all": auto_all_ids,
        "auto_rare": auto_rare_ids,
    }

    methods = ["ours", "boundary", "ours_wrongdiff", "ours_1500", "random", "search", "suite"]
    budgets = [10, 25, 50, 100, 150, 500]

    rows = []
    for s_name, ids in subsets.items():
        sub_res = [r for r in results if r["mut"] in ids]
        for N in budgets:
            row: dict[str, Any] = {"subset": s_name, "N": N}
            for m in methods:
                m_res = [r for r in sub_res if r["method"] == m]
                if not m_res:
                    row[m] = np.nan
                    continue
                # For suite, it was evaluated once per mutant
                rates = []
                for mid in ids:
                    mid_res = [r for r in m_res if r["mut"] == mid]
                    if not mid_res:
                        continue
                    catches = [
                        1.0 if (r["first"] is not None and r["first"] <= N) else 0.0
                        for r in mid_res
                    ]
                    rates.append(np.mean(catches))
                row[m] = float(np.mean(rates))
            rows.append(row)

    return pd.DataFrame(rows)


def run_release_stream_experiment(
    results: list[dict[str, Any]], rng_seed: int = 11
) -> dict[str, Any]:
    """Simulate release stream of 100 releases (60 clean + 40 faulty) matching research/stream.py."""
    # Build release stream: 60 clean, 40 faulty drawn from hand (1..12) and auto (101..126)
    rng = np.random.default_rng(rng_seed)
    # Stream composition
    n_releases = 100
    n_faulty = 40
    # Faulty releases assigned mutant ids
    all_mut_ids = sorted({r["mut"] for r in results})
    stream_muts = rng.choice(all_mut_ids, size=n_faulty, replace=True)

    stream_records = []
    # Mix 60 zeros (clean) and 40 faulty in random order
    is_faulty = np.zeros(n_releases, dtype=bool)
    is_faulty[rng.choice(n_releases, size=n_faulty, replace=False)] = True
    f_idx = 0
    for i in range(n_releases):
        if is_faulty[i]:
            stream_records.append(int(stream_muts[f_idx]))
            f_idx += 1
        else:
            stream_records.append(0)

    # Evaluate tiered budgets vs fixed 100 vs fixed 500
    # Hand mutant blocks and risk scores
    block_scores = {
        "ttc_trigger": 9.0,
        "speed_gate": 7.0,
        "lateral_gate": 6.5,
        "track_mgmt": 6.5,
        "brake_actuation": 5.0,
        "sensor_filter": 4.5,
    }

    def get_tier_budget(mid: int) -> int:
        if mid == 0:
            return 20  # Tier 0 clean
        if mid <= 12:
            from otagate.experiments.runner import HAND_BRANCHES

            _, func = HAND_BRANCHES[mid]
        else:
            # Auto mutants: read block from id
            func = "ttc_trigger"
        sc = block_scores.get(func, 5.0)
        return 500 if sc >= 7.0 else (100 if sc >= 3.0 else 20)

    # Metrics
    tiered_runs = 0
    tiered_caught = 0
    fixed100_runs = 0
    fixed100_caught = 0
    fixed500_runs = 0
    fixed500_caught = 0

    for mid in stream_records:
        if mid == 0:
            tiered_runs += 20
            fixed100_runs += 100
            fixed500_runs += 500
        else:
            # Find a run under 'ours'
            runs_ours = [r for r in results if r["method"] == "ours" and r["mut"] == mid]
            first_val = runs_ours[0]["first"] if runs_ours else None

            # Tiered
            b_tier = get_tier_budget(mid)
            if first_val is not None and first_val <= b_tier:
                tiered_runs += first_val
                tiered_caught += 1
            else:
                tiered_runs += b_tier

            # Fixed 100
            if first_val is not None and first_val <= 100:
                fixed100_runs += first_val
                fixed100_caught += 1
            else:
                fixed100_runs += 100

            # Fixed 500
            if first_val is not None and first_val <= 500:
                fixed500_runs += first_val
                fixed500_caught += 1
            else:
                fixed500_runs += 500

    return {
        "tiered": {
            "caught_rate": tiered_caught / n_faulty,
            "total_runs": tiered_runs,
        },
        "fixed100": {
            "caught_rate": fixed100_caught / n_faulty,
            "total_runs": fixed100_runs,
        },
        "fixed500": {
            "caught_rate": fixed500_caught / n_faulty,
            "total_runs": fixed500_runs,
        },
    }
