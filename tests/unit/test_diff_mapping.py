"""Unit tests verifying diff extraction, AST mapping, and release branch classification."""

import json
import subprocess
from pathlib import Path

import pytest

from otagate.diff.astmap import ControllerASTMapper
from otagate.diff.gitdiff import FileChange, changed_files, unified_patch
from otagate.risk.graph import ImpactGraph
from otagate.risk.score import TierConfig, risk

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BLOCKS_CONFIG_PATH = REPO_ROOT / "config" / "blocks.yaml"
IMPACT_GRAPH_PATH = REPO_ROOT / "config" / "impact_graph.yaml"
TIERS_PATH = REPO_ROOT / "config" / "tiers.yaml"


@pytest.fixture(scope="module")
def mapper():
    return ControllerASTMapper(BLOCKS_CONFIG_PATH)


@pytest.fixture(scope="module")
def impact_graph():
    return ImpactGraph(IMPACT_GRAPH_PATH)


@pytest.fixture(scope="module")
def tier_config():
    return TierConfig.from_yaml(TIERS_PATH)


def test_refactor_branch_r00_scores_zero(mapper, impact_graph, tier_config):
    """Verify release/r00-refactor has no functional change, scores 0, Tier 0."""
    cf = changed_files(REPO_ROOT, base="baseline", head="release/r00-refactor")
    old_srcs = {
        f.path: subprocess.check_output(
            ["git", "show", f"baseline:{f.path}"], cwd=REPO_ROOT, text=True
        )
        for f in cf
        if f.path.endswith(".py")
    }
    new_srcs = {
        f.path: subprocess.check_output(
            ["git", "show", f"release/r00-refactor:{f.path}"], cwd=REPO_ROOT, text=True
        )
        for f in cf
        if f.path.endswith(".py")
    }

    res_map = mapper.map_changes(cf, old_srcs, new_srcs)
    assert res_map.blocks == set()
    assert res_map.is_non_functional is True
    assert not res_map.unmapped

    res_risk = risk(
        res_map.blocks,
        impact_graph,
        tier_config,
        unmapped=res_map.unmapped,
        is_non_functional=res_map.is_non_functional,
    )
    assert res_risk.score == 0.0
    assert res_risk.tier == 0
    assert res_risk.budget == 20


def test_handmade_fault_branches_mapping(mapper, impact_graph, tier_config):
    """Verify all 12 hand-made fault branches map to their expected block, score, and tier."""
    expected_mapping = {
        1: ("ttc_trigger", 9.0, 2),
        2: ("ttc_trigger", 9.0, 2),
        3: ("speed_gate", 7.0, 2),
        4: ("speed_gate", 7.0, 2),
        5: ("brake_actuation", 5.0, 1),
        6: ("sensor_filter", 4.5, 1),
        7: ("lateral_gate", 6.5, 1),
        8: ("brake_actuation", 5.0, 1),
        9: ("sensor_filter", 4.5, 1),
        10: ("track_mgmt", 6.5, 1),
        11: ("ttc_trigger", 9.0, 2),
        12: ("speed_gate", 7.0, 2),
    }

    assert len(expected_mapping) == 12
    for fault_id, (exp_block, exp_score, exp_tier) in expected_mapping.items():
        branch_matches = (
            subprocess.check_output(
                ["git", "branch", "--list", f"*r{fault_id:02d}*"], cwd=REPO_ROOT, text=True
            )
            .strip()
            .split()
        )
        assert branch_matches, f"Branch for fault {fault_id} not found"
        branch_name = branch_matches[-1]

        cf = changed_files(REPO_ROOT, base="baseline", head=branch_name)
        assert len(cf) > 0, f"Expected non-empty diff for {branch_name}"
        old_srcs = {
            f.path: subprocess.check_output(
                ["git", "show", f"baseline:{f.path}"], cwd=REPO_ROOT, text=True
            )
            for f in cf
            if f.path.endswith(".py")
        }
        new_srcs = {
            f.path: subprocess.check_output(
                ["git", "show", f"{branch_name}:{f.path}"], cwd=REPO_ROOT, text=True
            )
            for f in cf
            if f.path.endswith(".py")
        }

        res_map = mapper.map_changes(cf, old_srcs, new_srcs)
        assert res_map.blocks == {exp_block}, (
            f"Branch {branch_name}: expected block {exp_block}, got {res_map.blocks}"
        )
        assert not res_map.unmapped

        res_risk = risk(
            res_map.blocks,
            impact_graph,
            tier_config,
            unmapped=res_map.unmapped,
            is_non_functional=res_map.is_non_functional,
        )
        assert abs(res_risk.score - exp_score) < 1e-9, (
            f"Branch {branch_name}: expected score {exp_score}, got {res_risk.score}"
        )
        assert res_risk.tier == exp_tier, (
            f"Branch {branch_name}: expected tier {exp_tier}, got {res_risk.tier}"
        )


