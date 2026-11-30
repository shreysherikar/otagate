"""Unit tests for the counterexample shrinker."""

from pathlib import Path

import numpy as np
import pytest

from otagate.experiments.runner import get_git_file_content
from otagate.gate.shrink import NOMINAL_VALUES, shrink_counterexample
from otagate.sim.build import build_engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.sim.scenario import Scenario

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


@pytest.fixture(scope="module")
def engines():
    base_src = get_git_file_content(REPO_ROOT, "baseline", "firmware/aeb/controller.py")
    r11_src = get_git_file_content(
        REPO_ROOT, "release/r11-lowgrip-trigger-floor", "firmware/aeb/controller.py"
    )
    return build_engine(base_src, CACHE_DIR), build_engine(r11_src, CACHE_DIR)


def test_shrinker_preserves_violation_and_simplifies(engines):
    engine_base, engine_cand = engines
    oracle_cfg = OracleConfig()

    # Golden failing scenario for r11
    x_orig = np.array(
        [
            56.57140733,
            24.31238478,
            0.3367171,
            3.08812543,
            0.41499525,
            0.67299691,
            0.21045952,
            0.20785078,
        ]
    )
    seed = 5003997

    sc_orig = Scenario.from_array(x_orig)
    res_b = engine_base.run(sc_orig, seed, role=0)
    res_c = engine_cand.run(sc_orig, seed, role=0)
    res_n = engine_base.run(sc_orig, seed, role=-1)
    j_orig = judge(sc_orig, res_b, res_c, res_n, oracle_cfg)
    assert j_orig.violated, "Initial scenario must violate oracle"

    # Count original non-nominal parameters
    non_nom_orig = sum(abs(x_orig[i] - NOMINAL_VALUES[i]) > 1e-3 for i in range(8))

    shrunk = shrink_counterexample(
        scenario=sc_orig,
        seed=seed,
        engine_base=engine_base,
        engine_cand=engine_cand,
        engine_coast=engine_base,
        oracle_cfg=oracle_cfg,
        max_evals=100,
    )

    # Shrunk scenario must still violate oracle
    res_sb = engine_base.run(shrunk.shrunk_scenario, seed, role=0)
    res_sc = engine_cand.run(shrunk.shrunk_scenario, seed, role=0)
    res_sn = engine_base.run(shrunk.shrunk_scenario, seed, role=-1)
    j_shrunk = judge(shrunk.shrunk_scenario, res_sb, res_sc, res_sn, oracle_cfg)
    assert j_shrunk.violated, "Shrunk scenario must still violate oracle"

    # Shrunk scenario must have no more non-nominal parameters than original
    x_shrunk = shrunk.shrunk_scenario.as_array()
    non_nom_shrunk = sum(abs(x_shrunk[i] - NOMINAL_VALUES[i]) > 1e-3 for i in range(8))
    assert non_nom_shrunk <= non_nom_orig
    assert shrunk.evaluations <= 100
    assert len(shrunk.necessary_parameters) > 0
