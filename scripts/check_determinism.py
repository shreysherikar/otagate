"""Verify content determinism of OTA-Gate runs across repeats and PYTHONHASHSEED values.

Runs the gate twice normally and across ``PYTHONHASHSEED=0`` and ``PYTHONHASHSEED=1234``
on both ``release/r11-lowgrip-trigger-floor`` (NO-GO) and ``release/r00-refactor`` (GO),
comparing ``verdict.json``, ``coverage``, ``runs.jsonl``, and counterexample arrays after
stripping non-deterministic run identifiers, timestamps, and paths. Folder names are
intentionally ignored because pack directories embed random run identifiers.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CASES: tuple[tuple[str, int], ...] = (
    ("release/r11-lowgrip-trigger-floor", 1),
    ("release/r00-refactor", 0),
)


def _normalize_value(val: Any) -> Any:
    """Strip volatile timestamps, run ids, and filesystem paths recursively."""
    if isinstance(val, dict):
        cleaned: dict[str, Any] = {}
        for k in sorted(val.keys()):
            if k in {"gate_run_id", "ts", "timestamp", "evidence_dir"}:
                continue
            cleaned[k] = _normalize_value(val[k])
        return cleaned
    if isinstance(val, list):
        return [_normalize_value(item) for item in val]
    if isinstance(val, str):
        return val.replace("\\", "/")
    return val


def load_normalized_runs(runs_jsonl: Path) -> list[dict[str, Any]]:
    """Load and normalize runs.jsonl records without timestamps or gate_run_id."""
    records: list[dict[str, Any]] = []
    for line in runs_jsonl.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(_normalize_value(json.loads(line)))
    return records


def compare_evidence_packs(pack_a: Path, pack_b: Path, *, label: str) -> None:
    """Assert two evidence packs contain identical analytical outputs regardless of directory name."""
    verdict_a = _normalize_value(json.loads((pack_a / "verdict.json").read_text(encoding="utf-8")))
    verdict_b = _normalize_value(json.loads((pack_b / "verdict.json").read_text(encoding="utf-8")))
    if verdict_a != verdict_b:
        raise AssertionError(f"[{label}] verdict.json mismatch: {verdict_a} != {verdict_b}")

    cov_a = verdict_a.get("coverage")
    cov_b = verdict_b.get("coverage")
    if cov_a != cov_b:
        raise AssertionError(f"[{label}] coverage dict mismatch: {cov_a} != {cov_b}")

    runs_a = load_normalized_runs(pack_a / "runs.jsonl")
    runs_b = load_normalized_runs(pack_b / "runs.jsonl")
    if runs_a != runs_b:
        raise AssertionError(
            f"[{label}] runs.jsonl mismatch (counts {len(runs_a)} vs {len(runs_b)})"
        )

    impact_a = _normalize_value(json.loads((pack_a / "impact.json").read_text(encoding="utf-8")))
    impact_b = _normalize_value(json.loads((pack_b / "impact.json").read_text(encoding="utf-8")))
    if impact_a != impact_b:
        raise AssertionError(f"[{label}] impact.json mismatch")

    diff_a = (pack_a / "diff.patch").read_text(encoding="utf-8")
    diff_b = (pack_b / "diff.patch").read_text(encoding="utf-8")
    if diff_a != diff_b:
        raise AssertionError(f"[{label}] diff.patch mismatch")

    ce_root_a = pack_a / "counterexamples"
    ce_root_b = pack_b / "counterexamples"
    subs_a = sorted(p.name for p in ce_root_a.iterdir() if p.is_dir()) if ce_root_a.is_dir() else []
    subs_b = sorted(p.name for p in ce_root_b.iterdir() if p.is_dir()) if ce_root_b.is_dir() else []
    if subs_a != subs_b:
        raise AssertionError(f"[{label}] counterexample count mismatch: {subs_a} vs {subs_b}")

    for sub in subs_a:
        dir_a = ce_root_a / sub
        dir_b = ce_root_b / sub

        sc_a = _normalize_value(json.loads((dir_a / "scenario.json").read_text(encoding="utf-8")))
        sc_b = _normalize_value(json.loads((dir_b / "scenario.json").read_text(encoding="utf-8")))
        if sc_a != sc_b:
            raise AssertionError(f"[{label}] counterexample/{sub}/scenario.json mismatch")

        shrunk_a = dir_a / "shrunk.json"
        shrunk_b = dir_b / "shrunk.json"
        if shrunk_a.is_file() != shrunk_b.is_file():
            raise AssertionError(f"[{label}] counterexample/{sub}/shrunk.json presence mismatch")
        if shrunk_a.is_file():
            sd_a = _normalize_value(json.loads(shrunk_a.read_text(encoding="utf-8")))
            sd_b = _normalize_value(json.loads(shrunk_b.read_text(encoding="utf-8")))
            if sd_a != sd_b:
                raise AssertionError(f"[{label}] counterexample/{sub}/shrunk.json mismatch")

        for npz_name in ("baseline.npz", "candidate.npz", "coast.npz"):
            pa = dir_a / npz_name
            pb = dir_b / npz_name
            if pa.is_file() != pb.is_file():
                raise AssertionError(f"[{label}] {npz_name} presence mismatch")
            if pa.is_file():
                with np.load(pa) as za, np.load(pb) as zb:
                    if sorted(za.files) != sorted(zb.files):
                        raise AssertionError(
                            f"[{label}] {npz_name} key mismatch: {za.files} vs {zb.files}"
                        )
                    for arr_key in za.files:
                        if not np.array_equal(za[arr_key], zb[arr_key], equal_nan=True):
                            raise AssertionError(
                                f"[{label}] {npz_name} array mismatch on key {arr_key!r}"
                            )


_ALLOW_DIRTY_SUPPORTED: bool | None = None


def _supports_allow_dirty(repo_root: Path, env: dict[str, str]) -> bool:
    """Detect once whether ``otagate.cli gate`` accepts ``--allow-dirty``."""
    global _ALLOW_DIRTY_SUPPORTED
    if _ALLOW_DIRTY_SUPPORTED is None:
        help_proc = subprocess.run(
            [sys.executable, "-m", "otagate.cli", "gate", "--help"],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        _ALLOW_DIRTY_SUPPORTED = "--allow-dirty" in help_proc.stdout
    return _ALLOW_DIRTY_SUPPORTED


def run_gate_subprocess(
    *,
    repo_root: Path,
    base_ref: str,
    head_ref: str,
    seed: int,
    expected_exit: int,
    evidence_root: Path,
    python_hash_seed: str | None = None,
    allow_dirty: bool = True,
) -> Path:
    """Invoke ``otagate.cli gate`` in an isolated subprocess and return its created pack dir."""
    evidence_root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    src_path = str(repo_root / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path
    if python_hash_seed is not None:
        env["PYTHONHASHSEED"] = python_hash_seed

    cmd = [
        sys.executable,
        "-m",
        "otagate.cli",
        "gate",
        "--base",
        base_ref,
        "--head",
        head_ref,
        "--seed",
        str(seed),
        "--evidence-dir",
        str(evidence_root),
        "--repo",
        str(repo_root),
    ]
    if allow_dirty and _supports_allow_dirty(repo_root, env):
        cmd.append("--allow-dirty")

    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != expected_exit:
        raise AssertionError(
            f"gate {head_ref} (PYTHONHASHSEED={python_hash_seed!r}) returned exit "
            f"{proc.returncode}, expected {expected_exit}.\nstdout:\n{proc.stdout}\n"
            f"stderr:\n{proc.stderr}"
        )

    packs = [p for p in evidence_root.iterdir() if p.is_dir()]
    if len(packs) != 1:
        raise AssertionError(f"Expected 1 evidence pack under {evidence_root}, found {len(packs)}")
    return packs[0]


def verify_determinism(repo_root: Path = REPO_ROOT, seed: int = 1) -> None:
    """Run repeat and PYTHONHASHSEED determinism checks across r11 and r00."""
    with tempfile.TemporaryDirectory(prefix="otagate-det-") as tmp_str:
        tmp_dir = Path(tmp_str)
        for head_ref, expected_exit in DEFAULT_CASES:
            slug = head_ref.replace("/", "_")
            pack_r1 = run_gate_subprocess(
                repo_root=repo_root,
                base_ref="baseline",
                head_ref=head_ref,
                seed=seed,
                expected_exit=expected_exit,
                evidence_root=tmp_dir / f"{slug}_repeat1",
            )
            pack_r2 = run_gate_subprocess(
                repo_root=repo_root,
                base_ref="baseline",
                head_ref=head_ref,
                seed=seed,
                expected_exit=expected_exit,
                evidence_root=tmp_dir / f"{slug}_repeat2",
            )
            compare_evidence_packs(pack_r1, pack_r2, label=f"{head_ref} repeat1 vs repeat2")

            pack_h0 = run_gate_subprocess(
                repo_root=repo_root,
                base_ref="baseline",
                head_ref=head_ref,
                seed=seed,
                expected_exit=expected_exit,
                evidence_root=tmp_dir / f"{slug}_hash0",
                python_hash_seed="0",
            )
            pack_h1234 = run_gate_subprocess(
                repo_root=repo_root,
                base_ref="baseline",
                head_ref=head_ref,
                seed=seed,
                expected_exit=expected_exit,
                evidence_root=tmp_dir / f"{slug}_hash1234",
                python_hash_seed="1234",
            )
            if pack_r1.name == pack_r2.name or pack_h0.name == pack_h1234.name:
                raise AssertionError("Expected unique random pack folder names per run")
            compare_evidence_packs(
                pack_h0, pack_h1234, label=f"{head_ref} PYTHONHASHSEED=0 vs 1234"
            )
            compare_evidence_packs(
                pack_r1, pack_h1234, label=f"{head_ref} default vs PYTHONHASHSEED=1234"
            )
            print(
                f"[ok] {head_ref} (seed={seed}): repeat & PYTHONHASHSEED (0 vs 1234) exact content match"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify deterministic OTA-Gate outputs.")
    parser.add_argument("--repo", type=Path, default=REPO_ROOT, help="Git repository root.")
    parser.add_argument("--seed", type=int, default=1, help="Scenario RNG seed.")
    args = parser.parse_args()
    verify_determinism(repo_root=args.repo.resolve(), seed=args.seed)
    print("All determinism checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