def test_automatic_fault_branches_mapping(mapper, impact_graph, tier_config):
    """Verify all 26 automatic constant-mutant branches map to their expected block."""
    automut_path = REPO_ROOT / "research" / "automut_screen.json"
    with open(automut_path, "r", encoding="utf-8") as f:
        automut_all = json.load(f)
    kept_automut = [m for m in automut_all if m.get("screen_rate", 0) >= 0.0002]
    assert len(kept_automut) == 26

    for a_idx, m_info in enumerate(kept_automut):
        branch_name = f"release/auto-{101 + a_idx}"
        exp_func = m_info["func"]

        cf = changed_files(REPO_ROOT, base="baseline", head=branch_name)
        assert len(cf) > 0, f"Expected non-empty diff for {branch_name}"
        old_srcs = {
            f.path: subprocess.check_output(
                ["git", "show", f"baseline:{f.path}"], cwd=REPO_ROOT, text=True
            )
            for f in cf
            if f.path.endswith(".py")
        }
        new_srcs = {
            f.path: subprocess.check_output(
                ["git", "show", f"{branch_name}:{f.path}"], cwd=REPO_ROOT, text=True
            )
            for f in cf
            if f.path.endswith(".py")
        }

        res_map = mapper.map_changes(cf, old_srcs, new_srcs)
        assert res_map.blocks == {exp_func}, (
            f"Auto branch {branch_name}: expected block {exp_func}, got {res_map.blocks}"
        )
        assert not res_map.unmapped


def test_unmappable_change_yields_tier_2_with_warning(mapper, impact_graph, tier_config):
    """Test fixture: a new unknown function not in blocks.yaml yields tier 2 with warning."""
    base_src = "def closing_basis(ve, vc_f):\n    return vc_f\n"
    # Added new unmapped function
    cand_src = (
        "def closing_basis(ve, vc_f):\n    return vc_f\n\n"
        "def unknown_experimental_feature(x):\n    return x * 2\n"
    )

    fake_change = FileChange(
        path="firmware/aeb/controller.py",
        added_lines=3,
        deleted_lines=0,
        new_line_ranges=[(4, 2)],
        old_line_ranges=[],
    )

    res_map = mapper.map_changes(
        [fake_change],
        {"firmware/aeb/controller.py": base_src},
        {"firmware/aeb/controller.py": cand_src},
    )

    assert res_map.unmapped is True
    assert "unknown_experimental_feature" in (res_map.warning or "")

    res_risk = risk(
        res_map.blocks,
        impact_graph,
        tier_config,
        unmapped=res_map.unmapped,
        is_non_functional=res_map.is_non_functional,
        warning=res_map.warning,
    )

    assert res_risk.unmapped is True
    assert res_risk.tier == 2
    assert res_risk.budget == 500
    assert res_risk.warning is not None


def test_directory_diff_support(tmp_path):
    """Verify changed_files and unified_patch work with two directories (base_dir / head_dir)."""
    base_dir = tmp_path / "base"
    head_dir = tmp_path / "head"
    base_dir.mkdir()
    head_dir.mkdir()

    (base_dir / "test.txt").write_text("line1\nline2\n", encoding="utf-8")
    (head_dir / "test.txt").write_text("line1\nmodified_line2\nline3\n", encoding="utf-8")

    patch = unified_patch(REPO_ROOT, base_dir=base_dir, head_dir=head_dir)
    assert "modified_line2" in patch

    changes = changed_files(REPO_ROOT, base_dir=base_dir, head_dir=head_dir)
    assert len(changes) == 1
    assert changes[0].path.endswith("test.txt")
    assert changes[0].added_lines == 2
    assert changes[0].deleted_lines == 1


