"""Operating domain and safety requirement coverage tracking."""

from typing import Any

import numpy as np

from otagate.service.schemas import CoverageDict
from otagate.sim.scenario import Scenario


def compute_cell_id(x: np.ndarray | list[float]) -> tuple[int, int, int, int, int]:
    """Compute the 5D operating domain cell coordinate.

    Bins:
    - v0: [15, 60] km/h into 4 bins
    - gap0: [15, 80] m into 4 bins
    - vl_frac: [0.0, 1.1] into 4 bins
    - mu: [0.4, 1.0] into 3 bins
    - lat: [0.0, 3.2] m into 3 bins
    Total cells: 4 * 4 * 4 * 3 * 3 = 576.
    """

    def _bin(val: float, lo: float, hi: float, n_bins: int) -> int:
        if hi <= lo:
            return 0
        idx = int((val - lo) / (hi - lo) * n_bins)
        return min(max(idx, 0), n_bins - 1)

    return (
        _bin(float(x[0]), 15.0, 60.0, 4),
        _bin(float(x[1]), 15.0, 80.0, 4),
        _bin(float(x[2]), 0.0, 1.1, 4),
        _bin(float(x[4]), 0.4, 1.0, 3),
        _bin(float(x[5]), 0.0, 3.2, 3),
    )


class CoverageTracker:
    """Tracks scenario diversity and requirement coverage over a gate run."""

    def __init__(self) -> None:
        self.runs: int = 0
        self.near_miss_replays: int = 0
        self.false_activation_probes: int = 0
        self.fresh_samples: int = 0
        self.behaviour_differed_from_baseline: int = 0
        self.req01_checked: int = 0
        self.req02_checked: int = 0
        self.visited_cells: set[tuple[int, int, int, int, int]] = set()

    def record_run(
        self,
        scenario: Scenario | np.ndarray,
        source: str,
        behaviour_differed: bool,
        req01_applicable: bool,
        req02_applicable: bool,
    ) -> None:
        """Record outcome and parameters of a single simulation trial."""
        self.runs += 1

        if source in ("near_miss", "baseline near-miss replay"):
            self.near_miss_replays += 1
        elif source in ("false_activation_probe", "false-activation probe"):
            self.false_activation_probes += 1
        else:
            self.fresh_samples += 1

        if behaviour_differed:
            self.behaviour_differed_from_baseline += 1

        if req01_applicable:
            self.req01_checked += 1

        if req02_applicable:
            self.req02_checked += 1

        x = scenario.as_array() if isinstance(scenario, Scenario) else np.asarray(scenario)
        self.visited_cells.add(compute_cell_id(x))

    def to_dict(self) -> dict[str, Any]:
        """Produce dictionary adhering to Section 5.3 coverage schema."""
        return {
            "runs": self.runs,
            "near_miss_replays": self.near_miss_replays,
            "false_activation_probes": self.false_activation_probes,
            "fresh_samples": self.fresh_samples,
            "behaviour_differed_from_baseline": self.behaviour_differed_from_baseline,
            "req01_checked": self.req01_checked,
            "req02_checked": self.req02_checked,
            "operating_domain_cells": f"{len(self.visited_cells)} of 576",
            "mc_dc": "not measured",
        }

    def to_schema(self) -> CoverageDict:
        """Return validated CoverageDict Pydantic model."""
        return CoverageDict(**self.to_dict())
