"""Offline local runner and YAML validator for the GitHub Actions CI workflows.

Validates `.github/workflows/ota-gate.yml` and `.github/workflows/tests.yml`
without requiring GitHub, simulates PR merge-base resolution and mergeability
against the three demo release branches, runs `otagate doctor`, `otagate corpus
verify`, and `otagate gate --format github`, and verifies GO/NO-GO/error exit
codes and PR comment invariants.
"""

from __future__ import annotations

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
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Execute a command and return its completed process."""
    return subprocess.run(
        cmd,
        cwd=cwd,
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

    # Validate ota-gate.yml schema and key requirements
    if ota_doc.get("name") != "ota-gate":
        raise AssertionError(f"Unexpected ota-gate workflow name: {ota_doc.get('name')!r}")
    on_block = ota_doc.get("on", {})
    if "pull_request" not in on_block or "workflow_dispatch" not in on_block:
        raise AssertionError("ota-gate.yml must trigger on pull_request and workflow_dispatch")

    perms = ota_doc.get("permissions", {})
    if perms.get("contents") != "read" or perms.get("pull-requests") != "write":
        raise AssertionError(f"Unexpected permissions in ota-gate.yml: {perms!r}")

    gate_job = ota_doc.get("jobs", {}).get("ota-gate")
    if not isinstance(gate_job, dict) or not gate_job.get("steps"):
        raise AssertionError("ota-gate.yml must define jobs.ota-gate with non-empty entries")

    for required_fragment in (
        "fetch-depth: 0",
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
    for job_name in ("lint-and-tests", "web-and-e2e"):
        job_cfg = tests_jobs.get(job_name)
        if not isinstance(job_cfg, dict) or not job_cfg.get("steps"):
            raise AssertionError(f"tests.yml missing job or commands: {job_name}")

    for required_fragment in (
        "ruff check",
        "ruff format --check",
        "mypy src tests",
        "--ignore=tests/integration/test_experiment_repro.py",
        "npm run build",
        "npm run test:e2e",
    ):
        if required_fragment not in tests_raw:
            raise AssertionError(f"tests.yml missing required entry: {required_fragment!r}")

    print("[ok] Both workflow YAML files passed PyYAML structural & schema validation")


def verify_pr_mergeability(otagate_branches: list[str]) -> None:
    """Verify simulated PR merges of release branches into develop are conflict-free."""
    for branch in otagate_branches:
        mb = _run(["git", "merge-base", "develop", branch])
        merge_base_sha = mb.stdout.strip()
        mt = _run(["git", "merge-tree", "--write-tree", "develop", branch], check=False)
        if mt.returncode != 0:
            raise AssertionError(
                f"Simulated PR merge conflict for {branch} into develop:\n{mt.stdout}\n{mt.stderr}"
            )
        tree_sha = mt.stdout.strip().splitlines()[0]
        print(f"[ok] {branch}: merge-base={merge_base_sha[:7]}, conflict-free tree={tree_sha[:7]}")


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


def run_workflow_jobs() -> None:
    """Execute the ota-gate workflow commands locally against demo refs and error cases."""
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
                "otagate gate --base baseline --head release/r00-refactor",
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
            ev_dir = tmp_dir / case.head.replace("/", "_")
            ev_dir.mkdir(parents=True, exist_ok=True)
            events_path = ev_dir / "events.jsonl"

            proc = _run(
                [
                    otagate_bin,
                    "gate",
                    "--base",
                    "baseline",
                    "--head",
                    case.head,
                    "--format",
                    "github",
                    "--evidence-dir",
                    str(ev_dir),
                    "--events",
                    str(events_path),
                ],
                check=False,
            )
            if proc.returncode != case.expected_exit:
                raise AssertionError(
                    f"gate {case.head} returned exit {proc.returncode}, "
                    f"expected {case.expected_exit}.\n"
                    f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
                )

            comment_body = _build_pr_comment_body(proc.stdout, proc.stderr, proc.returncode)
            if "safe" in comment_body.lower():
                raise AssertionError(
                    f"Forbidden word 'safe' appeared in PR comment for {case.head}"
                )

            for fragment in case.must_contain:
                if fragment not in comment_body:
                    raise AssertionError(
                        f"Missing {fragment!r} in PR comment for {case.head}:\n{comment_body}"
                    )
            for forbidden in case.must_not_contain:
                if forbidden in comment_body:
                    raise AssertionError(
                        f"Unexpected {forbidden!r} in PR comment for {case.head}:\n{comment_body}"
                    )

            print(
                f"[ok] gate baseline -> {case.head}: exit={proc.returncode}, "
                f"comment_len={len(comment_body)}, zero 'safe' substring"
            )


def main() -> int:
    validate_workflows()
    verify_pr_mergeability(
        [
            "release/r00-refactor",
            "release/r11-lowgrip-trigger-floor",
            "release/r05-brake-demand-reduced",
        ]
    )
    run_workflow_jobs()
    print("All local CI workflow checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
