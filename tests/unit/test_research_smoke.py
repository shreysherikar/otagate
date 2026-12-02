"""Smoke test verifying the legacy research prototype behavior.

Runs demo.py with release 11 in an isolated temporary working directory
containing a copy of research/ and verifies that NO-GO is printed.
"""

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RESEARCH_DIR = REPO_ROOT / "research"


def test_legacy_demo_release_11_prints_no_go(tmp_path: Path):
    temp_research = tmp_path / "research"
    shutil.copytree(RESEARCH_DIR, temp_research)

    demo_script = temp_research / "demo.py"
    assert demo_script.exists()

    result = subprocess.run(
        [sys.executable, str(demo_script), "--release", "11"],
        cwd=str(temp_research),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, f"Legacy demo failed to run: {result.stderr}"
    assert "verdict         : NO-GO" in result.stdout, (
        f"Expected verdict NO-GO in output, got:\n{result.stdout}"
    )
