"""Build the frontend bundle with npm and stage it into src/otagate/web_dist."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
DIST_DIR = WEB_DIR / "dist"
PACKAGE_DIST_DIR = REPO_ROOT / "src" / "otagate" / "web_dist"


def resolve_npm() -> str:
    """Resolve npm executable cross-platform (npm.cmd on Windows)."""
    candidates = ("npm.cmd", "npm") if os.name == "nt" else ("npm",)
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("npm executable not found on PATH.")


def build_and_stage_web(repo_root: Path = REPO_ROOT) -> Path:
    """Install dependencies, build the Vite bundle, and copy web/dist into src/otagate/web_dist."""
    web_dir = repo_root / "web"
    dist_dir = web_dir / "dist"
    pkg_dist_dir = repo_root / "src" / "otagate" / "web_dist"

    npm_bin = resolve_npm()
    subprocess.run([npm_bin, "ci"], cwd=str(web_dir), check=True)
    subprocess.run([npm_bin, "run", "build"], cwd=str(web_dir), check=True)

    index_html = dist_dir / "index.html"
    if not index_html.is_file():
        raise FileNotFoundError(f"Expected built frontend entrypoint at {index_html}")

    if pkg_dist_dir.exists():
        shutil.rmtree(pkg_dist_dir)
    stale_build_dist = repo_root / "build" / "lib" / "otagate" / "web_dist"
    if stale_build_dist.exists():
        shutil.rmtree(stale_build_dist)
    shutil.copytree(dist_dir, pkg_dist_dir)
    return pkg_dist_dir


def main() -> int:
    target = build_and_stage_web()
    file_count = sum(1 for p in target.rglob("*") if p.is_file())
    total_bytes = sum(p.stat().st_size for p in target.rglob("*") if p.is_file())
    print(f"Staged {file_count} web assets ({total_bytes} bytes) -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
