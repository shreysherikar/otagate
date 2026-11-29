"""Statistical analysis, summary table generation, and experiment metric computations."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def generate_summary_csv(
    results: list[dict[str, Any]],
    automut_path: Path | str,
    output_csv: Path | str | None = None,
    rng_seed: int = 1,
) -> pd.DataFrame:
    """Generate summary table matching the reference summary.csv exactly.

    Performs bootstrapping over fault sets to estimate 95% confidence intervals
    matching research/analyze.py.
    """
    df = pd.DataFrame(results)
    df["first"] = df["first"].fillna(np.inf)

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
    budgets = (10, 25, 50, 100, 150, 500)

    rng = np.random.default_rng(rng_seed)
    out: dict[tuple[str, int, str], tuple[float, float, float]] = {}

    for s_name, ids in subsets.items():
        df_sub = df[df["mut"].isin(ids)].copy()
        for N in budgets:
            df_sub["hit"] = df_sub["first"] <= N
            g = df_sub.groupby(["method", "mut"])["hit"].mean().unstack(0)
            for m in methods:
                if m not in g:
                    continue
                per = np.asarray(g[m].values, dtype=float)
                # Bootstrap over faults with 1000 resamples
                bs = [rng.choice(per, len(per)).mean() for _ in range(1000)]
                ci = np.percentile(bs, [2.5, 97.5])
                out[(s_name, N, m)] = (float(per.mean()), float(ci[0]), float(ci[1]))

    rows = [
        {
            "set": k[0],
            "N": k[1],
            "method": k[2],
            "rate": v[0],
            "lo": v[1],
            "hi": v[2],
        }
        for k, v in out.items()
    ]
    summary_df = pd.DataFrame(rows)

    if output_csv is not None:
        out_p = Path(output_csv)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        summary_df.to_csv(out_p, index=False)

    return summary_df


def compute_summary_table(results: list[dict[str, Any]], automut_path: Path | str) -> pd.DataFrame:
    """Convenience wrapper returning summary DataFrame."""
    return generate_summary_csv(results, automut_path)
