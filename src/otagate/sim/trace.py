"""Simulation trajectory trace recording."""

from typing import Any

import numpy as np

from otagate.sim.build import Engine
from otagate.sim.scenario import Scenario


def trace(
    engine: Engine,
    scenario: Scenario | np.ndarray,
    seed: int,
    role: int = 0,
) -> dict[str, Any]:
    """Generate time-series state trace for a scenario execution.

    Parameters
    ----------
    engine : Engine
        Compiled simulation engine.
    scenario : Scenario or np.ndarray
        8-dimensional scenario parameters.
    seed : int
        RNG noise seed.
    role : int, default 0
        0 = active controller, -1 = coasting reference.

    Returns
    -------
    dict[str, Any]
        Dictionary of state trajectory arrays matching Section 5.5:
        t, ego_x, lead_x, ego_v, lead_v, gap, decel_cmd, decel_applied,
        brake_on, a_req, track_ok, and summary metrics min_gap, collided,
        impact, peak_decel.
    """
    return engine.trace(scenario, seed, role=role)
