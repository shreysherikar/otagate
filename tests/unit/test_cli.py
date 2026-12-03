"""Tests for the Typer CLI commands and documented exit codes."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from click import unstyle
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
    assert "proof of safety" not in res.output.lower()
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
    """Invalid refs/shallow clone exit 2; missing/mismatched corpus or invalid format exit 3."""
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
    assert missing_corpus.exit_code == 3
    assert "otagate corpus build" in missing_corpus.output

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

    # Default golden/corpus.npz against a modified --base controller also exits 3
    non_base_mismatch = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "release/r05-brake-demand-reduced",
            "--head",
            "release/r11-lowgrip-trigger-floor",
            "--evidence-dir",
            str(tmp_path / "ev_mismatch"),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert non_base_mismatch.exit_code == 3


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
        assert str(ev_dir) not in res.output, f"Local absolute path leaked in PR comment: {ev_dir}"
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


def _git_output(repo_root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.check_output(["git", *args], cwd=str(repo_root), env=env, text=True).strip()


def _resolve_target_base_sha(repo_root: Path) -> str:
    """Resolve the PR target-branch baseline SHA safely in both local and CI merge checkouts.

    In GitHub Actions pull_request workflows, HEAD is a synthetic merge commit
    (refs/pull/<n>/merge) whose tree already contains the PR changes. Prefer the
    explicit PR base commit over HEAD in that context.
    """
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path:
        try:
            payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        pr_base = (
            payload.get("pull_request", {}).get("base", {}).get("sha")
            if isinstance(payload, dict)
            else None
        )
        if isinstance(pr_base, str) and pr_base.strip():
            try:
                return _git_output(
                    repo_root, "rev-parse", "--verify", f"{pr_base.strip()}^{{commit}}"
                )
            except subprocess.CalledProcessError:
                pass

    base_ref = os.environ.get("GITHUB_BASE_REF", "").strip()
    if base_ref:
        for candidate in (f"origin/{base_ref}", base_ref):
            try:
                return _git_output(repo_root, "rev-parse", "--verify", f"{candidate}^{{commit}}")
            except subprocess.CalledProcessError:
                continue

    head_sha = _git_output(repo_root, "rev-parse", "HEAD")
    parents = _git_output(repo_root, "rev-list", "--parents", "-n", "1", "HEAD").split()
    if len(parents) == 3:
        parent1 = parents[1]
        try:
            baseline_ctrl = _git_output(
                repo_root, "rev-parse", "baseline:firmware/aeb/controller.py"
            )
            parent1_ctrl = _git_output(
                repo_root, "rev-parse", f"{parent1}:firmware/aeb/controller.py"
            )
            head_ctrl = _git_output(repo_root, "rev-parse", "HEAD:firmware/aeb/controller.py")
            if parent1_ctrl == baseline_ctrl and head_ctrl != baseline_ctrl:
                return parent1
        except subprocess.CalledProcessError:
            pass

    return head_sha


def test_cli_ci_provenance_and_replay_on_merge_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI provenance flags record PR SHAs and replay resolves absent merge SHAs via pr_head_sha."""
    from otagate.gate.replay import replay

    tmp_objects = tmp_path / "git_objects"
    tmp_objects.mkdir()
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(tmp_objects))
    monkeypatch.setenv("GIT_ALTERNATE_OBJECT_DIRECTORIES", str(REPO_ROOT / ".git" / "objects"))

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "OTA-Gate Test",
        "GIT_AUTHOR_EMAIL": "otagate-test@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate Test",
        "GIT_COMMITTER_EMAIL": "otagate-test@example.invalid",
    }

    target_base_sha = _resolve_target_base_sha(REPO_ROOT)
    pr_head_sha = _git_output(REPO_ROOT, "rev-parse", "release/r11-lowgrip-trigger-floor")
    assert target_base_sha != pr_head_sha

    tree_sha = _git_output(
        REPO_ROOT, "merge-tree", "--write-tree", target_base_sha, pr_head_sha
    ).splitlines()[0]
    merge_sha = _git_output(
        REPO_ROOT,
        "-c",
        "user.name=OTA-Gate Test",
        "-c",
        "user.email=otagate-test@example.invalid",
        "commit-tree",
        tree_sha,
        "-p",
        target_base_sha,
        "-p",
        pr_head_sha,
        "-m",
        "test-temp-merge",
        env=git_env,
    )

    changed_files = _git_output(
        REPO_ROOT, "diff", "--name-only", target_base_sha, merge_sha
    ).splitlines()
    assert "firmware/aeb/controller.py" in changed_files

    ev_dir = tmp_path / "evidence"
    events_path = tmp_path / "events.ndjson"
    res = runner.invoke(
        app,
        [
            "gate",
            "--base",
            target_base_sha,
            "--head",
            merge_sha,
            "--pr-base-sha",
            target_base_sha,
            "--pr-head-sha",
            pr_head_sha,
            "--evidence-dir",
            str(ev_dir),
            "--events",
            str(events_path),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res.exit_code == 1, res.output

    events = [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_type = {ev["type"]: ev for ev in events}
    assert by_type["impact"]["blocks"] == ["ttc_trigger"]
    assert by_type["risk"]["tier"] == 2
    assert by_type["risk"]["score"] == 9.0
    assert by_type["verdict"]["verdict"] == "NO-GO"

    ev_dirs = [p for p in ev_dir.iterdir() if p.is_dir()]
    assert len(ev_dirs) == 1
    pack_dir = ev_dirs[0]

    prov = json.loads((pack_dir / "provenance.json").read_text(encoding="utf-8"))
    assert prov["base_sha"] == target_base_sha
    assert prov["head_sha"] == merge_sha
    assert prov["pr_base_sha"] == target_base_sha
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


def test_resolve_target_base_sha_handles_local_and_pr_merge_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Base SHA resolution handles local heads and GitHub PR synthetic merge checkouts."""
    clone_dir = tmp_path / "pr_checkout"
    clone_dir.mkdir()
    shutil.copytree(REPO_ROOT / "config", clone_dir / "config")
    subprocess.check_call(["git", "init"], cwd=str(clone_dir))

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "OTA-Gate Test",
        "GIT_AUTHOR_EMAIL": "otagate-test@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate Test",
        "GIT_COMMITTER_EMAIL": "otagate-test@example.invalid",
    }

    base_ctrl = subprocess.check_output(
        ["git", "show", "baseline:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    r11_ctrl = subprocess.check_output(
        ["git", "show", "release/r11-lowgrip-trigger-floor:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    ctrl_file = clone_dir / "firmware" / "aeb" / "controller.py"
    ctrl_file.parent.mkdir(parents=True, exist_ok=True)

    ctrl_file.write_text(base_ctrl, encoding="utf-8")
    subprocess.check_call(
        ["git", "add", "config", "firmware/aeb/controller.py"], cwd=str(clone_dir)
    )
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "Target base commit",
        ],
        cwd=str(clone_dir),
        env=git_env,
    )
    base_sha = _git_output(clone_dir, "rev-parse", "HEAD")
    subprocess.check_call(["git", "tag", "baseline", base_sha], cwd=str(clone_dir))
    subprocess.check_call(["git", "update-ref", "refs/heads/main", base_sha], cwd=str(clone_dir))
    subprocess.check_call(
        ["git", "update-ref", "refs/remotes/origin/main", base_sha], cwd=str(clone_dir)
    )

    subprocess.check_call(["git", "checkout", "-B", "pr-r11", base_sha], cwd=str(clone_dir))
    ctrl_file.write_text(r11_ctrl, encoding="utf-8")
    subprocess.check_call(["git", "add", "firmware/aeb/controller.py"], cwd=str(clone_dir))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "PR r11 firmware change",
        ],
        cwd=str(clone_dir),
        env=git_env,
    )
    pr_head_sha = _git_output(clone_dir, "rev-parse", "HEAD")

    tree_sha = _git_output(
        clone_dir, "merge-tree", "--write-tree", base_sha, pr_head_sha
    ).splitlines()[0]
    pr_merge_sha = _git_output(
        clone_dir,
        "-c",
        "user.name=OTA-Gate Test",
        "-c",
        "user.email=otagate-test@example.invalid",
        "commit-tree",
        tree_sha,
        "-p",
        base_sha,
        "-p",
        pr_head_sha,
        "-m",
        "Simulated PR merge commit",
        env=git_env,
    )

    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)

    # 1. Ordinary local checkout on target base commit
    subprocess.check_call(["git", "checkout", "--detach", base_sha], cwd=str(clone_dir))
    assert _resolve_target_base_sha(clone_dir) == base_sha

    # 2. PR merge checkout (HEAD == merge(base, r11)) with GITHUB_EVENT_PATH
    subprocess.check_call(["git", "checkout", "--detach", pr_merge_sha], cwd=str(clone_dir))
    event_file = tmp_path / "pr_event.json"
    event_file.write_text(
        json.dumps({"pull_request": {"base": {"sha": base_sha}, "head": {"sha": pr_head_sha}}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    assert _resolve_target_base_sha(clone_dir) == base_sha

    # 3. PR merge checkout with GITHUB_BASE_REF (origin/<base_ref>)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    assert _resolve_target_base_sha(clone_dir) == base_sha

    # 4. PR merge checkout with neither GitHub env var set -> parent-1 baseline fallback
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)
    resolved_base = _resolve_target_base_sha(clone_dir)
    assert resolved_base == base_sha
    assert resolved_base != pr_merge_sha

    # 5. End-to-end gate check using the resolved base in the PR merge checkout
    events_path = tmp_path / "pr_events.ndjson"
    ev_dir = tmp_path / "pr_evidence"
    res = runner.invoke(
        app,
        [
            "gate",
            "--base",
            resolved_base,
            "--head",
            pr_merge_sha,
            "--pr-base-sha",
            resolved_base,
            "--pr-head-sha",
            pr_head_sha,
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--evidence-dir",
            str(ev_dir),
            "--events",
            str(events_path),
            "--repo",
            str(clone_dir),
        ],
    )
    assert res.exit_code == 1, res.output
    events = [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_type = {ev["type"]: ev for ev in events}
    assert by_type["impact"]["blocks"] == ["ttc_trigger"]
    assert by_type["risk"]["tier"] == 2
    assert by_type["risk"]["score"] == 9.0
    assert by_type["verdict"]["verdict"] == "NO-GO"


def test_limitations_and_status_match_repo_branches_and_constants() -> None:
    """LIMITATIONS.md and docs/STATUS.yaml match actual git release/* branches and sim constants."""
    import re

    import yaml

    raw_refs = _git_output(
        REPO_ROOT,
        "for-each-ref",
        "--format=%(refname:short)",
        "refs/heads/release",
        "refs/remotes/origin/release",
    ).splitlines()
    branches = sorted({ref.removeprefix("origin/").strip() for ref in raw_refs if ref.strip()})
    if not branches:
        pytest.skip("No release/* refs found in refs/heads/release or refs/remotes/origin/release.")

    r_nums = sorted(
        int(m.group(1)) for b in branches if (m := re.match(r"^release/r(\d+)-", b)) is not None
    )
    auto_nums = sorted(
        int(m.group(1)) for b in branches if (m := re.match(r"^release/auto-(\d+)$", b)) is not None
    )
    assert len(branches) == len(r_nums) + len(auto_nums)

    min_r_label = f"release/r{r_nums[0]:02d}"
    first_fault_r_label = f"release/r{r_nums[1]:02d}"
    max_r_label = f"release/r{r_nums[-1]:02d}"
    min_auto_label = f"release/auto-{auto_nums[0]}"
    max_auto_label = f"release/auto-{auto_nums[-1]}"
    fault_total = (len(r_nums) - 1) + len(auto_nums)

    limitations = (REPO_ROOT / "LIMITATIONS.md").read_text(encoding="utf-8")
    status_text = (REPO_ROOT / "docs" / "STATUS.yaml").read_text(encoding="utf-8")
    status_doc = yaml.safe_load(status_text)

    assert f"{len(branches)} simulated `release/*` branches" in limitations
    assert min_r_label in limitations
    assert first_fault_r_label in limitations
    assert max_r_label in limitations
    assert min_auto_label in limitations
    assert max_auto_label in limitations
    assert f"{fault_total} fault-injected releases" in limitations
    assert f"release/r{fault_total}" not in limitations

    assert "dt = 0.02 s" in limitations and "50 Hz" in limitations and "25 Hz" in limitations
    assert "DELAY_STEPS = 7" in limitations and "JERK = 40.0" in limitations
    assert "150`-run budget" in limitations
    assert "exits with code `3`" in limitations

    implemented_blob = "\n".join(status_doc["implemented"])
    assert (
        "dt = 0.02 s" in implemented_blob
        and "50 Hz" in implemented_blob
        and "25 Hz" in implemented_blob
    )
    assert f"{fault_total} fault releases" in implemented_blob
    assert "exits 3 on mismatch" in implemented_blob


def test_cold_clone_remote_tracking_release_refs_and_doctor_warns(tmp_path: Path) -> None:
    """Cold clone with only refs/remotes/origin/release/* works across CLI, API, gate, replay, and doctor."""
    from fastapi import HTTPException

    from otagate.gate.config import GateConfig
    from otagate.gate.replay import replay
    from otagate.git_refs import list_release_refs
    from otagate.service.api import RunManager, _validate_and_resolve_ref

    upstream = tmp_path / "upstream"
    upstream.mkdir()
    shutil.copytree(REPO_ROOT / "config", upstream / "config")
    subprocess.check_call(["git", "init", "-b", "main"], cwd=str(upstream))

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "OTA-Gate Test",
        "GIT_AUTHOR_EMAIL": "otagate-test@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate Test",
        "GIT_COMMITTER_EMAIL": "otagate-test@example.invalid",
    }

    base_ctrl = _git_output(REPO_ROOT, "show", "baseline:firmware/aeb/controller.py")
    r11_ctrl = _git_output(
        REPO_ROOT, "show", "release/r11-lowgrip-trigger-floor:firmware/aeb/controller.py"
    )
    ctrl_file = upstream / "firmware" / "aeb" / "controller.py"
    ctrl_file.parent.mkdir(parents=True, exist_ok=True)
    ctrl_file.write_text(base_ctrl, encoding="utf-8")
    subprocess.check_call(["git", "add", "."], cwd=str(upstream))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "Baseline firmware",
        ],
        cwd=str(upstream),
        env=git_env,
    )
    baseline_sha = _git_output(upstream, "rev-parse", "HEAD")
    subprocess.check_call(["git", "tag", "baseline", baseline_sha], cwd=str(upstream))

    subprocess.check_call(
        ["git", "checkout", "-B", "release/r11-lowgrip-trigger-floor", baseline_sha],
        cwd=str(upstream),
    )
    ctrl_file.write_text(r11_ctrl, encoding="utf-8")
    subprocess.check_call(["git", "add", "firmware/aeb/controller.py"], cwd=str(upstream))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate Test",
            "-c",
            "user.email=otagate-test@example.invalid",
            "commit",
            "-m",
            "Introduce r11 low-grip trigger floor",
        ],
        cwd=str(upstream),
        env=git_env,
    )
    r11_sha = _git_output(upstream, "rev-parse", "HEAD")
    subprocess.check_call(["git", "checkout", "main"], cwd=str(upstream))

    bundle_file = tmp_path / "fixture.bundle"
    subprocess.check_call(["git", "bundle", "create", str(bundle_file), "--all"], cwd=str(upstream))
    cold_clone = tmp_path / "cold_clone"
    subprocess.check_call(["git", "clone", str(bundle_file), str(cold_clone)])

    # Verify cold clone has zero local release/* branches and only origin/release/*
    assert _git_output(cold_clone, "branch", "--list", "release/*") == ""
    remote_releases = _git_output(
        cold_clone, "for-each-ref", "--format=%(refname)", "refs/remotes/origin/release"
    ).splitlines()
    assert remote_releases == ["refs/remotes/origin/release/r11-lowgrip-trigger-floor"]

    # 1. Deduplication prefers local ref when both local and origin exist
    subprocess.check_call(
        ["git", "update-ref", "refs/heads/release/r11-lowgrip-trigger-floor", baseline_sha],
        cwd=str(cold_clone),
    )
    deduped = list_release_refs(cold_clone)
    assert len(deduped) == 1 and deduped[0][1] == baseline_sha
    subprocess.check_call(
        ["git", "update-ref", "-d", "refs/heads/release/r11-lowgrip-trigger-floor"],
        cwd=str(cold_clone),
    )

    # 2. CLI releases list sees origin/release/*
    res_rel = runner.invoke(
        app, ["releases", "list", "--format", "json", "--repo", str(cold_clone)]
    )
    assert res_rel.exit_code == 0, res_rel.output
    rels = json.loads(res_rel.output)
    assert len(rels) == 1
    assert rels[0]["ref"] == "release/r11-lowgrip-trigger-floor"
    assert rels[0]["blocks"] == ["ttc_trigger"]

    # 3. API RunManager.list_releases and strict ref validator accept origin/release/* and reject traversal
    cfg = GateConfig.load_default(cold_clone)
    mgr = RunManager(
        repo_root=cold_clone,
        corpus_path=REPO_ROOT / "golden" / "corpus.npz",
        cfg=cfg,
    )
    api_rels = mgr.list_releases()
    assert len(api_rels) == 1
    assert api_rels[0].ref == "release/r11-lowgrip-trigger-floor"
    assert _validate_and_resolve_ref(cold_clone, "release/r11-lowgrip-trigger-floor") == r11_sha
    with pytest.raises(HTTPException) as bad_exc:
        _validate_and_resolve_ref(cold_clone, "../etc/passwd")
    assert bad_exc.value.status_code == 400
    with pytest.raises(HTTPException) as miss_exc:
        _validate_and_resolve_ref(cold_clone, "release/does-not-exist")
    assert miss_exc.value.status_code == 400

    # 4. Gate resolves head cleanly via origin fallback and writes resolved SHAs in evidence
    ev_dir = tmp_path / "cold_evidence"
    res_gate = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r11-lowgrip-trigger-floor",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--evidence-dir",
            str(ev_dir),
            "--repo",
            str(cold_clone),
        ],
    )
    assert res_gate.exit_code == 1, res_gate.output
    pack_dir = next(p for p in ev_dir.iterdir() if p.is_dir())
    prov = json.loads((pack_dir / "provenance.json").read_text(encoding="utf-8"))
    assert prov["base_sha"] == baseline_sha
    assert prov["head_sha"] == r11_sha

    # 5. Replay resolves both recorded SHAs and remote-tracking branch refs
    rep = replay(pack_dir, repo_root=cold_clone)
    assert rep.success is True and rep.status == "REPRODUCED"
    prov["head_sha"] = "release/r11-lowgrip-trigger-floor"
    (pack_dir / "provenance.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    rep_ref = replay(pack_dir, repo_root=cold_clone)
    assert rep_ref.success is True and rep_ref.status == "REPRODUCED"

    # 6. Doctor counts remote-tracking release refs cleanly
    doc_ok = runner.invoke(
        app,
        [
            "doctor",
            "--repo",
            str(cold_clone),
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
        ],
    )
    assert doc_ok.exit_code == 0, doc_ok.output
    assert "release branches=1" in doc_ok.output

    # 7. Doctor emits WARN when zero release refs exist and when baseline tag is missing
    subprocess.check_call(
        ["git", "update-ref", "-d", "refs/remotes/origin/release/r11-lowgrip-trigger-floor"],
        cwd=str(cold_clone),
    )
    subprocess.check_call(["git", "tag", "-d", "baseline"], cwd=str(cold_clone))
    doc_warn = runner.invoke(
        app,
        [
            "doctor",
            "--repo",
            str(cold_clone),
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
        ],
    )
    assert "WARN" in doc_warn.output
    assert (
        'git fetch origin "+refs/heads/release/*:refs/remotes/origin/release/*"' in doc_warn.output
    )
    assert "git fetch origin tag baseline" in doc_warn.output


def test_cli_github_go_comment_and_report_reproducible_in_ci_and_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GO PR comments and evidence reports use clone-valid refs in CI merge checkouts and locally."""
    # 1. Local mode preserves normal ref names cleanly
    ev_local = tmp_path / "ev_local"
    res_local = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--seed",
            "3",
            "--format",
            "github",
            "--evidence-dir",
            str(ev_local),
            "--repo",
            str(REPO_ROOT),
        ],
    )
    assert res_local.exit_code == 0, res_local.output
    assert "comparing `baseline`" in res_local.output
    assert "`release/r00-refactor`" in res_local.output
    expected_local_cmd = "otagate gate --base baseline --head release/r00-refactor --seed 3"
    assert expected_local_cmd in res_local.output
    pack_local = next(p for p in ev_local.iterdir() if p.is_dir())
    assert expected_local_cmd in (pack_local / "REPRODUCE.md").read_text(encoding="utf-8")
    assert expected_local_cmd in (pack_local / "report.html").read_text(encoding="utf-8")

    # 2. CI PR merge-commit mode (literal HEAD checked out at synthetic merge commit + PR head SHA)
    clone_dir = tmp_path / "ci_pr_clone"
    clone_dir.mkdir()
    shutil.copytree(REPO_ROOT / "config", clone_dir / "config")
    baseline_ctrl = _git_output(REPO_ROOT, "show", "baseline:firmware/aeb/controller.py")
    (clone_dir / "firmware" / "aeb").mkdir(parents=True)
    (clone_dir / "firmware" / "aeb" / "controller.py").write_text(baseline_ctrl, encoding="utf-8")
    (clone_dir / "firmware" / "hmi").mkdir(parents=True)
    (clone_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB active"\n', encoding="utf-8"
    )

    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "OTA-Gate CI",
        "GIT_AUTHOR_EMAIL": "otagate-ci@example.invalid",
        "GIT_COMMITTER_NAME": "OTA-Gate CI",
        "GIT_COMMITTER_EMAIL": "otagate-ci@example.invalid",
    }
    subprocess.check_call(["git", "init", "-b", "main"], cwd=str(clone_dir))
    subprocess.check_call(
        ["git", "add", "config", "firmware"],
        cwd=str(clone_dir),
    )
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate CI",
            "-c",
            "user.email=otagate-ci@example.invalid",
            "commit",
            "-m",
            "baseline main",
        ],
        cwd=str(clone_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_sha = _git_output(clone_dir, "rev-parse", "HEAD")

    subprocess.check_call(["git", "checkout", "-B", "release/r00-refactor"], cwd=str(clone_dir))
    (clone_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB ready"\n', encoding="utf-8"
    )
    subprocess.check_call(["git", "add", "firmware/hmi/strings.py"], cwd=str(clone_dir))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate CI",
            "-c",
            "user.email=otagate-ci@example.invalid",
            "commit",
            "-m",
            "chore(hmi): update strings",
        ],
        cwd=str(clone_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    r00_sha = _git_output(clone_dir, "rev-parse", "HEAD")

    subprocess.check_call(["git", "checkout", "main"], cwd=str(clone_dir))
    subprocess.check_call(
        [
            "git",
            "-c",
            "user.name=OTA-Gate CI",
            "-c",
            "user.email=otagate-ci@example.invalid",
            "merge",
            "--no-ff",
            "-m",
            "synthetic PR merge commit",
            r00_sha,
        ],
        cwd=str(clone_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    merge_sha = _git_output(clone_dir, "rev-parse", "HEAD")
    merge_base_sha = _git_output(clone_dir, "merge-base", base_sha, merge_sha)
    assert merge_sha != r00_sha

    ev_ci = tmp_path / "ev_ci"
    monkeypatch.setenv("OTAGATE_PR_BASE_SHA", base_sha)
    monkeypatch.setenv("OTAGATE_PR_HEAD_SHA", r00_sha)
    res_ci = runner.invoke(
        app,
        [
            "gate",
            "--base",
            merge_base_sha,
            "--head",
            "HEAD",
            "--format",
            "github",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--evidence-dir",
            str(ev_ci),
            "--repo",
            str(clone_dir),
        ],
    )
    assert res_ci.exit_code == 0, res_ci.output
    comparing_line = next(
        line for line in res_ci.output.splitlines() if line.startswith("No regression found")
    )
    repro_line = next(line for line in res_ci.output.splitlines() if "Reproduce:" in line)
    assert (
        f"comparing `{merge_base_sha}` (`{merge_base_sha[:8]}`) to `{r00_sha}` (`{r00_sha[:8]}`)"
        in comparing_line
    )
    expected_ci_cmd = f"otagate gate --base {merge_base_sha} --head {r00_sha} --seed 1"
    assert f"Reproduce: `{expected_ci_cmd}`" in repro_line
    assert "`HEAD`" not in res_ci.output
    assert "--head HEAD" not in res_ci.output
    assert merge_sha[:8] not in comparing_line
    assert merge_sha[:8] not in repro_line.split("Reproduce:", 1)[1]

    pack_ci = next(p for p in ev_ci.iterdir() if p.is_dir())
    repro_md_ci = (pack_ci / "REPRODUCE.md").read_text(encoding="utf-8")
    report_html_ci = (pack_ci / "report.html").read_text(encoding="utf-8")
    assert f"**Head Revision:** `{r00_sha}` (`{r00_sha[:8]}`)" in repro_md_ci
    assert expected_ci_cmd in repro_md_ci
    assert expected_ci_cmd in report_html_ci
    assert "--head HEAD" not in repro_md_ci
    assert "--head HEAD" not in report_html_ci
    assert f">{r00_sha} ({r00_sha[:8]})<" in report_html_ci


def test_cli_gate_refuses_dirty_working_tree_without_allow_dirty(tmp_path: Path) -> None:
    """otagate gate exits 2 on dirty working trees unless --allow-dirty is passed."""
    repo_dir = tmp_path / "dirty_repo"
    repo_dir.mkdir()
    shutil.copytree(REPO_ROOT / "config", repo_dir / "config")
    baseline_ctrl = _git_output(REPO_ROOT, "show", "baseline:firmware/aeb/controller.py")
    (repo_dir / "firmware" / "aeb").mkdir(parents=True)
    (repo_dir / "firmware" / "aeb" / "controller.py").write_text(baseline_ctrl, encoding="utf-8")
    (repo_dir / "firmware" / "hmi").mkdir(parents=True)
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB active"\n', encoding="utf-8"
    )

    git_env = {
        **os.environ,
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
    subprocess.check_call(["git", "checkout", "-B", "release/r00-refactor"], cwd=str(repo_dir))
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB ready"\n', encoding="utf-8"
    )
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
            "chore(hmi): refactor",
        ],
        cwd=str(repo_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Modify tracked file -> dirty tree blocked with exit 2
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "dirty edit"\n', encoding="utf-8"
    )
    corpus_path = REPO_ROOT / "golden" / "corpus.npz"
    res_blocked = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--corpus",
            str(corpus_path),
            "--evidence-dir",
            str(tmp_path / "ev1"),
            "--repo",
            str(repo_dir),
        ],
    )
    assert res_blocked.exit_code == 2
    assert "uncommitted changes" in res_blocked.output
    assert "--allow-dirty" in res_blocked.output

    # Passing --allow-dirty allows the gate to evaluate committed refs cleanly
    res_allowed = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--allow-dirty",
            "--corpus",
            str(corpus_path),
            "--evidence-dir",
            str(tmp_path / "ev2"),
            "--repo",
            str(repo_dir),
        ],
    )
    assert res_allowed.exit_code == 0, res_allowed.output

    # Help text for gate and serve documents --allow-dirty and committed-ref-only API
    gate_help = runner.invoke(app, ["gate", "--help"])
    serve_help = runner.invoke(app, ["serve", "--help"])
    gate_help_text = unstyle(gate_help.output)
    serve_help_text = unstyle(serve_help.output)
    assert gate_help.exit_code == 0
    assert "--allow-dirty" in gate_help_text
    assert "committed local refs only" in gate_help_text.lower()
    assert serve_help.exit_code == 0
    assert "committed local refs only" in serve_help_text.lower()
    assert "--open" in serve_help_text


def _init_minimal_repo(repo_dir: Path) -> tuple[str, str]:
    """Create a minimal committed repository with baseline and release/r00-refactor refs."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "config", repo_dir / "config")
    baseline_ctrl = _git_output(REPO_ROOT, "show", "baseline:firmware/aeb/controller.py")
    (repo_dir / "firmware" / "aeb").mkdir(parents=True)
    (repo_dir / "firmware" / "aeb" / "controller.py").write_text(baseline_ctrl, encoding="utf-8")
    (repo_dir / "firmware" / "hmi").mkdir(parents=True)
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB active"\n', encoding="utf-8"
    )
    git_env = {
        **os.environ,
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
    base_sha = _git_output(repo_dir, "rev-parse", "HEAD")
    subprocess.check_call(["git", "tag", "baseline", base_sha], cwd=str(repo_dir))
    subprocess.check_call(["git", "checkout", "-B", "release/r00-refactor"], cwd=str(repo_dir))
    (repo_dir / "firmware" / "hmi" / "strings.py").write_text(
        'STATUS_TEXT = "AEB ready"\n', encoding="utf-8"
    )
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
            "chore(hmi): update strings",
        ],
        cwd=str(repo_dir),
        env=git_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    r00_sha = _git_output(repo_dir, "rev-parse", "HEAD")
    return base_sha, r00_sha


def test_cli_shallow_clone_rejected_by_gate_and_doctor(tmp_path: Path) -> None:
    """Shallow clones are rejected by gate (exit 2) and flagged FAIL by doctor."""
    shallow = tmp_path / "shallow"
    base_sha, _ = _init_minimal_repo(shallow)
    (shallow / ".git" / "shallow").write_text(f"{base_sha}\n", encoding="utf-8")
    assert _git_output(shallow, "rev-parse", "--is-shallow-repository") == "true"

    res_gate = runner.invoke(
        app,
        [
            "gate",
            "--base",
            "baseline",
            "--head",
            "release/r00-refactor",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--repo",
            str(shallow),
        ],
    )
    assert res_gate.exit_code == 2
    assert "git fetch --unshallow" in res_gate.output

    res_doc = runner.invoke(
        app,
        [
            "doctor",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--repo",
            str(shallow),
        ],
    )
    assert res_doc.exit_code == 2
    assert "[FAIL]" in res_doc.output
    assert "git fetch --unshallow" in res_doc.output


def test_cli_doctor_fix_clears_only_engine_cache_and_prints_path(tmp_path: Path) -> None:
    """doctor --fix deletes only .otagate_cache/engines, prints the path, and leaves siblings untouched."""
    repo_dir = tmp_path / "fix_repo"
    _init_minimal_repo(repo_dir)
    engines_dir = repo_dir / ".otagate_cache" / "engines"
    engines_dir.mkdir(parents=True)
    stale_entry = engines_dir / "corrupted.nbc"
    stale_entry.write_text("bad-cache-bytes", encoding="utf-8")

    sibling_keep = repo_dir / ".otagate_cache" / "sibling_keep.txt"
    sibling_keep.write_text("do-not-delete", encoding="utf-8")
    ev_keep = repo_dir / "evidence" / "keep.txt"
    ev_keep.parent.mkdir(parents=True)
    ev_keep.write_text("keep-evidence", encoding="utf-8")

    res_fix = runner.invoke(
        app,
        [
            "doctor",
            "--fix",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--repo",
            str(repo_dir),
        ],
    )
    assert res_fix.exit_code == 0, res_fix.output
    assert str(engines_dir) in res_fix.output
    assert not stale_entry.exists()
    assert sibling_keep.read_text(encoding="utf-8") == "do-not-delete"
    assert ev_keep.read_text(encoding="utf-8") == "keep-evidence"


def test_cli_doctor_warns_on_stale_release_refs(tmp_path: Path) -> None:
    """doctor emits WARN listing exact release/* names when local and origin diverge."""
    repo_dir = tmp_path / "stale_repo"
    base_sha, r00_sha = _init_minimal_repo(repo_dir)
    subprocess.check_call(
        ["git", "update-ref", "refs/remotes/origin/release/r00-refactor", r00_sha],
        cwd=str(repo_dir),
    )
    subprocess.check_call(
        ["git", "update-ref", "refs/heads/release/r00-refactor", base_sha],
        cwd=str(repo_dir),
    )
    res_doc = runner.invoke(
        app,
        [
            "doctor",
            "--corpus",
            str(REPO_ROOT / "golden" / "corpus.npz"),
            "--repo",
            str(repo_dir),
        ],
    )
    assert res_doc.exit_code == 0, res_doc.output
    assert "[WARN]" in res_doc.output
    assert "release/r00-refactor" in res_doc.output


def test_cli_rejects_dangerous_git_refs_exit_2() -> None:
    """CLI gate and diff reject leading '-', '..', and control chars with exit code 2."""
    dangerous = ["-h", "--upload-pack=evil", "baseline..HEAD", "baseline\n", "bad\x00ref", "a\x7fb"]
    for bad in dangerous:
        res_gate = runner.invoke(
            app,
            ["gate", "--base", "baseline", "--head", bad, "--repo", str(REPO_ROOT)],
        )
        assert res_gate.exit_code == 2, f"gate accepted dangerous ref {bad!r}: {res_gate.output}"

        res_diff = runner.invoke(
            app,
            ["diff", "--base", "baseline", "--head", bad, "--repo", str(REPO_ROOT)],
        )
        assert res_diff.exit_code == 2, f"diff accepted dangerous ref {bad!r}: {res_diff.output}"
