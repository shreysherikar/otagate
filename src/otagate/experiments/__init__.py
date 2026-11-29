"""Experiment reproduction and statistical analysis modules."""

from otagate.experiments.analysis import compute_summary_table, generate_summary_csv
from otagate.experiments.coverage import run_coverage_report
from otagate.experiments.runner import ExperimentHarness, run_all_experiments
from otagate.experiments.sensitivity import run_sensitivity_study
from otagate.experiments.stream import run_stream_simulation

__all__ = [
    "ExperimentHarness",
    "compute_summary_table",
    "generate_summary_csv",
    "run_all_experiments",
    "run_coverage_report",
    "run_sensitivity_study",
    "run_stream_simulation",
]
