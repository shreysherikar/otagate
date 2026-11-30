"""Unit test verifying trajectory trace numerical equivalence with engine run results."""

from pathlib import Path

import numpy as np
import pytest

from otagate.experiments.runner import get_git_file_content
from otagate.sim.build import build_engine
from otagate.sim.scenario import Scenario
from otagate.sim.trace import trace

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


@pytest.fixture(scope="module")
def engines():
    base_src = get_git_file_content(REPO_ROOT, "baseline", "firmware/aeb/controller.py")
    r11_src = get_git_file_content(
        REPO_ROOT, "release/r11-lowgrip-trigger-floor", "firmware/aeb/controller.py"
    )
    r05_src = get_git_file_content(
        REPO_ROOT, "release/r05-brake-demand-reduced", "firmware/aeb/controller.py"
    )
    return [
        build_engine(base_src, CACHE_DIR),
        build_engine(r11_src, CACHE_DIR),
        build_engine(r05_src, CACHE_DIR),
    ]


def test_trace_equivalence_200_pairs(engines):
    """Verify trace final scalar outcomes equal engine.run() exactly across 200 pairs."""
    rng = np.random.default_rng(42)
    n_pairs = 200

    lo = np.array([15.0, 15.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0])
    hi = np.array([60.0, 80.0, 1.1, 4.0, 1.0, 3.2, 0.4, 0.3])

    for i in range(n_pairs):
        eng = engines[i % len(engines)]
        u = rng.random(8)
        x = lo + (hi - lo) * u
        seed = int(100000 + i * 37)
        role = 0 if (i % 5 != 0) else -1
        sc = Scenario.from_array(x)

        rr = eng.run(sc, seed, role=role)
        tr = trace(eng, sc, seed, role=role)

        assert abs(rr.min_gap - tr["min_gap"]) < 1e-9, f"min_gap mismatch at trial {i}"
        assert rr.collided == tr["collided"], f"collided mismatch at trial {i}"
        assert abs(rr.impact - tr["impact"]) < 1e-9, f"impact mismatch at trial {i}"
        assert abs(rr.peak_decel - tr["peak_decel"]) < 1e-9, f"peak_decel mismatch at trial {i}"
        assert len(tr["t"]) > 0
        assert len(tr["ego_x"]) == len(tr["t"])
        assert len(tr["lead_x"]) == len(tr["t"])
