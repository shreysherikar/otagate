"""Core data types for scenarios, simulation results, and oracle judgements."""

from dataclasses import dataclass

import numpy as np

# Scenario vector dimension bounds and metadata
SCENARIO_NAMES = ["v0", "gap0", "vl_frac", "a_lead", "mu", "lat", "sigma", "p_drop"]
SCENARIO_LO = np.array([15.0, 15.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0], dtype=np.float64)
SCENARIO_HI = np.array([60.0, 80.0, 1.1, 8.0, 1.0, 3.2, 0.4, 0.3], dtype=np.float64)


@dataclass(frozen=True)
class Scenario:
    """Operational Design Domain (ODD) scenario specification."""

    v0: float
    gap0: float
    vl_frac: float
    a_lead: float
    mu: float
    lat: float
    sigma: float
    p_drop: float

    def as_array(self) -> np.ndarray:
        """Convert scenario to numpy array in standard parameter order."""
        return np.array(
            [
                self.v0,
                self.gap0,
                self.vl_frac,
                self.a_lead,
                self.mu,
                self.lat,
                self.sigma,
                self.p_drop,
            ],
            dtype=np.float64,
        )

    @classmethod
    def from_array(cls, x: np.ndarray) -> "Scenario":
        """Instantiate Scenario from numpy array in standard parameter order."""
        return cls(
            v0=float(x[0]),
            gap0=float(x[1]),
            vl_frac=float(x[2]),
            a_lead=float(x[3]),
            mu=float(x[4]),
            lat=float(x[5]),
            sigma=float(x[6]),
            p_drop=float(x[7]),
        )


@dataclass(frozen=True)
class RunResult:
    """Outcome of a single scenario simulation."""

    min_gap: float
    collided: bool
    impact: float
    peak_decel: float
    m_trig: float
    m_gate: float
    m_lat: float

    def as_tuple(self) -> tuple[float, bool, float, float, float, float, float]:
        """Convert result to 7-tuple matching legacy format."""
        return (
            self.min_gap,
            self.collided,
            self.impact,
            self.peak_decel,
            self.m_trig,
            self.m_gate,
            self.m_lat,
        )


@dataclass(frozen=True)
class Judgement:
    """Outcome of the differential oracle evaluation for a scenario."""

    req01: bool
    req02: bool
    violated: bool
    behaviour_differed: bool
    baseline: RunResult
    candidate: RunResult
    coast: RunResult
