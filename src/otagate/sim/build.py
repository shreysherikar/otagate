"""Per-release simulation engine builder.

Compiles a release-specific engine module by combining the controller source
code with the simulation engine template, caching it to disk for Numba reuse.
"""

import hashlib
import importlib
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from otagate.sim.engine_template import ENGINE_TEMPLATE_CODE
from otagate.sim.scenario import RunResult, Scenario


class Engine:
    """Wrapper around a compiled release simulation engine."""

    def __init__(self, simulate_fn: Callable):
        self._simulate = simulate_fn

    def run(self, scenario: Scenario, seed: int, role: int = 0) -> RunResult:
        """Execute simulation on a Scenario dataclass and return a RunResult."""
        x = scenario.as_array()
        r = self._simulate(x, role, seed)
        return RunResult(
            min_gap=float(r[0]),
            collided=bool(r[1]),
            impact=float(r[2]),
            peak_decel=float(r[3]),
            m_trig=float(r[4]),
            m_gate=float(r[5]),
            m_lat=float(r[6]),
        )

    def run_arr(self, x: Any, seed: int, role: int = 0) -> tuple:
        """Raw-array fast path returning 7-tuple matching legacy format."""
        return self._simulate(x, role, seed)


def build_engine(controller_source: str, cache_dir: Path) -> Engine:
    """Compile or load a cached engine module for the given controller source.

    Parameters
    ----------
    controller_source : str
        Source code of firmware/aeb/controller.py for the candidate release.
    cache_dir : Path
        Directory where generated release modules are cached.

    Returns
    -------
    Engine
        Callable engine wrapper providing run() and run_arr().
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    abs_cache_dir = str(cache_dir.resolve())
    if abs_cache_dir not in sys.path:
        sys.path.insert(0, abs_cache_dir)

    # Hash controller source concatenated with engine template
    combined_content = f"{controller_source}\n{ENGINE_TEMPLATE_CODE}"
    h = hashlib.sha256(combined_content.encode("utf-8")).hexdigest()

    module_name = f"rel_{h}"
    module_path = cache_dir / f"{module_name}.py"

    # Write source file if not present
    if not module_path.exists():
        with open(module_path, "w", encoding="utf-8") as f:
            f.write(combined_content)

    # Import module
    if module_name in sys.modules:
        mod = sys.modules[module_name]
    else:
        mod = importlib.import_module(module_name)

    simulate_fn = mod.simulate
    return Engine(simulate_fn)
