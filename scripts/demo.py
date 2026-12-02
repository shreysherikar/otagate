"""One-command local demo launcher: checks repo, builds web if absent, runs doctor, serves."""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _ensure_web_bundle(repo_root: Path) -> None:
    """Ensure either web/dist or src/otagate/web_dist holds index.html."""
    dev_index = repo_root / "web" / "dist" / "index.html"
    pkg_index = repo_root / "src" / "otagate" / "web_dist" / "index.html"
    if pkg_index.is_file():
        return
    if dev_index.is_file():
        return
    spec = importlib.util.spec_from_file_location(
        "otagate_build_web", repo_root / "scripts" / "build_web.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.build_and_stage_web(repo_root)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check environment and launch OTA-Gate demo UI.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host address.")
    parser.add_argument("--port", type=int, default=8000, help="Bind port.")
    parser.add_argument("--no-open", action="store_true", help="Do not launch web browser.")
    args = parser.parse_args()

    for required in (
        REPO_ROOT / "config" / "blocks.yaml",
        REPO_ROOT / "golden" / "corpus.npz",
    ):
        if not required.is_file():
            raise FileNotFoundError(f"Missing required repository file: {required}")

    _ensure_web_bundle(REPO_ROOT)

    doc_proc = subprocess.run(
        [sys.executable, "-m", "otagate.cli", "doctor", "--repo", str(REPO_ROOT)],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if doc_proc.returncode != 0:
        return doc_proc.returncode

    serve_cmd = [
        sys.executable,
        "-m",
        "otagate.cli",
        "serve",
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--repo",
        str(REPO_ROOT),
    ]
    if not args.no_open:
        serve_cmd.append("--open")
    return subprocess.run(serve_cmd, cwd=str(REPO_ROOT), check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
