"""Offline local runner and YAML validator for the GitHub Actions CI workflows.

Validates `.github/workflows/ota-gate.yml` and `.github/workflows/tests.yml`
without requiring GitHub, simulates PR merge-base resolution and mergeability
against the three demo release branches, runs `otagate doctor`, `otagate corpus
verify`, and `otagate gate --format github`, and verifies GO/NO-GO/error exit
codes and PR comment invariants.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"


@dataclass(frozen=True)
class _GateCase:
    head: str
    expected_exit: int
    must_contain: list[str] = field(default_factory=list)
    must_not_contain: list[str] = field(default_factory=list)


def _resolve_executable(name: str) -> str:
    """Resolve an executable inside the active Python environment first."""
    venv_dir = Path(sys.executable).parent
    for candidate_name in (f"{name}.exe", name):
        candidate = venv_dir / candidate_name
        if candidate.is_file():
            return str(candidate)
    resolved = shutil.which(name)
    if resolved:
        return resolved
    raise FileNotFoundError(f"Executable not found on PATH or venv: {name}")


def _run(
    cmd: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Execute a command and return its completed process."""
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=check,
    )


def _normalize_yaml_keys(raw: Any) -> Any:
    """Convert YAML 1.1 boolean keys (e.g., `on:` parsed as True) to strings."""
    if isinstance(raw, dict):
        return {("on" if k is True else str(k)): _normalize_yaml_keys(v) for k, v in raw.items()}
    if isinstance(raw, list):
        return [_normalize_yaml_keys(item) for item in raw]
    return raw


def validate_workflows() -> None:
    """Validate workflow YAML files via actionlint (if installed) and schema checks."""
    actionlint = shutil.which("actionlint")
    if actionlint:
        proc = _run([actionlint], check=False)
        if proc.returncode != 0:
            raise AssertionError(f"actionlint failed:\n{proc.stdout}\n{proc.stderr}")
        print("[ok] actionlint passed on .github/workflows/")
    else:
        print("[info] actionlint not installed; running PyYAML structural schema validation")

    ota_gate_path = WORKFLOWS_DIR / "ota-gate.yml"
    tests_path = WORKFLOWS_DIR / "tests.yml"
    for wf_path in (ota_gate_path, tests_path):
        if not wf_path.is_file():
            raise FileNotFoundError(f"Missing workflow file: {wf_path}")

    ota_raw = ota_gate_path.read_text(encoding="utf-8")
    tests_raw = tests_path.read_text(encoding="utf-8")
    ota_doc = _normalize_yaml_keys(yaml.safe_load(ota_raw))
    tests_doc = _normalize_yaml_keys(yaml.safe_load(tests_raw))

    if not isinstance(ota_doc, dict) or not isinstance(tests_doc, dict):
        raise TypeError("Workflow files must parse as YAML mappings")

    for wf_label, wf_raw in (("ota-gate.yml", ota_raw), ("tests.yml", tests_raw)):
        for line in wf_raw.splitlines():
            if "git fetch" in line and ("--depth=0" in line or "--depth 0" in line):
                raise AssertionError(
                    f"{wf_label} contains invalid git fetch depth 0: {line.strip()}"
                )
            if "git fetch" in line and "|| true" in line:
                raise AssertionError(
                    f"{wf_label} masks git fetch errors with '|| true': {line.strip()}"
                )

    # Validate ota-gate.yml schema and key requirements
    if ota_doc.get("name") != "ota-gate":
        raise AssertionError(f"Unexpected ota-gate workflow name: {ota_doc.get('name')!r}")
    on_block = ota_doc.get("on", {})
    if "pull_request" not in on_block or "workflow_dispatch" not in on_block:
        raise AssertionError("ota-gate.yml must trigger on pull_request and workflow_dispatch")
    if "pull_request_target" in on_block:
        raise AssertionError("ota-gate.yml must use pull_request, never pull_request_target")

    perms = ota_doc.get("permissions", {})
    if perms.get("contents") != "read" or perms.get("pull-requests") != "write":
        raise AssertionError(f"Unexpected permissions in ota-gate.yml: {perms!r}")

    gate_job = ota_doc.get("jobs", {}).get("ota-gate")
    if not isinstance(gate_job, dict) or not gate_job.get("steps"):
        raise AssertionError("ota-gate.yml must define jobs.ota-gate with non-empty entries")

    for required_fragment in (
        "fetch-depth: 0",
        "'+refs/heads/release/*:refs/heads/release/*'",
        "refs/tags/baseline:refs/tags/baseline",
        "-c constraints.txt",
        "runner.os",
        "cache_meta.outputs.py",
        "cache_meta.outputs.numba",
        "hashFiles('src/**', 'firmware/**')",
        "OTAGATE_PR_BASE_SHA",
        "OTAGATE_PR_HEAD_SHA",
        "otagate doctor",
        "otagate corpus verify",
        "--format github",
        "<!-- otagate-pr-comment -->",
        "GITHUB_STEP_SUMMARY",
        "actions/upload-artifact@v4",
        "actions/github-script@v7",
        "git merge-base",
    ):
        if required_fragment not in ota_raw:
            raise AssertionError(f"ota-gate.yml missing required entry: {required_fragment!r}")

    # Validate tests.yml schema and key requirements
    tests_on = tests_doc.get("on", {})
    if "push" not in tests_on or "pull_request" not in tests_on:
        raise AssertionError("tests.yml must trigger on push and pull_request")

    tests_jobs = tests_doc.get("jobs", {})
    for job_name in ("lint-and-tests", "experiment-repro", "web-and-e2e"):
        job_cfg = tests_jobs.get(job_name)
        if not isinstance(job_cfg, dict) or not job_cfg.get("steps"):
            raise AssertionError(f"tests.yml missing job or commands: {job_name}")

    if not (REPO_ROOT / "constraints.txt").is_file():
        raise FileNotFoundError("Missing constraints.txt")

    repro_strategy = tests_jobs["experiment-repro"].get("strategy", {})
    if repro_strategy.get("fail-fast") is not False or repro_strategy.get("matrix", {}).get(
        "python-version"
    ) != ["3.14", "3.12"]:
        raise AssertionError(f"tests.yml experiment-repro matrix mismatch: {repro_strategy!r}")

    for required_fragment in (
        "'+refs/heads/release/*:refs/heads/release/*'",
        "refs/tags/baseline:refs/tags/baseline",
        "-c constraints.txt",
        "ruff check",
        "ruff format --check",
        "mypy src tests scripts",
        "pytest -q tests/integration/test_experiment_repro.py",
        "npm run build",
        "npm run test:e2e",
    ):
        if required_fragment not in tests_raw:
            raise AssertionError(f"tests.yml missing required entry: {required_fragment!r}")

    print("[ok] Both workflow YAML files passed PyYAML structural & schema validation")


