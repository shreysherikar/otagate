"""Safety gate pipeline, coverage tracking, evidence pack generation, replay, and counterexample shrinking."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from otagate.gate.config import GateConfig
    from otagate.gate.coverage import CoverageTracker
    from otagate.gate.engine import Gate
    from otagate.gate.evidence import write_evidence_pack
    from otagate.gate.replay import ReplayResult, replay
    from otagate.gate.shrink import ShrunkResult, shrink_counterexample

_EXPORTS: dict[str, tuple[str, str]] = {
    "CoverageTracker": ("otagate.gate.coverage", "CoverageTracker"),
    "Gate": ("otagate.gate.engine", "Gate"),
    "GateConfig": ("otagate.gate.config", "GateConfig"),
    "ReplayResult": ("otagate.gate.replay", "ReplayResult"),
    "ShrunkResult": ("otagate.gate.shrink", "ShrunkResult"),
    "replay": ("otagate.gate.replay", "replay"),
    "shrink_counterexample": ("otagate.gate.shrink", "shrink_counterexample"),
    "write_evidence_pack": ("otagate.gate.evidence", "write_evidence_pack"),
}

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


def __getattr__(name: str) -> Any:
    """Lazily resolve top-level package exports on demand."""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = __import__(mod_name, fromlist=[attr_name])
    return getattr(mod, attr_name)
