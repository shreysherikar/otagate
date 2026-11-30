"""Unit tests validating Pydantic schemas for gate events."""

import json

from otagate.service.schemas import (
    CoverageDict,
    CoverageEvent,
    DiffEvent,
    DiffFile,
    GateStartedEvent,
    ImpactEvent,
    ReachableRequirement,
    RiskEvent,
    RiskTermItem,
    RunEvent,
    RunResultDict,
    StageEvent,
    VerdictEvent,
)


def test_gate_started_event_serialization():
    evt = GateStartedEvent(
        ts="2026-11-30T10:00:00Z",
        gate_run_id="run-1234",
        base="baseline",
        head="release/r11-lowgrip-trigger-floor",
        base_sha="0123456789abcdef0123456789abcdef01234567",
        head_sha="fedcba9876543210fedcba9876543210fedcba98",
        seed=1,
        budget_override=None,
    )
    raw = evt.model_dump_json()
    data = json.loads(raw)
    assert data["type"] == "gate_started"
    assert data["base"] == "baseline"
    assert data["seed"] == 1


def test_stage_event_validation():
    evt = StageEvent(
        ts="2026-11-30T10:00:01Z",
        gate_run_id="run-1234",
        name="diff",
        status="started",
    )
    assert evt.type == "stage"
    assert evt.name == "diff"


def test_diff_event_serialization():
    df = DiffFile(
        path="firmware/aeb/controller.py", added=2, removed=1, blocks_touched=["ttc_trigger"]
    )
    evt = DiffEvent(
        ts="2026-11-30T10:00:02Z",
        gate_run_id="run-1234",
        files=[df],
        patch="--- a\n+++ b\n",
        truncated=False,
    )
    assert len(evt.files) == 1
    assert evt.files[0].blocks_touched == ["ttc_trigger"]


def test_impact_event_serialization():
    req = ReachableRequirement(id="REQ-AEB-01", distance=1, criticality=5)
    evt = ImpactEvent(
        ts="2026-11-30T10:00:03Z",
        gate_run_id="run-1234",
        blocks=["ttc_trigger"],
        reachable_requirements=[req],
        graph_subset={"nodes": [], "edges": []},
    )
    assert evt.reachable_requirements[0].id == "REQ-AEB-01"


def test_risk_event_serialization():
    term = RiskTermItem(
        requirement="REQ-AEB-01",
        criticality=5,
        distance=1,
        via_block="ttc_trigger",
        contribution=5.0,
    )
    evt = RiskEvent(
        ts="2026-11-30T10:00:04Z",
        gate_run_id="run-1234",
        score=9.0,
        terms=[term],
        tier=2,
        budget=500,
    )
    assert evt.tier == 2
    assert evt.budget == 500


def test_run_event_serialization():
    rr = RunResultDict(min_gap=1.05, collided=False, impact=0.0, peak_decel=4.0)
    evt = RunEvent(
        ts="2026-11-30T10:00:05Z",
        gate_run_id="run-1234",
        index=1,
        source="near_miss",
        scenario={
            "v0": 50.0,
            "gap0": 30.0,
            "vl_frac": 0.5,
            "a_lead": 2.0,
            "mu": 0.6,
            "lat": 0.5,
            "sigma": 0.1,
            "p_drop": 0.05,
        },
        seed=5000001,
        baseline=rr,
        candidate=rr,
        coast=rr,
        req01=True,
        req02=True,
        violated=False,
    )
    assert evt.index == 1
    assert not evt.violated


def test_coverage_and_verdict_events():
    cov = CoverageDict(
        runs=39,
        near_miss_replays=28,
        false_activation_probes=8,
        fresh_samples=3,
        behaviour_differed_from_baseline=12,
        req01_checked=39,
        req02_checked=30,
        operating_domain_cells="32 of 576",
        mc_dc="not measured",
    )
    cov_evt = CoverageEvent(
        ts="2026-11-30T10:00:06Z",
        gate_run_id="run-1234",
        coverage=cov,
    )
    assert cov_evt.coverage.mc_dc == "not measured"

    verdict_evt = VerdictEvent(
        ts="2026-11-30T10:00:07Z",
        gate_run_id="run-1234",
        verdict="NO-GO",
        runs=39,
        first_failure_run=39,
        evidence_dir="evidence/head-run-1234",
    )
    assert verdict_evt.verdict == "NO-GO"
    assert verdict_evt.first_failure_run == 39
