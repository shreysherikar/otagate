"""Tests for the Typer CLI commands and documented exit codes."""

import json
from pathlib import Path

from typer.testing import CliRunner

from otagate.cli import app
from otagate.corpus.corpus import Corpus

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
runner = CliRunner()


def test_cli_gate_r11_nogo_and_replay(tmp_path: Path) -> None:
    """Release r11 returns NO-GO with exit code 1, writes evidence, and replays cleanly."""
    ev_base = tmp_path / "evidence"
    res = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r11-*",
            "--seed",
            "1",
            "--format",
            "text",
            "--evidence-dir",
            str(ev_base),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res.exit_code == 1, res.output
    assert "NO-GO" in res.output
    assert "Simulated: kinematic AEB model (not CARLA)" in res.output
    assert "run #39" in res.output
    assert "mc_dc=not measured" in res.output

    ev_dirs = list(ev_base.iterdir())
    assert len(ev_dirs) == 1
    rep = runner.invoke(
        app,
        ["replay", str(ev_dirs[0]), "--repo", str(REPO_ROOT)],
    )
    assert rep.exit_code == 0, rep.output
    assert "REPRODUCED" in rep.output


def test_cli_gate_r00_go_exit_0(tmp_path: Path) -> None:
    """Release r00 returns GO with exit code 0 after 20 runs."""
    ev_base = tmp_path / "evidence"
    res = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--seed",
            "1",
            "--format",
            "text",
            "--evidence-dir",
            str(ev_base),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Runs executed   : 20" in res.output
    assert "Verdict         : GO" in res.output
    assert "No regression found within this budget" in res.output
    assert "otagate replay" not in res.output
    assert "otagate gate --base baseline --head release/r00-refactor --seed 1" in res.output

    res_gh = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--seed",
            "1",
            "--format",
            "github",
            "--evidence-dir",
            str(ev_base),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res_gh.exit_code == 0, res_gh.output
    assert "otagate replay" not in res_gh.output
    assert "otagate gate --base baseline --head release/r00-refactor --seed 1" in res_gh.output


def test_cli_gate_error_exit_codes(tmp_path: Path) -> None:
    """Invalid refs/missing corpus exit 2; invalid format/mismatched corpus exit 3."""
    bad_ref = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "nonexistent-branch-xyz",
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert bad_ref.exit_code == 2

    bad_fmt = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--format",
            "xml",
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert bad_fmt.exit_code == 3

    missing_corpus = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--corpus",
            str(tmp_path / "does_not_exist.npz"),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert missing_corpus.exit_code == 2

    # Mismatched baseline hash in corpus metadata exits 3
    corpus = Corpus.load(REPO_ROOT / "golden" / "corpus.npz")
    corpus.baseline_hash = "0" * 64
    bad_corpus_path = tmp_path / "bad_corpus.npz"
    corpus.save(bad_corpus_path)
    mismatch = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--corpus",
            str(bad_corpus_path),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert mismatch.exit_code == 3


def test_cli_gate_github_json_and_events(tmp_path: Path) -> None:
    """Gate supports --format github, --format json, and --events JSONL output."""
    events_file = tmp_path / "events.jsonl"
    ev_base = tmp_path / "evidence"
    res_gh = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r11-lowgrip-trigger-floor",
            "--format",
            "github",
            "--events",
            str(events_file),
            "--evidence-dir",
            str(ev_base),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res_gh.exit_code == 1
    assert "### OTA-Gate: NO-GO" in res_gh.output
    assert "| Requirement | Criticality | Distance | Via Block | Contribution |" in res_gh.output
    assert "otagate replay" in res_gh.output
    assert "Simulated: kinematic AEB model (not CARLA)" in res_gh.output

    lines = events_file.read_text(encoding="utf-8").strip().splitlines()
    parsed = [json.loads(line) for line in lines]
    assert parsed[0]["type"] == "gate_started"
    assert parsed[-1]["type"] == "verdict"
    assert parsed[-1]["verdict"] == "NO-GO"

    res_json = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--format",
            "json",
            "--evidence-dir",
            str(ev_base),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res_json.exit_code == 0
    payload = json.loads(res_json.output)
    assert payload["verdict"] == "GO"
    assert payload["runs"] == 20


