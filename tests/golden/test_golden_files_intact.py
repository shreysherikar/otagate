"""Integrity check for golden reference files.

Verifies that the reference files in golden/ match the SHA-256 hashes recorded
in golden/manifest.json.
"""

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOLDEN_DIR = REPO_ROOT / "golden"


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def test_manifest_exists():
    manifest_path = GOLDEN_DIR / "manifest.json"
    assert manifest_path.exists(), "golden/manifest.json does not exist"


def test_golden_files_intact():
    manifest_path = GOLDEN_DIR / "manifest.json"
    assert manifest_path.exists(), "golden/manifest.json does not exist"

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    file_hashes = manifest.get("files", {})
    assert len(file_hashes) > 0, "No files recorded in golden/manifest.json"

    for filename, expected_hash in file_hashes.items():
        filepath = GOLDEN_DIR / filename
        assert filepath.exists(), f"Golden file {filename} is missing"
        actual_hash = compute_sha256(filepath)
        assert actual_hash == expected_hash, (
            f"Hash mismatch for {filename}: expected {expected_hash}, got {actual_hash}"
        )
