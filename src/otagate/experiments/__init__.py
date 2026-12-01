"""Experiment reproduction and statistical analysis modules."""

from otagate.experiments.analysis import compute_summary_table, generate_summary_csv
from otagate.experiments.coverage import run_coverage_report
from otagate.experiments.race import list_race_faults, race, run_race, run_race_batch
from otagate.experiments.runner import ExperimentHarness, run_all_experiments
from otagate.experiments.sensitivity import run_sensitivity_study
from otagate.experiments.stream import run_stream_simulation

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
