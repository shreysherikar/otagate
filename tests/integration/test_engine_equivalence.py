"""Integration tests verifying bit-for-bit equivalence with golden fingerprints and legacy simulation.

Compares compiled release engines across all 600 fixed scenarios and 39 releases
(baseline, coast, 12 hand-made faults, 26 automatic faults) against:
  - golden/sim_fingerprint.npz and golden/judgement_fingerprint.npz (golden files)
  - research/aebsim.py (live side-by-side execution in the same process)

Tolerance is 1e-9 for floating-point quantities; discrete outcomes (collided, violated)
must match exactly.
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from otagate.sim.build import build_engine
from otagate.sim.oracle import OracleConfig, judge
from otagate.sim.scenario import Scenario

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOLDEN_SIM_PATH = REPO_ROOT / "golden" / "sim_fingerprint.npz"
GOLDEN_JUDGE_PATH = REPO_ROOT / "golden" / "judgement_fingerprint.npz"
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"

# Ensure research module can be imported for side-by-side comparison
if str(REPO_ROOT / "research") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "research"))
import aebsim


def get_git_file_content(ref: str, filepath: str) -> str:
    """Read file content from a specific git ref without checking out."""
    res = subprocess.run(
        ["git", "show", f"{ref}:{filepath}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


@pytest.fixture(scope="module")
def golden_sim_data():
    assert GOLDEN_SIM_PATH.exists(), f"Missing {GOLDEN_SIM_PATH}"
    return np.load(GOLDEN_SIM_PATH)


@pytest.fixture(scope="module")
def golden_judge_data():
    assert GOLDEN_JUDGE_PATH.exists(), f"Missing {GOLDEN_JUDGE_PATH}"
    return np.load(GOLDEN_JUDGE_PATH)


def test_baseline_and_coasting_equivalence(golden_sim_data):
    """Verify baseline (role=0) and coasting (role=-1) match legacy fingerprints."""
    scenarios = golden_sim_data["scenarios"]
    seeds = golden_sim_data["seeds"]
    n_scenarios = len(scenarios)

    ctrl_src = get_git_file_content("baseline", "firmware/aeb/controller.py")
    engine = build_engine(ctrl_src, CACHE_DIR)

    # 1. Coasting run (mut = -1 in legacy, index 0 in hand_sim)
    gold_coast = golden_sim_data["hand_sim"][0]
    for i in range(n_scenarios):
        res = engine.run_arr(scenarios[i], int(seeds[i]), role=-1)
        res_arr = np.array(res, dtype=np.float64)
        # Discrete checks
        assert int(res[1]) == int(gold_coast[i, 1]), f"Coasting collided mismatch at scenario {i}"
        # Continuous checks (tol 1e-9)
        diff = np.abs(res_arr - gold_coast[i])
        assert np.all(diff < 1e-9), (
            f"Coasting simulation mismatch at scenario {i}: max diff {np.max(diff)}"
        )

    # 2. Baseline run (mut = 0 in legacy, index 1 in hand_sim)
    gold_base = golden_sim_data["hand_sim"][1]
    for i in range(n_scenarios):
        res = engine.run_arr(scenarios[i], int(seeds[i]), role=0)
        res_arr = np.array(res, dtype=np.float64)
        assert int(res[1]) == int(gold_base[i, 1]), f"Baseline collided mismatch at scenario {i}"
        diff = np.abs(res_arr - gold_base[i])
        assert np.all(diff < 1e-9), (
            f"Baseline simulation mismatch at scenario {i}: max diff {np.max(diff)}"
        )


def test_handmade_faults_equivalence(golden_sim_data, golden_judge_data):
    """Verify all 12 hand-made faults match legacy simulator and oracle fingerprints."""
    scenarios = golden_sim_data["scenarios"]
    seeds = golden_sim_data["seeds"]
    n_scenarios = len(scenarios)

    hand_branches = [
        (1, "release/r01-trigger-threshold-late"),
        (2, "release/r02-required-decel-ego-speed"),
        (3, "release/r03-speed-gate-upper-bound-50"),
        (4, "release/r04-speed-gate-unit-slip"),
        (5, "release/r05-brake-demand-reduced"),
        (6, "release/r06-rate-filter-sluggish"),
        (7, "release/r07-lateral-limit-expanded"),
        (8, "release/r08-brake-release-early"),
        (9, "release/r09-range-quantised"),
        (10, "release/r10-track-drop-on-miss"),
        (11, "release/r11-lowgrip-trigger-floor"),
        (12, "release/r12-speed-gate-upper-bound-56"),
    ]

    base_ctrl_src = get_git_file_content("baseline", "firmware/aeb/controller.py")
    base_engine = build_engine(base_ctrl_src, CACHE_DIR)
    oracle_cfg = OracleConfig.load_default()

    assert len(hand_branches) == 12
    for fault_id, branch_name in hand_branches:
        cand_ctrl_src = get_git_file_content(branch_name, "firmware/aeb/controller.py")
        cand_engine = build_engine(cand_ctrl_src, CACHE_DIR)

        # Legacy index in hand_sim: mut + 1 (since muts are -1, 0, 1..12) -> fault_id + 1
        gold_cand_sim = golden_sim_data["hand_sim"][fault_id + 1]
        # Legacy index in hand_judge: fault_id - 1 (since 1..12 are 0..11)
        gold_cand_judge = golden_judge_data["hand_judge"][fault_id - 1]

        for i in range(n_scenarios):
            sc_arr = scenarios[i]
            seed = int(seeds[i])
            sc_obj = Scenario.from_array(sc_arr)

            # Simulation check
            cand_res = cand_engine.run(sc_obj, seed, role=0)
            cand_res_arr = np.array(cand_res.as_tuple(), dtype=np.float64)

            assert int(cand_res.collided) == int(gold_cand_sim[i, 1]), (
                f"Fault {fault_id} collided mismatch at scenario {i}"
            )
            sim_diff = np.abs(cand_res_arr - gold_cand_sim[i])
            assert np.all(sim_diff < 1e-9), (
                f"Fault {fault_id} sim mismatch at scenario {i}: max diff {np.max(sim_diff)}"
            )

            # Oracle judgement check
            base_res = base_engine.run(sc_obj, seed, role=0)
            coast_res = base_engine.run(sc_obj, seed, role=-1)
            jdg = judge(sc_obj, base_res, cand_res, coast_res, oracle_cfg)

            expected_viol = int(gold_cand_judge[i, 0])
            expected_div = int(gold_cand_judge[i, 5])

            assert int(jdg.violated) == expected_viol, (
                f"Fault {fault_id} oracle violation mismatch at scenario {i}: "
                f"expected {expected_viol}, got {int(jdg.violated)}"
            )
            assert (jdg.req01 or jdg.req02) == jdg.violated, (
                f"Fault {fault_id} req flags inconsistent with violated at scenario {i}"
            )
            assert int(jdg.behaviour_differed) == expected_div, (
                f"Fault {fault_id} behaviour differed mismatch at scenario {i}"
            )


def test_automatic_faults_equivalence(golden_sim_data, golden_judge_data):
    """Verify all 26 automatic faults match legacy simulator and oracle fingerprints."""
    scenarios = golden_sim_data["scenarios"]
    seeds = golden_sim_data["seeds"]
    n_scenarios = len(scenarios)

    base_ctrl_src = get_git_file_content("baseline", "firmware/aeb/controller.py")
    base_engine = build_engine(base_ctrl_src, CACHE_DIR)
    oracle_cfg = OracleConfig.load_default()

    n_auto = golden_sim_data["auto_sim"].shape[0]
    assert n_auto == 26, f"Expected 26 automatic mutants, got {n_auto}"

    for a_idx in range(n_auto):
        branch_name = f"release/auto-{101 + a_idx}"
        cand_ctrl_src = get_git_file_content(branch_name, "firmware/aeb/controller.py")
        cand_engine = build_engine(cand_ctrl_src, CACHE_DIR)

        gold_cand_sim = golden_sim_data["auto_sim"][a_idx]
        gold_cand_judge = golden_judge_data["auto_judge"][a_idx]

        for i in range(n_scenarios):
            sc_arr = scenarios[i]
            seed = int(seeds[i])
            sc_obj = Scenario.from_array(sc_arr)

            # Simulation check
            cand_res = cand_engine.run(sc_obj, seed, role=0)
            cand_res_arr = np.array(cand_res.as_tuple(), dtype=np.float64)

            assert int(cand_res.collided) == int(gold_cand_sim[i, 1]), (
                f"Auto mutant {101 + a_idx} collided mismatch at scenario {i}"
            )
            sim_diff = np.abs(cand_res_arr - gold_cand_sim[i])
            assert np.all(sim_diff < 1e-9), (
                f"Auto mutant {101 + a_idx} sim mismatch at scenario {i}: max diff {np.max(sim_diff)}"
            )

            # Oracle judgement check
            base_res = base_engine.run(sc_obj, seed, role=0)
            coast_res = base_engine.run(sc_obj, seed, role=-1)
            jdg = judge(sc_obj, base_res, cand_res, coast_res, oracle_cfg)

            expected_viol = int(gold_cand_judge[i, 0])
            expected_div = int(gold_cand_judge[i, 5])

            assert int(jdg.violated) == expected_viol, (
                f"Auto mutant {101 + a_idx} oracle violation mismatch at scenario {i}: "
                f"expected {expected_viol}, got {int(jdg.violated)}"
            )
            assert (jdg.req01 or jdg.req02) == jdg.violated, (
                f"Auto mutant {101 + a_idx} req flags inconsistent with violated at scenario {i}"
            )
            assert int(jdg.behaviour_differed) == expected_div, (
                f"Auto mutant {101 + a_idx} behaviour differed mismatch at scenario {i}"
            )


def test_side_by_side_legacy_aebsim_equivalence(golden_sim_data):
    """Side-by-side execution check against research/aebsim.py in the same process.

    Runs the new compiled engine and legacy research/aebsim.py side by side on
    the exact same machine and process for:
      - baseline (role=0 vs mut=0)
      - coasting (role=-1 vs mut=-1)
      - all 12 hand-made faults (release/r01..r12 vs mut=1..12)
      - all 26 automatic faults (release/auto-101..126 vs evaluate_cp)
    over all 600 scenarios. All continuous metrics are verified within 1e-9 tolerance,
    and all discrete outcomes (collided, violated, behaviour_differed) must be exactly equal.
    """
    scenarios = golden_sim_data["scenarios"]
    seeds = golden_sim_data["seeds"]
    n_scenarios = len(scenarios)

    base_ctrl_src = get_git_file_content("baseline", "firmware/aeb/controller.py")
    base_engine = build_engine(base_ctrl_src, CACHE_DIR)
    oracle_cfg = OracleConfig.load_default()

    # 1. Baseline and Coasting direct comparison
    for i in range(n_scenarios):
        sc_arr = scenarios[i]
        seed = int(seeds[i])

        # Baseline
        new_base = base_engine.run_arr(sc_arr, seed, role=0)
        leg_base = aebsim.sim_cp(sc_arr, 0, seed, aebsim.DEFAULT_CP)
        assert int(new_base[1]) == int(leg_base[1]), (
            f"Side-by-side baseline collided mismatch at scenario {i}"
        )
        base_diff = np.abs(np.array(new_base, dtype=np.float64) - leg_base)
        assert np.all(base_diff < 1e-9), (
            f"Side-by-side baseline sim mismatch at scenario {i}: max diff {np.max(base_diff)}"
        )

        # Coasting
        new_coast = base_engine.run_arr(sc_arr, seed, role=-1)
        leg_coast = aebsim.sim_cp(sc_arr, -1, seed, aebsim.DEFAULT_CP)
        assert int(new_coast[1]) == int(leg_coast[1]), (
            f"Side-by-side coasting collided mismatch at scenario {i}"
        )
        coast_diff = np.abs(np.array(new_coast, dtype=np.float64) - leg_coast)
        assert np.all(coast_diff < 1e-9), (
            f"Side-by-side coasting sim mismatch at scenario {i}: max diff {np.max(coast_diff)}"
        )

    # 2. Hand-made faults 1..12
    hand_branches = [
        (1, "release/r01-trigger-threshold-late"),
        (2, "release/r02-required-decel-ego-speed"),
        (3, "release/r03-speed-gate-upper-bound-50"),
        (4, "release/r04-speed-gate-unit-slip"),
        (5, "release/r05-brake-demand-reduced"),
        (6, "release/r06-rate-filter-sluggish"),
        (7, "release/r07-lateral-limit-expanded"),
        (8, "release/r08-brake-release-early"),
        (9, "release/r09-range-quantised"),
        (10, "release/r10-track-drop-on-miss"),
        (11, "release/r11-lowgrip-trigger-floor"),
        (12, "release/r12-speed-gate-upper-bound-56"),
    ]

    assert len(hand_branches) == 12
    for fault_id, branch_name in hand_branches:
        cand_ctrl_src = get_git_file_content(branch_name, "firmware/aeb/controller.py")
        cand_engine = build_engine(cand_ctrl_src, CACHE_DIR)

        for i in range(n_scenarios):
            sc_arr = scenarios[i]
            seed = int(seeds[i])
            sc_obj = Scenario.from_array(sc_arr)

            # Simulation direct comparison
            new_sim = cand_engine.run(sc_obj, seed, role=0)
            new_sim_arr = np.array(new_sim.as_tuple(), dtype=np.float64)
            leg_sim = aebsim.sim_cp(sc_arr, fault_id, seed, aebsim.DEFAULT_CP)

            assert int(new_sim.collided) == int(leg_sim[1]), (
                f"Side-by-side fault {fault_id} collided mismatch at scenario {i}"
            )
            sim_diff = np.abs(new_sim_arr - leg_sim)
            assert np.all(sim_diff < 1e-9), (
                f"Side-by-side fault {fault_id} sim mismatch at scenario {i}: max diff {np.max(sim_diff)}"
            )

            # Oracle direct comparison
            base_res = base_engine.run(sc_obj, seed, role=0)
            coast_res = base_engine.run(sc_obj, seed, role=-1)
            new_jdg = judge(sc_obj, base_res, new_sim, coast_res, oracle_cfg)
            leg_jdg = aebsim.evaluate2(sc_arr, fault_id, seed)

            assert int(new_jdg.violated) == int(leg_jdg[0]), (
                f"Side-by-side fault {fault_id} violation mismatch at scenario {i}"
            )
            assert int(new_jdg.behaviour_differed) == int(leg_jdg[5]), (
                f"Side-by-side fault {fault_id} behaviour differed mismatch at scenario {i}"
            )

    # 3. Automatic faults 101..126
    automut_path = REPO_ROOT / "research" / "automut_screen.json"
    with open(automut_path, "r", encoding="utf-8") as f:
        automut_all = json.load(f)
    kept_automut = [m for m in automut_all if m.get("screen_rate", 0) >= 0.0002]
    assert len(kept_automut) == 26

    for a_idx, m_info in enumerate(kept_automut):
        branch_name = f"release/auto-{101 + a_idx}"
        cand_ctrl_src = get_git_file_content(branch_name, "firmware/aeb/controller.py")
        cand_engine = build_engine(cand_ctrl_src, CACHE_DIR)
        leg_cp = np.array(m_info["cp"], dtype=np.float64)

        for i in range(n_scenarios):
            sc_arr = scenarios[i]
            seed = int(seeds[i])
            sc_obj = Scenario.from_array(sc_arr)

            # Simulation direct comparison
            new_sim = cand_engine.run(sc_obj, seed, role=0)
            new_sim_arr = np.array(new_sim.as_tuple(), dtype=np.float64)
            leg_sim = aebsim.sim_cp(sc_arr, 0, seed, leg_cp)

            assert int(new_sim.collided) == int(leg_sim[1]), (
                f"Side-by-side auto {101 + a_idx} collided mismatch at scenario {i}"
            )
            sim_diff = np.abs(new_sim_arr - leg_sim)
            assert np.all(sim_diff < 1e-9), (
                f"Side-by-side auto {101 + a_idx} sim mismatch at scenario {i}: max diff {np.max(sim_diff)}"
            )

            # Oracle direct comparison
            base_res = base_engine.run(sc_obj, seed, role=0)
            coast_res = base_engine.run(sc_obj, seed, role=-1)
            new_jdg = judge(sc_obj, base_res, new_sim, coast_res, oracle_cfg)
            leg_jdg = aebsim.evaluate_cp(sc_arr, leg_cp, seed)

            assert int(new_jdg.violated) == int(leg_jdg[0]), (
                f"Side-by-side auto {101 + a_idx} violation mismatch at scenario {i}"
            )
            assert int(new_jdg.behaviour_differed) == int(leg_jdg[5]), (
                f"Side-by-side auto {101 + a_idx} behaviour differed mismatch at scenario {i}"
            )
