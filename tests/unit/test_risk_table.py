"""Unit tests verifying declarative impact graph and risk scoring against golden reference data."""

import json
from pathlib import Path

import pytest

from otagate.risk.graph import ImpactGraph
from otagate.risk.score import TierConfig, risk

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOLDEN_RISK_PATH = REPO_ROOT / "golden" / "risk_table.json"
IMPACT_GRAPH_PATH = REPO_ROOT / "config" / "impact_graph.yaml"
TIERS_PATH = REPO_ROOT / "config" / "tiers.yaml"


@pytest.fixture(scope="module")
def impact_graph():
    return ImpactGraph(IMPACT_GRAPH_PATH)


@pytest.fixture(scope="module")
def tier_config():
    return TierConfig.from_yaml(TIERS_PATH)


@pytest.fixture(scope="module")
def golden_risk_table():
    assert GOLDEN_RISK_PATH.exists(), f"Missing {GOLDEN_RISK_PATH}"
    with open(GOLDEN_RISK_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def test_reference_distances_and_scores(impact_graph, tier_config):
    """Verify that BFS distances, scores, and tiers match the golden reference table."""
    expected_table = {
        "ttc_trigger": {"R1": 1, "R2": 1, "score": 9.0, "tier": 2},
        "speed_gate": {"R1": 1, "R2": 2, "score": 7.0, "tier": 2},
        "lateral_gate": {"R1": 2, "R2": 1, "score": 6.5, "tier": 1},
        "track_mgmt": {"R1": 2, "R2": 1, "score": 6.5, "tier": 1},
        "brake_actuation": {"R1": 1, "R2": None, "score": 5.0, "tier": 1},
        "sensor_filter": {"R1": 2, "R2": 2, "score": 4.5, "tier": 1},
    }

    for block, exp in expected_table.items():
        d_r1 = impact_graph.shortest_distance(block, "R1")
        d_r2 = impact_graph.shortest_distance(block, "R2")
        assert d_r1 == exp["R1"], (
            f"Distance R1 mismatch for {block}: got {d_r1}, expected {exp['R1']}"
        )
        assert d_r2 == exp["R2"], (
            f"Distance R2 mismatch for {block}: got {d_r2}, expected {exp['R2']}"
        )

        res = risk({block}, impact_graph, tier_config)
        assert abs(res.score - exp["score"]) < 1e-9, (
            f"Score mismatch for {block}: {res.score} vs {exp['score']}"
        )
        assert res.tier == exp["tier"], f"Tier mismatch for {block}: {res.tier} vs {exp['tier']}"
        assert not res.unmapped
        assert not res.is_non_functional

    # Test non-functional change (score 0.0, tier 0)
    res_none = risk(set(), impact_graph, tier_config, is_non_functional=True)
    assert res_none.score == 0.0
    assert res_none.tier == 0
    assert res_none.budget == 20
    assert res_none.is_non_functional


def test_reproduce_golden_risk_table_json(impact_graph, tier_config, golden_risk_table):
    """Verify exact equivalence with golden/risk_table.json."""
    for block_name, expected_info in golden_risk_table.items():
        if block_name == "none":
            res = risk(set(), impact_graph, tier_config, is_non_functional=True)
        else:
            res = risk({block_name}, impact_graph, tier_config)

        assert abs(res.score - expected_info["score"]) < 1e-9, (
            f"Score mismatch for {block_name}: got {res.score}, expected {expected_info['score']}"
        )
        assert res.tier == expected_info["tier"], (
            f"Tier mismatch for {block_name}: got {res.tier}, expected {expected_info['tier']}"
        )


def test_unmapped_escalates_to_highest_tier(impact_graph, tier_config):
    """Verify fail-safe rule: unmapped change forces highest tier with warning."""
    res = risk(set(), impact_graph, tier_config, unmapped=True, warning="Syntax error")
    assert res.unmapped is True
    assert res.tier == 2
    assert res.budget == 500
    assert "Syntax error" in (res.warning or "")


def test_multiple_blocks_minimum_distance(impact_graph, tier_config):
    """Verify that multiple changed blocks take the minimum distance per requirement."""
    # ttc_trigger (R1=1, R2=1) + sensor_filter (R1=2, R2=2) -> min(R1)=1, min(R2)=1 -> score 9.0
    res_combined = risk({"ttc_trigger", "sensor_filter"}, impact_graph, tier_config)
    assert res_combined.score == 9.0
    assert res_combined.tier == 2

    # brake_actuation (R1=1, R2=none) + sensor_filter (R1=2, R2=2) -> min(R1)=1, min(R2)=2
    # R1: 5 / 1 = 5.0, R2: 4 / 2 = 2.0 -> score = 7.0 (Tier 2)
    res_bs = risk({"brake_actuation", "sensor_filter"}, impact_graph, tier_config)
    assert abs(res_bs.score - 7.0) < 1e-9
    assert res_bs.tier == 2


def test_tier_config_uses_yaml_thresholds_and_validates(impact_graph, tmp_path: Path) -> None:
    """Tier assignment respects tiers.yaml bounds dynamically and rejects malformed configs."""
    shifted_yaml = tmp_path / "tiers_shifted.yaml"
    shifted_yaml.write_text(
        (
            "tiers:\n"
            "  0:\n"
            "    budget: 25\n"
            "    min_score: 0.0\n"
            "    max_score: 5.0\n"
            "  1:\n"
            "    budget: 120\n"
            "    min_score: 5.0\n"
            "    max_score: 10.0\n"
            "  2:\n"
            "    budget: 600\n"
            "    min_score: 10.0\n"
            "    max_score: null\n"
            "unmapped_tier: 2\n"
        ),
        encoding="utf-8",
    )
    shifted = TierConfig.from_yaml(shifted_yaml)

    # ttc_trigger has score 9.0 -> with shifted threshold [5.0, 10.0) it resolves to Tier 1
    res_ttc = risk({"ttc_trigger"}, impact_graph, shifted)
    assert res_ttc.score == 9.0
    assert res_ttc.tier == 1
    assert res_ttc.budget == 120

    # sensor_filter has score 4.5 -> falls into [0.0, 5.0) Tier 0
    res_sf = risk({"sensor_filter"}, impact_graph, shifted)
    assert res_sf.score == 4.5
    assert res_sf.tier == 0
    assert res_sf.budget == 25

    gap_yaml = tmp_path / "tiers_gap.yaml"
    gap_yaml.write_text(
        (
            "tiers:\n"
            "  0:\n"
            "    budget: 20\n"
            "    min_score: 0.0\n"
            "    max_score: 3.0\n"
            "  1:\n"
            "    budget: 100\n"
            "    min_score: 4.0\n"
            "    max_score: null\n"
            "unmapped_tier: 1\n"
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Gap in score thresholds"):
        TierConfig.from_yaml(gap_yaml)

    bad_unmapped = tmp_path / "tiers_bad_unmapped.yaml"
    bad_unmapped.write_text(
        "tiers:\n  0:\n    budget: 20\n    min_score: 0.0\n    max_score: null\nunmapped_tier: 2\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unmapped_tier"):
        TierConfig.from_yaml(bad_unmapped)
