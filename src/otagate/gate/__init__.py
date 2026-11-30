"""Safety gate pipeline, coverage tracking, evidence pack generation, replay, and counterexample shrinking."""

from otagate.gate.config import GateConfig
from otagate.gate.coverage import CoverageTracker
from otagate.gate.engine import Gate
from otagate.gate.evidence import write_evidence_pack
from otagate.gate.replay import ReplayResult, replay
from otagate.gate.shrink import ShrunkResult, shrink_counterexample

__all__ = [
    "CoverageTracker",
    "Gate",
    "GateConfig",
    "ReplayResult",
    "ShrunkResult",
    "replay",
    "shrink_counterexample",
    "write_evidence_pack",
]
