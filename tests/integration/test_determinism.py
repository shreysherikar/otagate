"""Integration tests verifying deterministic evidence outputs across repeats and PYTHONHASHSEED."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_determinism_module() -> Any:
    mod_path = REPO_ROOT / "scripts" / "check_determinism.py"
    spec = importlib.util.spec_from_file_location("otagate_check_determinism", mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_gate_content_determinism_repeats_and_hashseed() -> None:
    """Running gate twice and under PYTHONHASHSEED=0/1234 yields identical content for r11 and r00."""
    det = _load_determinism_module()
    det.verify_determinism(repo_root=REPO_ROOT, seed=1)
