"""Cross-platform Docker image build, runtime, and gate smoke verifier."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_docker(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        raise RuntimeError("Docker CLI ('docker') is not installed on PATH.")
    return subprocess.run(
        [docker_bin, *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def ensure_docker_ready() -> None:
    """Verify Docker CLI is installed and Docker daemon accepts commands."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        raise RuntimeError("Docker CLI is not installed on this machine.")
    proc = _run_docker(["info", "--format", "{{.ServerVersion}}"], check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Docker daemon is not running or unreachable: {detail}")


def run_smoke(
    *,
    tag: str = "otagate:smoke",
    container_name: str = "otagate-smoke-ctr",
    port: int = 8100,
    keep_image: bool = False,
) -> int:
    """Build container, verify doctor + r11/r00 gates + /api/health, and clean up."""
    ensure_docker_ready()

    print(f"[docker] building {tag}...")
    subprocess.run(["docker", "build", "-t", tag, "."], cwd=str(REPO_ROOT), check=True)

    size_out = _run_docker(["image", "inspect", tag, "--format", "{{.Size}}"]).stdout.strip()
    size_mb = int(size_out) / (1024 * 1024)
    print(f"[docker] image size: {size_out} bytes ({size_mb:.1f} MiB)")

    _run_docker(["rm", "-f", container_name], check=False)
    t0 = time.perf_counter()
    try:
        _run_docker(
            ["run", "-d", "--name", container_name, "-p", f"{port}:8000", tag],
            check=True,
        )

        health_url = f"http://127.0.0.1:{port}/api/health"
        healthy = False
        start_elapsed = 0.0
        for _ in range(120):
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        start_elapsed = time.perf_counter() - t0
                        healthy = True
                        break
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.25)
        if not healthy:
            raise RuntimeError(f"Container failed to respond 200 OK at {health_url}")
        print(f"[docker] /api/health 200 OK after warm startup in {start_elapsed:.2f} s")

        root_url = f"http://127.0.0.1:{port}/"
        with urllib.request.urlopen(root_url, timeout=5.0) as root_resp:
            root_html = root_resp.read().decode("utf-8", errors="replace")
            if root_resp.status != 200 or "OTA-Gate" not in root_html:
                raise AssertionError(
                    f"Unexpected response from {root_url}: status={root_resp.status}"
                )
        print("[docker] web UI / served 200 OK with bundled SPA")

        who = _run_docker(["exec", container_name, "id", "-un"], check=False)
        uid = _run_docker(["exec", container_name, "id", "-u"], check=False)
        if who.returncode != 0 or who.stdout.strip() != "otagate" or uid.stdout.strip() == "0":
            raise AssertionError(
                f"Expected non-root user 'otagate', got user={who.stdout!r} uid={uid.stdout!r}"
            )
        print(
            f"[docker] verified non-root execution: {who.stdout.strip()} (uid={uid.stdout.strip()})"
        )

        doc = _run_docker(["exec", container_name, "otagate", "doctor"], check=False)
        if doc.returncode != 0:
            raise AssertionError(
                f"docker doctor failed ({doc.returncode}):\n{doc.stdout}\n{doc.stderr}"
            )
        print("[docker] otagate doctor passed inside container")

        r11 = _run_docker(
            [
                "exec",
                container_name,
                "otagate",
                "gate",
                "--base",
                "baseline",
                "--head",
                "release/r11-lowgrip-trigger-floor",
                "--seed",
                "1",
                "--format",
                "json",
            ],
            check=False,
        )
        if r11.returncode != 1:
            raise AssertionError(f"Expected r11 exit 1, got {r11.returncode}:\n{r11.stdout}")
        r11_json = json.loads(r11.stdout)
        if r11_json.get("first_failure_run") != 39:
            raise AssertionError(f"Expected r11 first_failure_run=39, got {r11_json}")
        ev_dir_ctr = str(r11_json.get("evidence_dir", ""))
        chk_ev = _run_docker(
            ["exec", container_name, "test", "-f", f"{ev_dir_ctr}/verdict.json"], check=False
        )
        if chk_ev.returncode != 0:
            raise AssertionError(f"Expected container evidence pack verdict.json in {ev_dir_ctr!r}")
        print(f"[docker] r11 gate returned exit 1 at run 39 (evidence: {ev_dir_ctr})")

        r00 = _run_docker(
            [
                "exec",
                container_name,
                "otagate",
                "gate",
                "--base",
                "baseline",
                "--head",
                "release/r00-refactor",
                "--seed",
                "1",
                "--format",
                "json",
            ],
            check=False,
        )
        if r00.returncode != 0:
            raise AssertionError(f"Expected r00 exit 0, got {r00.returncode}:\n{r00.stdout}")
        r00_json = json.loads(r00.stdout)
        if r00_json.get("runs") != 20:
            raise AssertionError(f"Expected r00 runs=20, got {r00_json}")
        print("[docker] r00 gate returned exit 0 at run 20")
    finally:
        _run_docker(["rm", "-f", container_name], check=False)
        if not keep_image:
            _run_docker(["rmi", "-f", tag], check=False)

    print("Docker smoke verification passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and smoke-test OTA-Gate Docker image.")
    parser.add_argument("--tag", default="otagate:smoke", help="Docker image tag.")
    parser.add_argument("--port", type=int, default=8100, help="Host port mapped to 8000.")
    parser.add_argument("--keep-image", action="store_true", help="Do not delete smoke image.")
    args = parser.parse_args()
    try:
        return run_smoke(tag=args.tag, port=args.port, keep_image=args.keep_image)
    except RuntimeError as exc:
        print(f"Docker smoke skipped/aborted: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
