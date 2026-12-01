"""Lockstep strategy race and multi-seed batch comparison over real fault engines."""

from collections.abc import Iterator
from statistics import median
from typing import Any

from otagate.corpus.corpus import Corpus
from otagate.experiments.runner import HAND_BRANCHES, ExperimentHarness

RARE_HAND_FAULT_IDS = frozenset({1, 2, 9, 11})

HAND_FAULT_LABELS: dict[int, str] = {
    1: "r01: trigger threshold raised (4.0 -> 6.5)",
    2: "r02: required decel uses ego speed instead of closing speed",
    3: "r03: upper speed gate lowered (60 -> 50 km/h)",
    4: "r04: lower speed gate unit slip (10 m/s)",
    5: "r05: brake demand reduced (9.0 -> 3.5)",
    6: "r06: sensor filter sluggish (0.35 -> 0.04)",
    7: "r07: lateral limit widened (1.5 -> 2.6 m)",
    8: "r08: brake released early below 2.0",
    9: "r09: range quantised to 2 m increments",
    10: "r10: track dropped immediately on missed update",
    11: "r11: low-grip high-speed trigger floor",
    12: "r12: upper speed gate lowered (60 -> 56 km/h)",
}


def list_race_faults(harness: ExperimentHarness) -> list[dict[str, Any]]:
    """List selectable hand-made and held-out faults with rarity metadata."""
    faults: list[dict[str, Any]] = []
    for fid in sorted(HAND_BRANCHES):
        ref, block = HAND_BRANCHES[fid]
        faults.append(
            {
                "fault_id": fid,
                "label": HAND_FAULT_LABELS.get(fid, ref),
                "ref": ref,
                "block": block,
                "rare": fid in RARE_HAND_FAULT_IDS,
                "kind": "hand",
                "screen_rate": None,
            }
        )

    for idx, meta in enumerate(harness.auto_mutants):
        fid = 101 + idx
        rate = float(meta.get("screen_rate", 0.0))
        faults.append(
            {
                "fault_id": fid,
                "label": f"auto-{fid}: {meta.get('label', f'mutant {fid}')}",
                "ref": f"release/auto-{fid}",
                "block": str(meta["func"]),
                "rare": rate < 0.01,
                "kind": "auto",
                "screen_rate": rate,
            }
        )
    return faults


def race(
    fault_id: int,
    corpus: Corpus,
    harness: ExperimentHarness,
    methods: tuple[str, str] = ("random", "ours"),
    budget: int = 500,
    seeds: tuple[int, int] = (3000, 3000),
) -> Iterator[dict[str, Any]]:
    """Execute two strategies in lockstep on the same fault until detection or budget.

    Using a generator decouples lockstep simulation compute from downstream
    delivery pacing (SSE streaming or offline unit testing) without altering
    deterministic RNG progression inside strategies.
    """
    _ = corpus  # Harness carries the shared Corpus used by strategies
    if len(methods) != 2 or len(seeds) != 2:
        raise ValueError("race requires exactly two methods and two seeds")
    if budget < 1:
        raise ValueError("budget must be positive")

    cand_engine, changed_block = harness.get_candidate(fault_id)
    strategies = [
        harness.build_strategy(
            method=method,
            mid=fault_id,
            seed=seed,
            budget=budget,
            func=changed_block,
        )
        for method, seed in zip(methods, seeds, strict=True)
    ]

    active = [True, True]
    first: dict[str, int | None] = {m: None for m in methods}
    runs_used: dict[str, int] = {m: 0 for m in methods}

    for run_idx in range(1, budget + 1):
        if not any(active):
            break

        for lane_idx, (method, strat) in enumerate(zip(methods, strategies, strict=True)):
            if not active[lane_idx]:
                continue
            if strat.exhausted():
                active[lane_idx] = False
                continue

            scenario, noise_seed, source = strat.propose()
            jdg = harness.evaluate_scenario(cand_engine, scenario, noise_seed)
            strat.observe(jdg)
            runs_used[method] += 1

            caught = bool(jdg.violated)
            if caught and first[method] is None:
                first[method] = run_idx
                active[lane_idx] = False

            yield {
                "type": "race_tick",
                "index": run_idx,
                "method": method,
                "caught": caught,
                "source": source,
                "req01": bool(jdg.req01),
                "req02": bool(jdg.req02),
            }

    yield {
        "type": "race_summary",
        "fault_id": fault_id,
        "methods": list(methods),
        "budget": budget,
        "seeds": list(seeds),
        "first": first,
        "runs_used": runs_used,
    }


def run_race(
    fault_id: int,
    corpus: Corpus,
    harness: ExperimentHarness,
    methods: tuple[str, str] = ("random", "ours"),
    budget: int = 500,
    seeds: tuple[int, int] = (3000, 3000),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run a complete lockstep race and return (tick_events, final_summary)."""
    ticks: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    for evt in race(
        fault_id=fault_id,
        corpus=corpus,
        harness=harness,
        methods=methods,
        budget=budget,
        seeds=seeds,
    ):
        if evt["type"] == "race_summary":
            summary = evt
        else:
            ticks.append(evt)
    return ticks, summary


def run_race_batch(
    fault_id: int,
    corpus: Corpus,
    harness: ExperimentHarness,
    methods: tuple[str, str] = ("random", "ours"),
    budget: int = 500,
    n_seeds: int = 40,
    seed_start: int = 3000,
) -> dict[str, Any]:
    """Run repeated lockstep races across n_seeds to expose detection distribution."""
    results: list[dict[str, Any]] = []
    for offset in range(n_seeds):
        seed_val = seed_start + offset
        _, summary = run_race(
            fault_id=fault_id,
            corpus=corpus,
            harness=harness,
            methods=methods,
            budget=budget,
            seeds=(seed_val, seed_val),
        )
        results.append(
            {
                "seed": seed_val,
                "first": summary["first"],
            }
        )

    caught_rate: dict[str, float] = {}
    median_runs: dict[str, float | None] = {}
    missed_counts: dict[str, int] = {}
    for method in methods:
        hits = [r["first"][method] for r in results if r["first"][method] is not None]
        missed_counts[method] = n_seeds - len(hits)
        caught_rate[method] = round(len(hits) / max(1, n_seeds), 4)
        median_runs[method] = float(median(hits)) if hits else None

    m_left, m_right = methods[0], methods[1]
    left_earlier = 0
    right_earlier = 0
    ties = 0
    for row in results:
        a = row["first"][m_left]
        b = row["first"][m_right]
        a_ord = budget + 1 if a is None else int(a)
        b_ord = budget + 1 if b is None else int(b)
        if a_ord < b_ord:
            left_earlier += 1
        elif b_ord < a_ord:
            right_earlier += 1
        else:
            ties += 1

    return {
        "fault_id": fault_id,
        "methods": list(methods),
        "budget": budget,
        "n_seeds": n_seeds,
        "results": results,
        "caught_rate": caught_rate,
        "median_runs": median_runs,
        "head_to_head": {
            "earlier_counts": {m_left: left_earlier, m_right: right_earlier},
            "ties": ties,
            "missed_counts": missed_counts,
        },
    }
