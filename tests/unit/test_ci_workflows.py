"""Unit checks for GitHub Actions workflow definitions and local CI validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"


def _normalize_yaml(raw: Any) -> Any:
    if isinstance(raw, dict):
        return {("on" if k is True else str(k)): _normalize_yaml(v) for k, v in raw.items()}
    if isinstance(raw, list):
        return [_normalize_yaml(item) for item in raw]
    return raw


def test_ota_gate_workflow_schema_and_contract() -> None:
    """The ota-gate workflow defines full-history checkout, fork fallback, artifacts, and exit check."""
    wf_path = WORKFLOWS_DIR / "ota-gate.yml"
    assert wf_path.is_file()
    raw_text = wf_path.read_text(encoding="utf-8")
    doc = _normalize_yaml(yaml.safe_load(raw_text))

    assert doc["name"] == "ota-gate"
    assert "pull_request" in doc["on"]
    assert "pull_request_target" not in doc["on"]
    assert "workflow_dispatch" in doc["on"]
    assert doc["permissions"] == {"contents": "read", "pull-requests": "write"}

    job = doc["jobs"]["ota-gate"]
    assert job["runs-on"] == "ubuntu-latest"
    commands_list = job["steps"]
    assert isinstance(commands_list, list) and len(commands_list) >= 8

    # Verify merge-base computation, cache key (OS, py, numba, src+firmware), and PR provenance
    assert "fetch-depth: 0" in raw_text
    assert "git merge-base" in raw_text
    assert ".otagate_cache" in raw_text
    assert "${{ runner.os }}" in raw_text
    assert "steps.cache_meta.outputs.py" in raw_text
    assert "steps.cache_meta.outputs.numba" in raw_text
    assert "hashFiles('src/**', 'firmware/**')" in raw_text
    assert "OTAGATE_PR_BASE_SHA" in raw_text
    assert "OTAGATE_PR_HEAD_SHA" in raw_text
    assert "otagate doctor" in raw_text
    assert "otagate corpus verify" in raw_text
    assert "--format github" in raw_text
    assert "<!-- otagate-pr-comment -->" in raw_text
    assert "GITHUB_STEP_SUMMARY" in raw_text
    assert "actions/upload-artifact@v4" in raw_text
    assert "if: always()" in raw_text
    assert "actions/github-script@v7" in raw_text
    assert "no regression found within budget" in raw_text


def test_tests_workflow_schema_and_suites() -> None:
    """The tests workflow runs lint, type check, fast tests, experiment repro, and Playwright."""
    wf_path = WORKFLOWS_DIR / "tests.yml"
    assert wf_path.is_file()
    raw_text = wf_path.read_text(encoding="utf-8")
    doc = _normalize_yaml(yaml.safe_load(raw_text))

    assert doc["name"] == "tests"
    assert "push" in doc["on"]
    assert "pull_request" in doc["on"]
    assert doc["permissions"] == {"contents": "read"}

    jobs = doc["jobs"]
    assert "lint-and-tests" in jobs
    assert "experiment-repro" in jobs
    assert "web-and-e2e" in jobs

    # Verify release/* branch & baseline tag hydration and constraints in every job
    assert "'+refs/heads/release/*:refs/heads/release/*'" in raw_text
    assert "refs/tags/baseline:refs/tags/baseline" in raw_text
    for job_name in ("lint-and-tests", "experiment-repro", "web-and-e2e"):
        job_cmds = jobs[job_name]["steps"]
        assert any(
            "'+refs/heads/release/*:refs/heads/release/*'" in str(c.get("run", ""))
            for c in job_cmds
        ), f"tests.yml job {job_name} missing local release/* fetch"
        assert any("-c constraints.txt" in str(c.get("run", "")) for c in job_cmds), (
            f"tests.yml job {job_name} missing -c constraints.txt"
        )

    repro_strategy = jobs["experiment-repro"]["strategy"]
    assert repro_strategy["fail-fast"] is False
    assert repro_strategy["matrix"]["python-version"] == ["3.14", "3.12"]

    constraints_text = (REPO_ROOT / "constraints.txt").read_text(encoding="utf-8")
    for pkg in ("numpy==", "numba==", "scipy==", "scikit-learn==", "pandas==", "pydantic=="):
        assert pkg in constraints_text

    for required in (
        "ruff check",
        "ruff format --check",
        "mypy src tests scripts",
        "pytest -q tests/integration/test_experiment_repro.py",
        "npm run build",
        "npm run test:e2e",
    ):
        assert required in raw_text


def test_get_git_file_content_missing_ref_raises_actionable_error() -> None:
    """Missing git ref error clearly identifies the ref and local fetch fix."""
    import pytest

    from otagate.experiments.runner import get_git_file_content

    missing_ref = "release/nonexistent-ci-check-branch"
    with pytest.raises(RuntimeError) as exc_info:
        get_git_file_content(REPO_ROOT, missing_ref, "firmware/aeb/controller.py")
    msg = str(exc_info.value)
    assert missing_ref in msg
    assert "'+refs/heads/release/*:refs/heads/release/*'" in msg
    assert "baseline" in msg


def test_workflows_have_no_invalid_git_fetch_flags() -> None:
    """Reject non-positive git fetch --depth arguments and swallowed base-ref fetch failures."""
    import re

    for wf_name in ("tests.yml", "ota-gate.yml"):
        raw_text = (WORKFLOWS_DIR / wf_name).read_text(encoding="utf-8")
        assert not re.search(r"git\s+fetch\b[^\n]*--depth(?:=|\s+)0\b", raw_text), (
            f"{wf_name} passes invalid --depth=0 to git fetch"
        )
        assert not re.search(r"git\s+fetch\b[^\n]*\|\|\s*true", raw_text), (
            f"{wf_name} silently masks git fetch failure with '|| true'"
        )
        assert "refs/remotes/origin/${" in raw_text, (
            f"{wf_name} must fetch PR base ref into refs/remotes/origin/"
        )


def test_ci_artifacts_and_scripts_present() -> None:
    """Architecture ADR and local CI runner exist cleanly."""
    assert (REPO_ROOT / "docs" / "adr" / "0003-ci-gate-architecture.md").is_file()
    assert (REPO_ROOT / "scripts" / "run_ci_locally.py").is_file()
    assert "'+refs/heads/release/*:refs/heads/release/*'" in (
        WORKFLOWS_DIR / "ota-gate.yml"
    ).read_text(encoding="utf-8")


def test_docker_files_and_contracts_valid() -> None:
    """Dockerfile, .dockerignore, and docker_smoke.py satisfy offline/non-root contracts."""
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    smoke_py = (REPO_ROOT / "scripts" / "docker_smoke.py").read_text(encoding="utf-8")

    # .git must NOT be excluded by .dockerignore
    for line in dockerignore.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        assert stripped not in (".git", ".git/"), ".dockerignore must not exclude .git"

    assert "FROM node:" in dockerfile
    assert "FROM python:3.12-slim" in dockerfile
    assert "USER otagate" in dockerfile
    assert "git config --system --add safe.directory /app" in dockerfile
    assert "39" in dockerfile and "baseline" in dockerfile
    assert "release/r00-refactor" in dockerfile
    assert '"--host", "0.0.0.0"' in dockerfile
    assert "HEALTHCHECK" in dockerfile and "/api/health" in dockerfile
    assert "release/r11-lowgrip-trigger-floor" in smoke_py
    assert "release/r00-refactor" in smoke_py
