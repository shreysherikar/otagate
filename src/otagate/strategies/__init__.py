"""Strategies package initialization."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from otagate.strategies.base import (
        BoundaryStrategy,
        OursStrategy,
        RandomStrategy,
        SearchStrategy,
        Strategy,
        SuiteStrategy,
        schedule_slot,
    )
    from otagate.strategies.catalogue import CATALOGUE

_EXPORTS: dict[str, tuple[str, str]] = {
    "CATALOGUE": ("otagate.strategies.catalogue", "CATALOGUE"),
    "BoundaryStrategy": ("otagate.strategies.base", "BoundaryStrategy"),
    "OursStrategy": ("otagate.strategies.base", "OursStrategy"),
    "RandomStrategy": ("otagate.strategies.base", "RandomStrategy"),
    "SearchStrategy": ("otagate.strategies.base", "SearchStrategy"),
    "Strategy": ("otagate.strategies.base", "Strategy"),
    "SuiteStrategy": ("otagate.strategies.base", "SuiteStrategy"),
    "schedule_slot": ("otagate.strategies.base", "schedule_slot"),
}

__all__ = [
    "CATALOGUE",
    "BoundaryStrategy",
    "OursStrategy",
    "RandomStrategy",
    "SearchStrategy",
    "Strategy",
    "SuiteStrategy",
    "schedule_slot",
]


def __getattr__(name: str) -> Any:
    """Lazily resolve top-level package exports on demand."""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = __import__(mod_name, fromlist=[attr_name])
    return getattr(mod, attr_name)