def create_temp_merge_commits(otagate_branches: list[str]) -> dict[str, tuple[str, str, str]]:
    """Create dangling merge commits of HEAD + each release branch (no branches created).

    Returns mapping ``branch -> (head_sha, branch_sha, merge_commit_sha)``.
    """
    dev_sha = _run(["git", "rev-parse", "HEAD"]).stdout.strip()
    merges: dict[str, tuple[str, str, str]] = {}
    for branch in otagate_branches:
        pr_head_sha = _run(["git", "rev-parse", branch]).stdout.strip()
        mb = _run(["git", "merge-base", "HEAD", branch])
        merge_base_sha = mb.stdout.strip()
        mt = _run(["git", "merge-tree", "--write-tree", "HEAD", branch], check=False)
        if mt.returncode != 0:
            raise AssertionError(
                f"Simulated PR merge conflict for {branch} into HEAD:\n{mt.stdout}\n{mt.stderr}"
            )
        tree_sha = mt.stdout.strip().splitlines()[0]
        git_env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "OTA-Gate CI Runner",
            "GIT_AUTHOR_EMAIL": "otagate-ci@example.invalid",
            "GIT_COMMITTER_NAME": "OTA-Gate CI Runner",
            "GIT_COMMITTER_EMAIL": "otagate-ci@example.invalid",
        }
        mc_proc = _run(
            [
                "git",
                "-c",
                "user.name=OTA-Gate CI Runner",
                "-c",
                "user.email=otagate-ci@example.invalid",
                "commit-tree",
                tree_sha,
                "-p",
                dev_sha,
                "-p",
                pr_head_sha,
                "-m",
                f"ci-sim: merge {branch} into HEAD",
            ],
            env=git_env,
        )
        merge_commit_sha = mc_proc.stdout.strip()
        merges[branch] = (dev_sha, pr_head_sha, merge_commit_sha)
        print(
            f"[ok] {branch}: merge-base={merge_base_sha[:7]}, "
            f"tree={tree_sha[:7]}, temp_merge={merge_commit_sha[:7]}"
        )
    return merges


