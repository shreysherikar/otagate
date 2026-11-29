"""Differential safety oracle evaluating REQ-AEB-01 and REQ-AEB-02."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from otagate.sim.scenario import Judgement, RunResult, Scenario


@dataclass(frozen=True)
class OracleConfig:
    """Threshold configuration for the differential safety oracle."""

    impact_tolerance: float = 1.0
    lateral_overlap_threshold: float = 1.8
    peak_decel_threshold: float = 2.0
    safe_coast_min_gap: float = 5.0

    @classmethod
    def load_default(cls, path: Path | None = None) -> "OracleConfig":
        """Load configuration from YAML file or return defaults."""
        if path is None:
            # Default location: config/oracle.yaml relative to project root
            candidate = (
                Path(__file__).resolve().parent.parent.parent.parent
                / "config"
                / "oracle.yaml"
            )
            if candidate.exists():
                path = candidate
        if path is not None and path.exists():
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return cls(
                impact_tolerance=float(data.get("impact_tolerance", 1.0)),
                lateral_overlap_threshold=float(
                    data.get("lateral_overlap_threshold", 1.8)
                ),
                peak_decel_threshold=float(data.get("peak_decel_threshold", 2.0)),
                safe_coast_min_gap=float(data.get("safe_coast_min_gap", 5.0)),
            )
        return cls()


def judge(
    scenario: Scenario,
    baseline: RunResult,
    candidate: RunResult,
    coast: RunResult,
    cfg: OracleConfig | None = None,
) -> Judgement:
    """Evaluate differential safety rules against baseline, candidate, and coast runs.

    REQ-AEB-01 (Collision mitigation):
      Violated if overlap is present, candidate collides, and either baseline did not collide
      or candidate impact speed exceeds baseline impact speed by more than impact_tolerance.

    REQ-AEB-02 (No false activation):
      Violated if coasting without AEB is safe, but candidate commands deceleration exceeding
      peak_decel_threshold while baseline deceleration was at or below that threshold.

    Behaviour Differed:
      Flag indicating detectable divergence between candidate and baseline min gap or peak decel.
    """
    if cfg is None:
        cfg = OracleConfig.load_default()

    overlap = abs(scenario.lat) < cfg.lateral_overlap_threshold

    # REQ-AEB-01: Collision mitigation
    req01 = False
    if overlap and candidate.collided and (
        (not baseline.collided)
        or (candidate.impact > baseline.impact + cfg.impact_tolerance)
    ):
        req01 = True

    # REQ-AEB-02: No false activation
    safe_coast = (not coast.collided) and (
        coast.min_gap > cfg.safe_coast_min_gap or (not overlap)
    )
    req02 = False
    if (
        safe_coast
        and candidate.peak_decel > cfg.peak_decel_threshold
        and baseline.peak_decel <= cfg.peak_decel_threshold
    ):
        req02 = True

    violated = req01 or req02

    behaviour_differed = (
        abs(candidate.peak_decel - baseline.peak_decel) > 1e-6
        or abs(candidate.min_gap - baseline.min_gap) > 1e-6
    )

    return Judgement(
        req01=req01,
        req02=req02,
        violated=violated,
        behaviour_differed=behaviour_differed,
        baseline=baseline,
        candidate=candidate,
        coast=coast,
    )