def test_non_firmware_files_do_not_affect_blocks_or_risk(mapper, impact_graph, tier_config):
    """Changes outside firmware/ leave blocks, unmapped flag, and risk score unchanged."""
    non_fw_changes = [
        FileChange("src/otagate/cli.py", 10, 2, [(1, 10)], [(1, 2)]),
        FileChange("tests/unit/test_cli.py", 25, 0, [(1, 25)], []),
        FileChange("web/src/App.tsx", 3, 1, [(1, 3)], [(1, 1)]),
        FileChange(".github/workflows/ota-gate.yml", 5, 1, [(1, 5)], [(1, 1)]),
        FileChange("scripts/run_ci_locally.py", 12, 0, [(1, 12)], []),
        FileChange("docs/adr/0003-ci-gate-architecture.md", 8, 0, [(1, 8)], []),
        FileChange("docs/reference.txt", 4, 1, [(1, 4)], [(1, 1)]),
    ]
    res_only_outside = mapper.map_changes(non_fw_changes, {}, {})
    assert res_only_outside.blocks == set()
    assert res_only_outside.unmapped is False
    assert res_only_outside.is_non_functional is True
    risk_outside = risk(
        res_only_outside.blocks,
        impact_graph,
        tier_config,
        unmapped=res_only_outside.unmapped,
        is_non_functional=res_only_outside.is_non_functional,
    )
    assert risk_outside.score == 0.0
    assert risk_outside.tier == 0
    assert risk_outside.budget == 20

    # Combined with a real firmware constant change -> only the firmware block counts
    base_ctrl = "A_BRAKE = 9.0\n"
    cand_ctrl = "A_BRAKE = 3.5\n"
    combined = [
        *non_fw_changes,
        FileChange("firmware/aeb/controller.py", 1, 1, [(1, 1)], [(1, 1)]),
    ]
    res_combined = mapper.map_changes(
        combined,
        {"firmware/aeb/controller.py": base_ctrl},
        {"firmware/aeb/controller.py": cand_ctrl},
    )
    assert res_combined.blocks == {"brake_actuation"}
    assert res_combined.unmapped is False
    risk_combined = risk(
        res_combined.blocks,
        impact_graph,
        tier_config,
        unmapped=res_combined.unmapped,
        is_non_functional=res_combined.is_non_functional,
    )
    assert risk_combined.score == 5.0
    assert risk_combined.tier == 1
    assert risk_combined.budget == 100


def test_unknown_firmware_files_escalate_as_unmapped(mapper, impact_graph, tier_config):
    """Modified or added files under firmware/ outside controller.py and non_safety_globs escalate risk."""
    for fw_path, old_src, new_src in [
        ("firmware/aeb/new_module.py", "", "def helper(x):\n    return x\n"),
        ("firmware/aeb/__init__.py", "", "OVERRIDE_BRAKE = 0.5\n"),
    ]:
        fc = [FileChange(fw_path, 2, 0, [(1, 2)], [])]
        res_map = mapper.map_changes(fc, {fw_path: old_src}, {fw_path: new_src})
        assert res_map.unmapped is True
        assert res_map.is_non_functional is False
        assert fw_path in (res_map.warning or "")

        res_risk = risk(
            res_map.blocks,
            impact_graph,
            tier_config,
            unmapped=res_map.unmapped,
            is_non_functional=res_map.is_non_functional,
            warning=res_map.warning,
        )
        assert res_risk.unmapped is True
        assert res_risk.tier == 2
        assert res_risk.budget == 500
        assert res_risk.score == 9.0

    # Combined with a Tier-1 controller edit -> unmapped firmware file still forces Tier 2
    combined_fw = [
        FileChange("firmware/aeb/controller.py", 1, 1, [(1, 1)], [(1, 1)]),
        FileChange("firmware/aeb/__init__.py", 1, 0, [(1, 1)], []),
    ]
    res_comb = mapper.map_changes(
        combined_fw,
        {"firmware/aeb/controller.py": "A_BRAKE = 9.0\n", "firmware/aeb/__init__.py": ""},
        {
            "firmware/aeb/controller.py": "A_BRAKE = 3.5\n",
            "firmware/aeb/__init__.py": "FLAG = 1\n",
        },
    )
    assert res_comb.blocks == {"brake_actuation"}
    assert res_comb.unmapped is True
    risk_comb = risk(
        res_comb.blocks,
        impact_graph,
        tier_config,
        unmapped=res_comb.unmapped,
        is_non_functional=res_comb.is_non_functional,
        warning=res_comb.warning,
    )
    assert risk_comb.tier == 2
    assert risk_comb.budget == 500
    assert risk_comb.score == 9.0


def test_gitdiff_brace_rename_preserves_firmware_prefix(tmp_path, mapper):
    """Regression D-001: brace renames inside firmware/ retain prefix and escalate as unmapped."""
    import os

    repo_dir = tmp_path / "rename_repo"
    fw_dir = repo_dir / "firmware" / "aeb"
    fw_dir.mkdir(parents=True)
    (fw_dir / "old_mod.py").write_text("X = 1\n", encoding="utf-8")

    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "t@e.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "t@e.invalid",
    }
    subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, env=env, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=t@e.invalid",
            "commit",
            "-q",
            "-m",
            "init",
        ],
        cwd=repo_dir,
        env=env,
        check=True,
    )
    subprocess.run(
        ["git", "mv", "firmware/aeb/old_mod.py", "firmware/aeb/new_mod.py"],
        cwd=repo_dir,
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=t@e.invalid",
            "commit",
            "-q",
            "-m",
            "rename",
        ],
        cwd=repo_dir,
        env=env,
        check=True,
    )

    cf = changed_files(repo_dir, base="HEAD~1", head="HEAD")
    assert [c.path for c in cf] == ["firmware/aeb/new_mod.py"]

    res_map = mapper.map_changes(cf, {}, {})
    assert res_map.unmapped is True
    assert "firmware/aeb/new_mod.py" in (res_map.warning or "")