def _build_pr_comment_body(pr_comment_md: str, stderr_log: str, exit_code: int) -> str:
    """Mirror the comment body construction from .github/workflows/ota-gate.yml."""
    parts = ["<!-- otagate-pr-comment -->"]
    if pr_comment_md.strip():
        parts.append(pr_comment_md.strip())
    else:
        parts.extend(
            [
                f"### OTA-Gate: Tool or Configuration Error (exit {exit_code})",
                "",
                "```text",
                stderr_log.strip(),
                "```",
            ]
        )
    parts.extend(
        [
            "",
            "[Evidence pack & workflow logs](https://github.com/example/otagate/actions/runs/local)",
        ]
    )
    return "\n".join(parts)


def _extract_gate_summary(events_path: Path) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Read verdict, risk/impact summary, and evidence pack dir from events.jsonl."""
    impact: dict[str, Any] = {}
    risk_evt: dict[str, Any] = {}
    verdict_evt: dict[str, Any] = {}
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        evt = json.loads(line)
        etype = evt.get("type")
        if etype == "impact":
            impact = evt
        elif etype == "risk":
            risk_evt = evt
        elif etype == "verdict":
            verdict_evt = evt
    return impact, risk_evt, str(verdict_evt.get("evidence_dir", ""))


def run_workflow_jobs(merges: dict[str, tuple[str, str, str]]) -> None:
    """Execute the ota-gate workflow commands locally against direct and merge commits."""
    otagate_bin = _resolve_executable("otagate")

    doc_proc = _run([otagate_bin, "doctor"])
    print("[ok] otagate doctor passed")
    if doc_proc.stdout.strip():
        for line in doc_proc.stdout.strip().splitlines()[:4]:
            print(f"     {line}")

    _run([otagate_bin, "corpus", "verify"])
    print("[ok] otagate corpus verify passed")

    scenarios = [
        _GateCase(
            head="release/r00-refactor",
            expected_exit=0,
            must_contain=[
                "GO",
                "no regression found within this budget",
                "No regression found within",
                "otagate gate --base",
            ],
            must_not_contain=["otagate replay"],
        ),
        _GateCase(
            head="release/r11-lowgrip-trigger-floor",
            expected_exit=1,
            must_contain=["NO-GO", "otagate replay", "ttc_trigger", "39"],
        ),
        _GateCase(
            head="release/r05-brake-demand-reduced",
            expected_exit=1,
            must_contain=["NO-GO", "otagate replay", "brake_actuation"],
        ),
        _GateCase(
            head="nonexistent-ref-check",
            expected_exit=2,
            must_contain=["Tool or Configuration Error (exit 2)"],
        ),
    ]

    with tempfile.TemporaryDirectory(prefix="otagate-local-ci-") as tmp_str:
        tmp_dir = Path(tmp_str)
        for case in scenarios:
            if case.head in merges:
                dev_sha, pr_head_sha, merge_commit_sha = merges[case.head]
                targets = [
                    ("direct", "baseline", case.head, []),
                    (
                        "merge",
                        dev_sha,
                        merge_commit_sha,
                        ["--pr-base-sha", dev_sha, "--pr-head-sha", pr_head_sha],
                    ),
                ]
            else:
                targets = [("error", "baseline", case.head, [])]

            direct_summary: tuple[list[str], float, int] | None = None
            for mode, base_ref, head_ref, extra_flags in targets:
                ev_dir = tmp_dir / f"{case.head.replace('/', '_')}_{mode}"
                ev_dir.mkdir(parents=True, exist_ok=True)
                events_path = ev_dir / "events.jsonl"

                proc = _run(
                    [
                        otagate_bin,
                        "gate",
                        "--base",
                        base_ref,
                        "--head",
                        head_ref,
                        "--format",
                        "github",
                        "--evidence-dir",
                        str(ev_dir),
                        "--events",
                        str(events_path),
                        *extra_flags,
                    ],
                    check=False,
                )
                if proc.returncode != case.expected_exit:
                    raise AssertionError(
                        f"gate ({mode}) {case.head} returned exit {proc.returncode}, "
                        f"expected {case.expected_exit}.\n"
                        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
                    )

                comment_body = _build_pr_comment_body(proc.stdout, proc.stderr, proc.returncode)
                if "safe" in comment_body.lower():
                    raise AssertionError(
                        f"Forbidden word 'safe' appeared in PR comment for {case.head} ({mode})"
                    )

                for fragment in case.must_contain:
                    if fragment not in comment_body:
                        raise AssertionError(
                            f"Missing {fragment!r} in PR comment for {case.head} ({mode}):\n"
                            f"{comment_body}"
                        )
                for forbidden in case.must_not_contain:
                    if forbidden in comment_body:
                        raise AssertionError(
                            f"Unexpected {forbidden!r} in PR comment for {case.head} ({mode}):\n"
                            f"{comment_body}"
                        )

                if mode != "error" and events_path.is_file():
                    impact, risk_evt, pack_dir = _extract_gate_summary(events_path)
                    blocks = list(impact.get("blocks", []))
                    score = float(risk_evt.get("score", 0.0))
                    verdict_path = Path(pack_dir) / "verdict.json"
                    verdict_data = json.loads(verdict_path.read_text(encoding="utf-8"))
                    runs = int(verdict_data["runs"])

                    if mode == "direct":
                        direct_summary = (blocks, score, runs)
                    elif mode == "merge":
                        if direct_summary != (blocks, score, runs):
                            raise AssertionError(
                                f"Merge vs direct mismatch for {case.head}: "
                                f"direct={direct_summary} != merge={(blocks, score, runs)}"
                            )
                        prov_data = json.loads(
                            (Path(pack_dir) / "provenance.json").read_text(encoding="utf-8")
                        )
                        if (
                            prov_data.get("pr_base_sha") != merges[case.head][0]
                            or prov_data.get("pr_head_sha") != merges[case.head][1]
                            or prov_data.get("head_sha") != merges[case.head][2]
                        ):
                            raise AssertionError(
                                f"CI provenance mismatch for {case.head}: {prov_data}"
                            )
                        if case.expected_exit == 1:
                            rep_proc = _run([otagate_bin, "replay", pack_dir])
                            if "REPRODUCED" not in rep_proc.stdout:
                                raise AssertionError(
                                    f"Replay failed for merge commit pack {pack_dir}: "
                                    f"{rep_proc.stdout}"
                                )

                    print(
                        f"[ok] gate {mode:6} -> {case.head}: verdict={verdict_data['verdict']} "
                        f"runs={runs} blocks={blocks} score={score:.1f} exit={proc.returncode}"
                    )
                else:
                    print(
                        f"[ok] gate {mode:6} -> {case.head}: exit={proc.returncode}, "
                        f"comment_len={len(comment_body)}, zero 'safe' substring"
                    )


def run_static_checks() -> None:
    """Run Ruff and cross-platform mypy checks across src, tests, and scripts."""
    ruff_bin = _resolve_executable("ruff")
    mypy_bin = _resolve_executable("mypy")
    for label, cmd in (
        ("ruff check src tests scripts", [ruff_bin, "check", "src", "tests", "scripts"]),
        (
            "ruff format --check src tests scripts",
            [ruff_bin, "format", "--check", "src", "tests", "scripts"],
        ),
        (
            "mypy --platform linux src tests scripts",
            [mypy_bin, "--platform", "linux", "src", "tests", "scripts"],
        ),
        (
            "mypy --platform win32 src tests scripts",
            [mypy_bin, "--platform", "win32", "src", "tests", "scripts"],
        ),
    ):
        proc = _run(cmd, check=False)
        if proc.returncode != 0:
            raise AssertionError(f"{label} failed:\n{proc.stdout}\n{proc.stderr}")
        print(f"[ok] {label} passed")


def main() -> int:
    validate_workflows()
    run_static_checks()
    merges = create_temp_merge_commits(
        [
            "release/r00-refactor",
            "release/r11-lowgrip-trigger-floor",
            "release/r05-brake-demand-reduced",
        ]
    )
    run_workflow_jobs(merges)
    print("All local CI workflow checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
