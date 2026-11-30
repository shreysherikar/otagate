"""Counterexample scenario shrinker simplifying failing test cases."""

from dataclasses import dataclass
from typing import Any

import numpy as np

from otagate.sim.build import Engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.sim.scenario import Scenario

PARAM_NAMES = ["v0", "gap0", "vl_frac", "a_lead", "mu", "lat", "sigma", "p_drop"]
NOMINAL_VALUES = np.array([30.0, 40.0, 0.5, 0.0, 1.0, 0.0, 0.0, 0.0], dtype=np.float64)


@dataclass(frozen=True)
class ShrunkResult:
    """Result of counterexample scenario simplification."""

    shrunk_scenario: Scenario
    original_scenario: Scenario
    seed: int
    necessary_parameters: list[str]
    evaluations: int
    note: str = "A simpler failing scenario found by search, not a proof of minimality"

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary for shrunk.json serialization."""
        return {
            "scenario": {
                name: round(float(v), 3)
                for name, v in zip(PARAM_NAMES, self.shrunk_scenario.as_array(), strict=True)
            },
            "original_scenario": {
                name: round(float(v), 3)
                for name, v in zip(PARAM_NAMES, self.original_scenario.as_array(), strict=True)
            },
            "seed": self.seed,
            "necessary_parameters": self.necessary_parameters,
            "evaluations": self.evaluations,
            "note": self.note,
        }


def shrink_counterexample(
    scenario: Scenario | np.ndarray,
    seed: int,
    engine_base: Engine,
    engine_cand: Engine,
    engine_coast: Engine,
    oracle_cfg: OracleConfig | None = None,
    max_evals: int = 200,
    max_steps_per_param: int = 12,
) -> ShrunkResult:
    """Simplify a failing counterexample scenario by moving parameters toward nominal values.

    Parameters
    ----------
    scenario : Scenario or np.ndarray
        The failing scenario to be shrunk.
    seed : int
        RNG seed associated with the failing scenario.
    engine_base : Engine
        Baseline controller simulation engine.
    engine_cand : Engine
        Candidate controller simulation engine.
    engine_coast : Engine
        Coasting simulation engine (role=-1).
    oracle_cfg : OracleConfig, optional
        Oracle threshold configuration.
    max_evals : int, default 200
        Maximum number of simulation evaluations allowed.
    max_steps_per_param : int, default 12
        Maximum bisection steps per parameter per cycle.

    Returns
    -------
    ShrunkResult
        Simplified scenario and list of necessary parameters.
    """
    if oracle_cfg is None:
        oracle_cfg = OracleConfig()

    orig_arr = (
        scenario.as_array()
        if isinstance(scenario, Scenario)
        else np.asarray(scenario, dtype=np.float64)
    )
    best_arr = orig_arr.copy()
    evals = 0

    def _eval(x: np.ndarray) -> bool:
        nonlocal evals
        evals += 1
        sc = Scenario.from_array(x)
        rb = engine_base.run(sc, seed, role=0)
        rc = engine_cand.run(sc, seed, role=0)
        rn = engine_coast.run(sc, seed, role=-1)
        j = judge(sc, rb, rc, rn, oracle_cfg)
        return j.violated

    # Initial check
    if not _eval(best_arr):
        # Scenario does not fail initially; return as is
        return ShrunkResult(
            shrunk_scenario=Scenario.from_array(best_arr),
            original_scenario=Scenario.from_array(orig_arr),
            seed=seed,
            necessary_parameters=[],
            evaluations=evals,
        )

    # Cycle through parameters
    changed = True
    while changed and evals < max_evals:
        changed = False
        for p_idx in range(len(PARAM_NAMES)):
            if evals >= max_evals:
                break

            target = NOMINAL_VALUES[p_idx]
            current = best_arr[p_idx]
            if abs(current - target) < 1e-4:
                continue

            # 1. Try full jump to nominal
            cand_arr = best_arr.copy()
            cand_arr[p_idx] = target
            if _eval(cand_arr):
                best_arr[p_idx] = target
                changed = True
                continue

            # 2. Bisect between current failing value and non-failing target
            lo = current
            hi = target
            steps = 0
            while steps < max_steps_per_param and evals < max_evals:
                steps += 1
                mid = (lo + hi) / 2.0
                cand_arr[p_idx] = mid
                if _eval(cand_arr):
                    # Still violates: accept candidate and continue towards target
                    lo = mid
                    best_arr[p_idx] = mid
                    changed = True
                else:
                    # Does not violate: keep bound closer
                    hi = mid

                if abs(hi - lo) < 1e-3:
                    break

    # Determine which parameters are necessary (could not reach nominal)
    necessary: list[str] = []
    tolerances = [1.0, 1.0, 0.05, 0.1, 0.05, 0.1, 0.02, 0.02]
    for p_idx, name in enumerate(PARAM_NAMES):
        tol = tolerances[p_idx]
        if abs(best_arr[p_idx] - NOMINAL_VALUES[p_idx]) > tol:
            necessary.append(name)

    return ShrunkResult(
        shrunk_scenario=Scenario.from_array(best_arr),
        original_scenario=Scenario.from_array(orig_arr),
        seed=seed,
        necessary_parameters=necessary,
        evaluations=evals,
    )
