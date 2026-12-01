"""Per-release simulation engine builder.

Compiles a release-specific engine module by combining the controller source
code with the simulation engine template, caching it to disk for Numba reuse.
"""

import hashlib
import importlib
import os
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from otagate.sim.engine_template import ENGINE_TEMPLATE_CODE
from otagate.sim.scenario import RunResult, Scenario

_BUILD_LOCK = threading.Lock()


class Engine:
    """Wrapper around a compiled release simulation engine."""

    def __init__(self, simulate_fn: Callable, simulate_trace_fn: Callable | None = None):
        self._simulate = simulate_fn
        self._simulate_trace = simulate_trace_fn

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

    def trace(self, scenario: Scenario | Any, seed: int, role: int = 0) -> dict[str, Any]:
        """Execute simulation and return step-by-step state arrays."""
        if self._simulate_trace is None:
            raise NotImplementedError("Engine was compiled without simulate_trace support")
        x = scenario.as_array() if isinstance(scenario, Scenario) else scenario
        res = self._simulate_trace(x, role, seed)
        return {
            "t": res[0],
            "ego_x": res[1],
            "lead_x": res[2],
            "ego_v": res[3],
            "lead_v": res[4],
            "gap": res[5],
            "decel_cmd": res[6],
            "decel_applied": res[7],
            "brake_on": res[8],
            "a_req": res[9],
            "track_ok": res[10],
            "min_gap": float(res[11]),
            "collided": bool(res[12]),
            "impact": float(res[13]),
            "peak_decel": float(res[14]),
        }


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

    with _BUILD_LOCK:
        # Write source file atomically if not present
        if not module_path.exists():
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{module_name}_",
                suffix=".py.tmp",
                dir=str(cache_dir),
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(combined_content)
                os.replace(tmp_name, module_path)
            except BaseException:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

        # Import module
        if module_name in sys.modules:
            mod = sys.modules[module_name]
        else:
            mod = importlib.import_module(module_name)

    simulate_fn = mod.simulate
    simulate_trace_fn = getattr(mod, "simulate_trace", None)
    return Engine(simulate_fn, simulate_trace_fn)
