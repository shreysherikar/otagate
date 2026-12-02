"""Experiment reproduction and statistical analysis modules."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from otagate.experiments.analysis import compute_summary_table, generate_summary_csv
    from otagate.experiments.coverage import run_coverage_report
    from otagate.experiments.race import list_race_faults, race, run_race, run_race_batch
    from otagate.experiments.runner import ExperimentHarness, run_all_experiments
    from otagate.experiments.sensitivity import run_sensitivity_study
    from otagate.experiments.stream import run_stream_simulation

_EXPORTS: dict[str, tuple[str, str]] = {
    "ExperimentHarness": ("otagate.experiments.runner", "ExperimentHarness"),
    "compute_summary_table": ("otagate.experiments.analysis", "compute_summary_table"),
    "generate_summary_csv": ("otagate.experiments.analysis", "generate_summary_csv"),
    "list_race_faults": ("otagate.experiments.race", "list_race_faults"),
    "race": ("otagate.experiments.race", "race"),
    "run_all_experiments": ("otagate.experiments.runner", "run_all_experiments"),
    "run_coverage_report": ("otagate.experiments.coverage", "run_coverage_report"),
    "run_race": ("otagate.experiments.race", "run_race"),
    "run_race_batch": ("otagate.experiments.race", "run_race_batch"),
    "run_sensitivity_study": ("otagate.experiments.sensitivity", "run_sensitivity_study"),
    "run_stream_simulation": ("otagate.experiments.stream", "run_stream_simulation"),
}

__all__ = [
    "ExperimentHarness",
    "compute_summary_table",
    "generate_summary_csv",
    "list_race_faults",
    "race",
    "run_all_experiments",
    "run_coverage_report",
    "run_race",
    "run_race_batch",
    "run_sensitivity_study",
    "run_stream_simulation",
]


def __getattr__(name: str) -> Any:
    """Lazily resolve top-level package exports on demand."""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = __import__(mod_name, fromlist=[attr_name])
    return getattr(mod, attr_name)
