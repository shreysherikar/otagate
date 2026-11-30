"""Simulation engine, scenario data types, differential oracle, and tracing."""

from otagate.sim.build import Engine, build_engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.sim.scenario import Judgement, RunResult, Scenario
from otagate.sim.trace import trace

__all__ = [
    "Engine",
    "Judgement",
    "OracleConfig",
    "RunResult",
    "Scenario",
    "build_engine",
    "judge",
    "trace",
]