def test_cli_diff_and_releases_list() -> None:
    """diff and releases list report changed blocks and risk score accurately."""
    res_diff = runner.invoke(
        app,
        [
            "diff",
            "--base",
            "baseline",
            "--head",
            "release/r11-lowgrip-trigger-floor",
            "--format",
            "json",
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res_diff.exit_code == 0
    diff_data = json.loads(res_diff.output)
    assert diff_data["blocks"] == ["ttc_trigger"]
    assert diff_data["score"] == 9.0
    assert diff_data["tier"] == 2

    res_rel = runner.invoke(
        app,
        ["releases", "list", "--format", "json", "--repo", str(REPO_ROOT)],
    )
    assert res_rel.exit_code == 0
    releases = json.loads(res_rel.output)
    refs = {r["ref"]: r for r in releases}
    assert "release/r11-lowgrip-trigger-floor" in refs
    assert refs["release/r11-lowgrip-trigger-floor"]["score"] == 9.0
    assert "release/r00-refactor" in refs
    assert refs["release/r00-refactor"]["tier"] == 0


def test_cli_doctor_and_corpus_verify() -> None:
    """otagate doctor and corpus verify succeed against golden baseline."""
    doc = runner.invoke(app, ["doctor", "--repo", str(REPO_ROOT)])
    assert doc.exit_code == 0, doc.output
    assert "All diagnostics passed." in doc.output

    ver = runner.invoke(app, ["corpus", "verify", "--repo", str(REPO_ROOT)])
    assert ver.exit_code == 0, ver.output
    assert "Corpus verified:" in ver.output


def test_cli_gate_github_markdown_never_claims_safe_and_handles_go_nogo(tmp_path: Path) -> None:
    """GitHub PR comments never contain 'safe' and follow GO/NO-GO reproduction rules."""
    for head_ref, expected_exit in [
        ("release/r00-refactor", 0),
        ("release/r11-lowgrip-trigger-floor", 1),
        ("release/r05-brake-demand-reduced", 1),
    ]:
        ev_dir = tmp_path / head_ref.replace("/", "_")
        res = runner.invoke(
            app,
            [
                "gate",
                "--base",
                "baseline",
                "--head",
                head_ref,
                "--format",
                "github",
                "--evidence-dir",
                str(ev_dir),
                "--repo",
                str(REPO_ROOT),
            ],
        )
        assert res.exit_code == expected_exit, res.output
        assert "safe" not in res.output.lower(), f"Forbidden word 'safe' in output for {head_ref}"
        assert "Simulated: kinematic AEB model (not CARLA)" in res.output
        assert "**Tier " in res.output

        if expected_exit == 0:
            assert "### OTA-Gate: GO" in res.output
            assert "No regression found within" in res.output
            assert "no regression found within this budget" in res.output
            assert f"otagate gate --base baseline --head {head_ref} --seed" in res.output
            assert "otagate replay" not in res.output
        else:
            assert "### OTA-Gate: NO-GO" in res.output
            assert (
                "| Requirement | Criticality | Distance | Via Block | Contribution |" in res.output
            )
            assert "otagate replay" in res.output


def test_cli_ci_provenance_and_replay_on_merge_commit(tmp_path: Path) -> None:
    """CI provenance flags record PR SHAs and replay resolves absent merge SHAs via pr_head_sha."""
    import os
    import subprocess

    from otagate.gate.replay import replay

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "OTA-Gate Test",
        "GIT_AUTHOR_EMAIL": "otagate-test@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate Test",
        "GIT_COMMITTER_EMAIL": "otagate-test@example.invalid",
    }

    dev_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), text=True
    ).strip()
    pr_head_sha = subprocess.check_output(
        ["git", "rev-parse", "release/r11-lowgrip-trigger-floor"], cwd=str(REPO_ROOT), text=True
    ).strip()
    tree_sha = (
        subprocess.check_output(
            ["git", "merge-tree", "--write-tree", dev_sha, pr_head_sha],
            cwd=str(REPO_ROOT),
            text=True,
        )
        .strip()
        .splitlines()[0]
    )
    merge_sha = subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit-tree",
            tree_sha,
            "-p",
            dev_sha,
            "-p",
            pr_head_sha,
            "-m",
            "test-temp-merge",
        ],
        cwd=str(REPO_ROOT),
        env=git_env,
        text=True,
    ).strip()

    ev_dir = tmp_path / "evidence"
    res = runner.invoke(
        app,
        [
            "gate",
            "--base",
            dev_sha,
            "--head",
            merge_sha,
            "--pr-base-sha",
            dev_sha,
            "--pr-head-sha",
            pr_head_sha,
            "--evidence-dir",
            str(ev_dir),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res.exit_code == 1, res.output

    ev_dirs = [p for p in ev_dir.iterdir() if p.is_dir()]
    assert len(ev_dirs) == 1
    pack_dir = ev_dirs[0]

    prov = json.loads((pack_dir / "provenance.json").read_text(encoding="utf-8"))
    assert prov["base_sha"] == dev_sha
    assert prov["head_sha"] == merge_sha
    assert prov["pr_base_sha"] == dev_sha
    assert prov["pr_head_sha"] == pr_head_sha

    # 1. Direct replay against merge commit SHA succeeds
    rep_direct = replay(pack_dir, repo_root=REPO_ROOT)
    assert rep_direct.success is True
    assert rep_direct.status == "REPRODUCED"

    # 2. Simulate absent temporary GitHub merge SHA -> replay falls back via pr_head_sha + merge-tree
    prov["head_sha"] = "0" * 40
    (pack_dir / "provenance.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    rep_fallback = replay(pack_dir, repo_root=REPO_ROOT)
    assert rep_fallback.success is True
    assert rep_fallback.status == "REPRODUCED"
