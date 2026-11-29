"""Corpus-size sensitivity study replicating research/corpus_sensitivity.py."""

import json
from pathlib import Path
from typing import Any

import numpy as np

from otagate.corpus.corpus import build_corpus
from otagate.experiments.runner import ExperimentHarness
from otagate.sim.build import Engine

SIZES = (300, 600, 1000, 1500, 6000)


def run_sensitivity_study(
    repo_root: Path,
    cache_dir: Path,
    engine_baseline: Engine,
    automut_path: Path | str,
    sizes: tuple[int, ...] = SIZES,
    n_corpora: int = 5,
    n_seeds: int = 10,
    seed_base: int = 7000,
    output_file: Path | str | None = None,
) -> dict[str, Any]:
    """Evaluate detection performance across different corpus sizes and random draws."""
    with open(automut_path, "r", encoding="utf-8") as f:
        auto_all = json.load(f)
    kept_auto = [m for m in auto_all if m.get("screen_rate", 0) >= 0.0002]

    ids = list(range(1, 13)) + [101 + i for i in range(len(kept_auto))]
    rare = {1, 2, 9, 11} | {101 + i for i, m in enumerate(kept_auto) if m["screen_rate"] < 0.01}

    out: dict[str, Any] = {}
    detailed_records = []

    for n in sizes:
        size_key = str(n)
        out[size_key] = {}
        for cs in range(n_corpora):
            corpus = build_corpus(
                engine_baseline,
                n=n,
                rng_seed=cs,
                seed0=9_000_000 + cs * 100000,
            )
            harness = ExperimentHarness(
                repo_root=repo_root,
                cache_dir=cache_dir,
                corpus=corpus,
                automut_path=Path(automut_path),
            )

            hits: dict[int, list[float]] = {50: [], 100: []}
            hr: dict[int, list[float]] = {50: [], 100: []}

            for mid in ids:
                firsts = [
                    harness.run_trial("ours", mid, seed_base + s)["first"] for s in range(n_seeds)
                ]
                f_arr = np.array([np.inf if v is None else float(v) for v in firsts])
                for N in (50, 100):
                    rate = float(np.mean(f_arr <= N))
                    if mid in rare:
                        hr[N].append(rate)
                    else:
                        hits[N].append(rate)

            summary_cs = {}
            for N in (50, 100):
                all_faults_rate = float(np.mean(hits[N] + hr[N]))
                rare_faults_rate = float(np.mean(hr[N]))
                summary_cs[str(N)] = {
                    "all_faults": round(all_faults_rate, 4),
                    "rare_faults": round(rare_faults_rate, 4),
                }

            out[size_key][f"corpus_{cs}"] = summary_cs
            detailed_records.append(
                {
                    "size": n,
                    "corpus_seed": cs,
                    "metrics": summary_cs,
                }
            )

    # Compute aggregate statistics per size
    aggregated: dict[str, Any] = {}
    for n in sizes:
        size_key = str(n)
        aggregated[size_key] = {}
        for N in (50, 100):
            all_rates = [
                out[size_key][f"corpus_{cs}"][str(N)]["all_faults"] for cs in range(n_corpora)
            ]
            rare_rates = [
                out[size_key][f"corpus_{cs}"][str(N)]["rare_faults"] for cs in range(n_corpora)
            ]
            aggregated[size_key][str(N)] = {
                "all_faults_mean": round(float(np.mean(all_rates)), 4),
                "all_faults_min": round(float(np.min(all_rates)), 4),
                "all_faults_max": round(float(np.max(all_rates)), 4),
                "rare_faults_mean": round(float(np.mean(rare_rates)), 4),
                "rare_faults_min": round(float(np.min(rare_rates)), 4),
                "rare_faults_max": round(float(np.max(rare_rates)), 4),
            }

    result = {
        "sizes": list(sizes),
        "n_corpora": n_corpora,
        "n_seeds_per_fault": n_seeds,
        "summary": aggregated,
        "details": out,
    }

    if output_file is not None:
        out_p = Path(output_file)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

    return result
