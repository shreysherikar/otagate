"""Integration tests for the OTA-Gate FastAPI REST and SSE service."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from otagate.gate.config import GateConfig
from otagate.service.api import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    """Create isolated FastAPI TestClient writing evidence packs into tmp_path."""
    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=tmp_path / "evidence",
    )
    app = create_app(repo_root=REPO_ROOT, corpus_path=CORPUS_PATH, cfg=cfg)
    return TestClient(app)


def _parse_sse_stream(raw_text: str) -> list[tuple[int | None, dict]]:
    """Parse SSE text frames into (id, json_payload) pairs."""
    frames: list[tuple[int | None, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        evt_id: int | None = None
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("id:"):
                evt_id = int(line.split(":", 1)[1].strip())
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            frames.append((evt_id, json.loads("\n".join(data_lines))))
    return frames


def test_api_health_cors_and_openapi(client: TestClient) -> None:
    """Health, OpenAPI docs, and localhost-restricted CORS headers behave properly."""
    resp = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["simulator_label"] == "Simulated: kinematic AEB model (not CARLA)"
    assert body["corpus_available"] is True
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    evil_resp = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert evil_resp.status_code == 200
    assert "access-control-allow-origin" not in evil_resp.headers

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200


def test_api_releases_and_impact_graph(client: TestClient) -> None:
    """Releases endpoint and impact graph endpoint reflect declarative YAML configs."""
    rel_resp = client.get("/api/releases")
    assert rel_resp.status_code == 200
    releases = {r["ref"]: r for r in rel_resp.json()}
    assert "release/r11-lowgrip-trigger-floor" in releases
    r11 = releases["release/r11-lowgrip-trigger-floor"]
    assert r11["blocks"] == ["ttc_trigger"]
    assert r11["score"] == 9.0
    assert r11["tier"] == 2

    assert "release/r00-refactor" in releases
    assert releases["release/r00-refactor"]["tier"] == 0

    ig_resp = client.get("/api/impact-graph")
    assert ig_resp.status_code == 200
    ig = ig_resp.json()
    node_ids = {n["id"] for n in ig["nodes"]}
    assert {"ttc_trigger", "closing_speed", "R1", "R2", "H1", "H2"} <= node_ids
    assert ig["criticalities"] == {"R1": 5, "R2": 4}


def test_api_ref_validation_rejects_traversal_and_unknown_refs(client: TestClient) -> None:
    """API strictly rejects path traversal, git option injection, and nonexistent refs."""
    invalid_payloads = [
        {"base": "baseline", "head": "../../etc/passwd"},
        {"base": "../../etc/passwd", "head": "release/r00-refactor"},
        {"base": "baseline", "head": "-h"},
        {"base": "baseline", "head": "--end-of-options"},
        {"base": "baseline", "head": "baseline..HEAD"},
        {"base": "baseline", "head": "baseline\n"},
        {"base": "baseline", "head": "baseline\x00"},
        {"base": "baseline", "head": "foo\x7fbar"},
        {"base": "baseline", "head": "nonexistent/branch"},
        {"base": "baseline", "head": "release/r11-*"},
        {"base": "baseline", "head": "HEAD;rm -rf /"},
    ]
    for payload in invalid_payloads:
        resp = client.post("/api/gate/runs", json=payload)
        assert resp.status_code == 400, f"Expected 400 for {payload}, got {resp.status_code}"


def test_api_gate_sse_order_caching_evidence_trace_and_verify(client: TestClient) -> None:
    """End-to-end API flow: create run, cache hit, SSE order, resume, download zip, trace, verify."""
    req_body = {
        "base": "baseline",
        "head": "release/r11-lowgrip-trigger-floor",
        "seed": 1,
    }
    create_1 = client.post("/api/gate/runs", json=req_body)
    assert create_1.status_code == 200
    c1_json = create_1.json()
    assert c1_json["cached"] is False
    run_id = c1_json["gate_run_id"]

    # Same inputs hit cache
    create_2 = client.post("/api/gate/runs", json=req_body)
    assert create_2.status_code == 200
    assert create_2.json()["gate_run_id"] == run_id
    assert create_2.json()["cached"] is True

    # fresh=true bypasses cache
    create_fresh = client.post("/api/gate/runs?fresh=true", json=req_body)
    assert create_fresh.status_code == 200
    assert create_fresh.json()["cached"] is False
    assert create_fresh.json()["gate_run_id"] != run_id

    # Stream full SSE events
    sse_resp = client.get(f"/api/gate/runs/{run_id}/events")
    assert sse_resp.status_code == 200
    assert sse_resp.headers.get("x-accel-buffering") == "no"
    frames = _parse_sse_stream(sse_resp.text)
    assert len(frames) > 10

    types = [payload["type"] for _, payload in frames]
    assert types[0] == "gate_started"
    assert types[-1] == "verdict"
    for expected in ("stage", "diff", "impact", "risk", "run", "coverage", "verdict"):
        assert expected in types

    # Ordering sanity checks
    assert types.index("diff") < types.index("impact") < types.index("risk")
    assert types.index("risk") < types.index("run") < types.index("verdict")
    verdict_payload = frames[-1][1]
    assert verdict_payload["verdict"] == "NO-GO"
    assert verdict_payload["first_failure_run"] == 39

    # Last-Event-ID resume
    resume_resp = client.get(
        f"/api/gate/runs/{run_id}/events",
        headers={"Last-Event-ID": "5"},
    )
    assert resume_resp.status_code == 200
    resumed_frames = _parse_sse_stream(resume_resp.text)
    assert resumed_frames[0][0] == 6
    assert resumed_frames[-1][1]["type"] == "verdict"

    # Run summary endpoint
    summary_resp = client.get(f"/api/gate/runs/{run_id}")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["status"] == "completed"
    assert summary["verdict"] == "NO-GO"
    assert summary["runs"] == 39
    assert summary["risk_score"] == 9.0

    # Replay verify endpoint
    verify_resp = client.post(f"/api/gate/runs/{run_id}/verify")
    assert verify_resp.status_code == 200
    verify_data = verify_resp.json()
    assert verify_data["success"] is True
    assert verify_data["status"] == "REPRODUCED"

    # Evidence report HTML
    report_resp = client.get(f"/api/evidence/{run_id}/report")
    assert report_resp.status_code == 200
    assert "NO-GO" in report_resp.text

    # Evidence zip download
    dl_resp = client.get(f"/api/evidence/{run_id}/download")
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(dl_resp.content)) as zf:
        names = set(zf.namelist())
        assert {
            "verdict.json",
            "diff.patch",
            "impact.json",
            "runs.jsonl",
            "report.html",
            "provenance.json",
            "REPRODUCE.md",
            "counterexamples/1/scenario.json",
            "counterexamples/1/baseline.npz",
            "counterexamples/1/candidate.npz",
            "counterexamples/1/coast.npz",
        } <= names

    # Trace endpoint shape (default downsampled <= 600 points, and full=1)
    for role in ("baseline", "candidate", "coast"):
        tr_resp = client.get(f"/api/evidence/{run_id}/trace?n=1&role={role}")
        assert tr_resp.status_code == 200
        tr = tr_resp.json()
        assert tr["role"] == role
        assert tr["length"] <= 600
        assert tr["length"] == len(tr["t"]) == len(tr["gap"]) == len(tr["decel_applied"])
        assert tr["simulator_label"] == "Simulated: kinematic AEB model (not CARLA)"

    tr_full = client.get(f"/api/evidence/{run_id}/trace?n=1&role=candidate&full=1")
    assert tr_full.status_code == 200
    assert tr_full.json()["downsampled"] is False
    assert tr_full.json()["length"] == tr_full.json()["full_length"]

    # Path traversal rejected on evidence id
    bad_ev = client.get("/api/evidence/bad..id/report")
    assert bad_ev.status_code == 400


def test_api_experiments_summary_and_status_limitations(tmp_path: Path) -> None:
    """Experiments summary reads precomputed results/; status/limitations render YAML/Markdown."""
    default_cfg = GateConfig.load_default(REPO_ROOT)
    app_real = create_app(repo_root=REPO_ROOT, corpus_path=CORPUS_PATH, cfg=default_cfg)
    real_client = TestClient(app_real)

    exp_resp = real_client.get("/api/experiments/summary")
    assert exp_resp.status_code == 200
    exp = exp_resp.json()
    assert len(exp["summary_rows"]) > 100
    assert exp["stream"] is not None
    assert exp["sensitivity"] is not None
    assert len(exp["files"]) == 3

    # Verify non-rare aggregates and fault 11 rates against results/results.json
    raw_res = json.loads((REPO_ROOT / "results" / "results.json").read_text(encoding="utf-8"))
    auto_raw = json.loads(
        (REPO_ROOT / "golden" / "automut_screen.json").read_text(encoding="utf-8")
    )
    kept_auto = [m for m in auto_raw if m.get("screen_rate", 0) >= 0.0002]
    hand_common = set(range(1, 13)) - {1, 2, 9, 11}
    auto_common = {101 + i for i, m in enumerate(kept_auto) if m["screen_rate"] >= 0.01}

    by_set = {item["set_id"]: item for item in exp["non_rare_summary"]}
    assert by_set["hand_common"]["fault_count"] == len(hand_common) == 8
    assert by_set["auto_common"]["fault_count"] == len(auto_common) == 19
    for s_id, fset in (("hand_common", hand_common), ("auto_common", auto_common)):
        for m in ("random", "ours", "ours_wrongdiff", "search"):
            matching = [r for r in raw_res if r["method"] == m and r["mut"] in fset]
            assert len(matching) > 0, f"No matching trials for set={s_id}, method={m}"
            expected_rate = round(
                sum(1 for r in matching if r["first"] is not None and r["first"] <= 100)
                / len(matching),
                6,
            )
            assert abs(by_set[s_id]["rates"][m] - expected_rate) < 1e-6

    r11_stat = exp["fault_stats"]["11"]
    assert r11_stat["rare"] is True
    assert r11_stat["n500_ours"] == 1.0
    assert r11_stat["n500_random"] == 0.775

    # Test /api/status and /api/limitations with isolated repo dir fixture
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir(parents=True)
    (docs_dir / "STATUS.yaml").write_text(
        "implemented:\n  - Kinematic AEB simulator\nplanned:\n  - CARLA backend\n",
        encoding="utf-8",
    )
    (tmp_path / "LIMITATIONS.md").write_text(
        "# Limitations\n\n- Kinematic model only (not CARLA).\n",
        encoding="utf-8",
    )
    app_docs = create_app(repo_root=tmp_path, corpus_path=CORPUS_PATH, cfg=default_cfg)
    docs_client = TestClient(app_docs)

    st_resp = docs_client.get("/api/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["implemented"] == ["Kinematic AEB simulator"]
    assert st_resp.json()["planned"] == ["CARLA backend"]

    lim_resp = docs_client.get("/api/limitations")
    assert lim_resp.status_code == 200
    assert "<h1>Limitations</h1>" in lim_resp.text
    assert "Kinematic model only (not CARLA)." in lim_resp.text


def test_api_aborted_sse_client_does_not_kill_run(client: TestClient) -> None:
    """Disconnecting from SSE mid-stream leaves background run executing to verdict."""
    import time

    create_resp = client.post(
        "/api/gate/runs?fresh=true",
        json={
            "base": "baseline",
            "head": "release/r00-refactor",
            "seed": 1,
            "pace_ms": 5,
        },
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["gate_run_id"]

    # Connect and disconnect immediately after reading first chunk
    with client.stream("GET", f"/api/gate/runs/{run_id}/events") as stream_resp:
        assert stream_resp.status_code == 200
        for line in stream_resp.iter_lines():
            if line.startswith("data:"):
                break

    # Wait for background thread to complete
    for _ in range(100):
        summary = client.get(f"/api/gate/runs/{run_id}").json()
        if summary["status"] == "completed":
            break
        time.sleep(0.05)

    assert summary["status"] == "completed"
    assert summary["verdict"] == "GO"
    assert summary["runs"] == 20

    verify_go = client.post(f"/api/gate/runs/{run_id}/verify")
    assert verify_go.status_code == 200
    assert verify_go.json()["status"] == "NO_COUNTEREXAMPLE"

    go_files = client.get(f"/api/evidence/{run_id}/files")
    assert go_files.status_code == 200
    go_meta = go_files.json()
    assert go_meta["reproduce_commands"] == [
        "otagate gate --base baseline --head release/r00-refactor --seed 1"
    ]
    assert "--counterexample" not in go_meta["reproduce_md"]
    assert "otagate replay" not in go_meta["reproduce_md"]


def test_api_evidence_files_and_shrunk_endpoints(client: TestClient, tmp_path: Path) -> None:
    """Validate /files and /shrunk for valid evidence packs, 404 unknown id, and 400 malformed id."""
    # Malformed ids rejected with 400
    for bad_id in ("bad..id", "bad$id", "bad id"):
        files_bad = client.get(f"/api/evidence/{bad_id}/files")
        assert files_bad.status_code == 400
        shrunk_bad = client.get(f"/api/evidence/{bad_id}/shrunk")
        assert shrunk_bad.status_code == 400

    # Unknown well-formed id returns 404
    files_404 = client.get("/api/evidence/nonexistent-evidence-id/files")
    assert files_404.status_code == 404
    shrunk_404 = client.get("/api/evidence/nonexistent-evidence-id/shrunk")
    assert shrunk_404.status_code == 404

    # Valid evidence pack from failing run r11
    create_resp = client.post(
        "/api/gate/runs",
        json={
            "base": "baseline",
            "head": "release/r11-lowgrip-trigger-floor",
            "seed": 1,
        },
    )
    assert create_resp.status_code == 200
    run_id = create_resp.json()["gate_run_id"]
    sse_resp = client.get(f"/api/gate/runs/{run_id}/events")
    assert sse_resp.status_code == 200

    files_resp = client.get(f"/api/evidence/{run_id}/files")
    assert files_resp.status_code == 200
    files_data = files_resp.json()
    file_paths = {item["path"]: item["size_bytes"] for item in files_data["files"]}
    assert "verdict.json" in file_paths
    assert file_paths["verdict.json"] > 0
    assert "counterexamples/1/shrunk.json" in file_paths
    assert files_data["reproduce_commands"] == [
        f"otagate replay evidence/{files_data['evidence_id']} --counterexample 1"
    ]
    assert str(tmp_path) not in files_data["reproduce_md"]
    assert "C:/" not in files_data["reproduce_md"]
    assert "/Users/" not in files_data["reproduce_md"]
    assert "/home/" not in files_data["reproduce_md"]

    shrunk_resp = client.get(f"/api/evidence/{run_id}/shrunk?n=1")
    assert shrunk_resp.status_code == 200
    shrunk_data = shrunk_resp.json()
    assert shrunk_data["exists"] is True
    assert shrunk_data["counterexample_index"] == 1
    assert "scenario" in shrunk_data["data"]
    assert "original_scenario" in shrunk_data["data"]
    assert "necessary_parameters" in shrunk_data["data"]

    shrunk_missing = client.get(f"/api/evidence/{run_id}/shrunk?n=99")
    assert shrunk_missing.status_code == 200
    assert shrunk_missing.json() == {
        "exists": False,
        "counterexample_index": 99,
        "data": None,
    }


def test_api_race_and_coverage_endpoints(client: TestClient) -> None:
    """Experiment faults, lockstep SSE race, batch race, and coverage endpoints work."""
    faults_resp = client.get("/api/experiments/faults")
    assert faults_resp.status_code == 200
    faults = faults_resp.json()
    assert len(faults) == 38
    assert any(f["fault_id"] == 11 and f["rare"] for f in faults)

    bad_fault = client.post("/api/experiments/race", json={"fault_id": 9999})
    assert bad_fault.status_code == 400
    bad_method = client.post(
        "/api/experiments/race", json={"fault_id": 11, "methods": ["bad", "ours"]}
    )
    assert bad_method.status_code == 400
    missing_race = client.get("/api/experiments/race/nonexistent/events")
    assert missing_race.status_code == 404

    start_resp = client.post(
        "/api/experiments/race",
        json={"fault_id": 11, "methods": ["random", "ours"], "budget": 150, "seeds": [3000, 3000]},
    )
    assert start_resp.status_code == 200
    race_id = start_resp.json()["race_id"]

    sse_resp = client.get(f"/api/experiments/race/{race_id}/events")
    assert sse_resp.status_code == 200
    frames = _parse_sse_stream(sse_resp.text)
    assert len(frames) >= 2
    assert frames[-1][1]["type"] == "race_summary"
    assert frames[-1][1]["fault_id"] == 11

    batch_resp = client.post(
        "/api/experiments/race/batch",
        json={"fault_id": 11, "budget": 120, "n_seeds": 4, "seed_start": 3000},
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["n_seeds"] == 4
    assert len(batch["results"]) == 4

    cov_resp = client.get("/api/experiments/coverage")
    assert cov_resp.status_code == 200
    cov = cov_resp.json()
    assert set(cov["methods"].keys()) == {"random", "ours"}
    assert cov["methods"]["ours"]["false_activation_checks"] < 0.35
    assert cov["methods"]["random"]["false_activation_checks"] > 0.40


def test_api_status_and_limitations_endpoints(client: TestClient) -> None:
    """Status and limitations endpoints return 200 from docs/STATUS.yaml and LIMITATIONS.md."""
    st = client.get("/api/status")
    assert st.status_code == 200
    st_data = st.json()
    assert st_data["source_file"] == "docs/STATUS.yaml"
    assert len(st_data["implemented"]) > 0
    assert len(st_data["planned"]) > 0

    lim = client.get("/api/limitations")
    assert lim.status_code == 200
    assert "text/html" in lim.headers["content-type"]
    assert "proof of safety" not in lim.text.lower()
    assert "http://" not in lim.text and "https://" not in lim.text
    assert "REQ-AEB-01" in lim.text


def test_api_and_evidence_truncate_300kb_diff_but_preserve_full_patch(tmp_path: Path) -> None:
    """Large diffs (>200 KB) set truncated=True in SSE DiffEvent while diff.patch keeps full content."""
    import shutil
    import subprocess

    repo_dir = tmp_path / "large_diff_repo"
    repo_dir.mkdir()
    shutil.copytree(REPO_ROOT / "config", repo_dir / "config")
    base_ctrl = subprocess.check_output(
        ["git", "show", "baseline:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    (repo_dir / "firmware" / "aeb").mkdir(parents=True)
    (repo_dir / "firmware" / "aeb" / "controller.py").write_text(base_ctrl, encoding="utf-8")
    (repo_dir / "firmware" / "hmi").mkdir(parents=True)
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text("MSG = 'ok'\n", encoding="utf-8")

    git_env = {
        "GIT_AUTHOR_NAME": "OTA-Gate Test",
        "GIT_AUTHOR_EMAIL": "otagate-test@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate Test",
        "GIT_COMMITTER_EMAIL": "otagate-test@example.invalid",
    }
    subprocess.check_call(["git", "init", "-b", "main"], cwd=str(repo_dir))
    subprocess.check_call(["git", "add", "config", "firmware"], cwd=str(repo_dir))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "baseline",
        ],
        cwd=str(repo_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.check_call(["git", "tag", "baseline"], cwd=str(repo_dir))

    subprocess.check_call(["git", "checkout", "-B", "release/r99-large-hmi"], cwd=str(repo_dir))
    large_payload = "\n".join(f'LINE_{i:05d} = "{"X" * 80}"' for i in range(3600)) + "\n"
    assert len(large_payload.encode("utf-8")) > 300 * 1024
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(large_payload, encoding="utf-8")
    subprocess.check_call(["git", "add", "firmware/hmi/strings.py"], cwd=str(repo_dir))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "chore(hmi): 300KB synthetic patch",
        ],
        cwd=str(repo_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=tmp_path / "evidence_big",
    )
    big_client = TestClient(create_app(repo_root=repo_dir, corpus_path=CORPUS_PATH, cfg=cfg))
    start = big_client.post(
        "/api/gate/runs",
        json={"base": "baseline", "head": "release/r99-large-hmi", "seed": 1},
    )
    assert start.status_code == 200, start.text
    run_id = start.json()["gate_run_id"]

    sse = big_client.get(f"/api/gate/runs/{run_id}/events")
    assert sse.status_code == 200
    frames = _parse_sse_stream(sse.text)
    diff_evt = next(payload for _, payload in frames if payload.get("type") == "diff")
    assert diff_evt["truncated"] is True
    assert len(diff_evt["patch"].encode("utf-8")) <= 200 * 1024

    dl = big_client.get(f"/api/evidence/{run_id}/download")
    assert dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
        full_patch = zf.read("diff.patch").decode("utf-8")
    assert len(full_patch.encode("utf-8")) > 300 * 1024
    assert "LINE_03599" in full_patch


def test_api_concurrent_gate_runs_finish_independently(client: TestClient) -> None:
    """Two concurrent gate runs on different refs complete cleanly with accurate verdicts."""
    import concurrent.futures

    def _run_one(head_ref: str) -> tuple[str, list[dict]]:
        resp = client.post(
            "/api/gate/runs?fresh=true",
            json={"base": "baseline", "head": head_ref, "seed": 1, "pace_ms": 0},
        )
        assert resp.status_code == 200, resp.text
        rid = resp.json()["gate_run_id"]
        sse_resp = client.get(f"/api/gate/runs/{rid}/events")
        assert sse_resp.status_code == 200
        return rid, [p for _, p in _parse_sse_stream(sse_resp.text)]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_go = pool.submit(_run_one, "release/r00-refactor")
        f_nogo = pool.submit(_run_one, "release/r11-lowgrip-trigger-floor")
        rid_go, evts_go = f_go.result(timeout=60)
        rid_nogo, evts_nogo = f_nogo.result(timeout=60)

    assert rid_go != rid_nogo
    assert evts_go[-1]["verdict"] == "GO" and evts_go[-1]["runs"] == 20
    assert evts_nogo[-1]["verdict"] == "NO-GO" and evts_nogo[-1]["first_failure_run"] == 39


def test_api_serves_bundled_web_dist_and_health_without_git_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When run outside a repository checkout, GET / and GET /api/health still succeed."""
    import otagate.service.api as api_mod

    bare_dir = tmp_path / "non_git_cwd"
    bare_dir.mkdir()
    pkg_sim = tmp_path / "fake_site_packages" / "otagate"
    (pkg_sim / "service").mkdir(parents=True)
    (pkg_sim / "web_dist" / "assets").mkdir(parents=True)
    (pkg_sim / "web_dist" / "index.html").write_text(
        "<!doctype html><title>OTA-Gate Bundled</title>", encoding="utf-8"
    )
    monkeypatch.setattr(api_mod, "__file__", str(pkg_sim / "service" / "api.py"))

    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=tmp_path / "ev_bare",
    )
    bare_client = TestClient(
        create_app(repo_root=bare_dir, corpus_path=bare_dir / "missing.npz", cfg=cfg)
    )
    health_resp = bare_client.get("/api/health")
    assert health_resp.status_code == 200
    h_json = health_resp.json()
    assert h_json["status"] == "ok"
    assert h_json["corpus_available"] is False
    assert h_json["baseline_sha"] is None

    root_resp = bare_client.get("/")
    assert root_resp.status_code == 200
    assert "OTA-Gate Bundled" in root_resp.text


def test_api_rejects_mismatched_corpus_baseline_and_missing_corpus(
    client: TestClient, tmp_path: Path
) -> None:
    """API enforces baseline-controller corpus hash parity (409) and clear missing-corpus error (503)."""
    mismatch_resp = client.post(
        "/api/gate/runs",
        json={
            "base": "release/r05-brake-demand-reduced",
            "head": "release/r11-lowgrip-trigger-floor",
            "seed": 1,
        },
    )
    assert mismatch_resp.status_code == 409
    assert "otagate corpus build" in mismatch_resp.json()["detail"]

    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=tmp_path / "ev_missing_corpus",
    )
    missing_client = TestClient(
        create_app(repo_root=REPO_ROOT, corpus_path=tmp_path / "missing.npz", cfg=cfg)
    )
    missing_resp = missing_client.post(
        "/api/gate/runs",
        json={"base": "baseline", "head": "release/r00-refactor", "seed": 1},
    )
    assert missing_resp.status_code == 503
    assert "otagate corpus build" in missing_resp.json()["detail"]
