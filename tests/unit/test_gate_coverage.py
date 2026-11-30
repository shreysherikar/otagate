"""Unit tests validating operating domain coverage metrics and binning."""

from otagate.gate.coverage import CoverageTracker, compute_cell_id
from otagate.sim.scenario import Scenario


def test_compute_cell_id_boundaries():
    # Lower bound vector: [15, 15, 0, 0, 0.4, 0, 0, 0]
    lo_vec = [15.0, 15.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0]
    cell_lo = compute_cell_id(lo_vec)
    assert cell_lo == (0, 0, 0, 0, 0)

    # Upper bound vector: [60, 80, 1.1, 4.0, 1.0, 3.2, 0.4, 0.3]
    hi_vec = [60.0, 80.0, 1.1, 4.0, 1.0, 3.2, 0.4, 0.3]
    cell_hi = compute_cell_id(hi_vec)
    assert cell_hi == (3, 3, 3, 2, 2)


def test_coverage_tracker_recording():
    tracker = CoverageTracker()
    sc = Scenario(
        v0=30.0,
        gap0=40.0,
        vl_frac=0.5,
        a_lead=1.0,
        mu=0.7,
        lat=0.5,
        sigma=0.05,
        p_drop=0.02,
    )

    tracker.record_run(
        scenario=sc,
        source="near_miss",
        behaviour_differed=True,
        req01_applicable=True,
        req02_applicable=False,
    )
    tracker.record_run(
        scenario=sc,
        source="false_activation_probe",
        behaviour_differed=False,
        req01_applicable=False,
        req02_applicable=True,
    )
    tracker.record_run(
        scenario=sc,
        source="fresh",
        behaviour_differed=True,
        req01_applicable=True,
        req02_applicable=True,
    )

    d = tracker.to_dict()
    assert d["runs"] == 3
    assert d["near_miss_replays"] == 1
    assert d["false_activation_probes"] == 1
    assert d["fresh_samples"] == 1
    assert d["behaviour_differed_from_baseline"] == 2
    assert d["req01_checked"] == 2
    assert d["req02_checked"] == 2
    assert "1 of 576" in d["operating_domain_cells"]
    assert d["mc_dc"] == "not measured"

    model = tracker.to_schema()
    assert model.runs == 3
    assert model.mc_dc == "not measured"
