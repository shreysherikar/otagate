"""Counterexample replay and deterministic verification."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from otagate.git_refs import RefResolutionError, resolve_git_ref
from otagate.sim.build import build_engine
from otagate.sim.scenario import Scenario
from otagate.sim.trace import trace


@dataclass(frozen=True)
class ReplayResult:
    """Outcome of replaying an evidence pack counterexample."""

    success: bool
    status: str  # "REPRODUCED" or "MISMATCH"
    counterexample_index: int
    differences: list[str]
    details: dict[str, Any]

    def print_summary(self) -> None:
        """Print verification outcome to console."""
        print(self.status)
        if not self.success:
            for diff in self.differences:
                print(f"  - {diff}")


def get_git_content_by_sha(repo_root: Path, sha: str, file_path: str) -> str:
    """Extract file content from git at a given commit or tree SHA."""
    cmd = ["git", "show", "--end-of-options", f"{sha}:{file_path}"]
    res = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def _resolve_head_controller_source(
    repo_root: Path,
    prov: dict[str, Any],
    file_path: str = "firmware/aeb/controller.py",
) -> str:
    """Resolve candidate controller source from head_sha or CI PR provenance fallback."""
    head_ref = str(prov["head_sha"])
    try:
        _, resolved_head = resolve_git_ref(repo_root, head_ref)
        return get_git_content_by_sha(repo_root, resolved_head, file_path)
    except (RefResolutionError, subprocess.CalledProcessError):
        pr_head_ref = prov.get("pr_head_sha")
        if not pr_head_ref:
            raise
        _, resolved_pr_head = resolve_git_ref(repo_root, str(pr_head_ref))
        merge_base_raw = str(prov.get("pr_base_sha") or prov["base_sha"])
        _, resolved_merge_base = resolve_git_ref(repo_root, merge_base_raw)
        merge_proc = subprocess.run(
            ["git", "merge-tree", "--write-tree", resolved_merge_base, resolved_pr_head],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=True,
        )
        tree_sha = merge_proc.stdout.strip().splitlines()[0]
        return get_git_content_by_sha(repo_root, tree_sha, file_path)


def replay(
    evidence_dir: Path | str,
    counterexample_index: int = 1,
    repo_root: Path | None = None,
) -> ReplayResult:
    """Rebuild simulation engines from stored SHAs and verify counterexample results.

    Parameters
    ----------
    evidence_dir : Path or str
        Path to the evidence pack directory.
    counterexample_index : int, default 1
        Index of the counterexample to verify.
    repo_root : Path, optional
        Repository root. If omitted, resolved from current working directory.

    Returns
    -------
    ReplayResult
        Verification result containing status ("REPRODUCED" or "MISMATCH").
    """
    ev_path = Path(evidence_dir).resolve()
    if repo_root is None:
        repo_root = Path(__file__).resolve().parent.parent.parent.parent
    else:
        repo_root = Path(repo_root).resolve()

    provenance_path = ev_path / "provenance.json"
    if not provenance_path.exists():
        return ReplayResult(
            success=False,
            status="MISMATCH",
            counterexample_index=counterexample_index,
            differences=[f"Missing provenance file: {provenance_path}"],
            details={},
        )

    with open(provenance_path, "r", encoding="utf-8") as f:
        prov = json.load(f)

    _, base_sha = resolve_git_ref(repo_root, str(prov["base_sha"]))

    ce_dir = ev_path / "counterexamples" / str(counterexample_index)
    scenario_path = ce_dir / "scenario.json"
    if not scenario_path.exists():
        return ReplayResult(
            success=False,
            status="MISMATCH",
            counterexample_index=counterexample_index,
            differences=[f"Missing scenario file: {scenario_path}"],
            details={},
        )

    with open(scenario_path, "r", encoding="utf-8") as f:
        ce_data = json.load(f)

    scen_dict = ce_data["scenario"]
    seed = int(ce_data["seed"])
    scen_obj = Scenario(
        v0=float(scen_dict["v0"]),
        gap0=float(scen_dict["gap0"]),
        vl_frac=float(scen_dict["vl_frac"]),
        a_lead=float(scen_dict["a_lead"]),
        mu=float(scen_dict["mu"]),
        lat=float(scen_dict["lat"]),
        sigma=float(scen_dict["sigma"]),
        p_drop=float(scen_dict["p_drop"]),
    )

    # Rebuild engines from stored commit SHAs (with CI PR merge-tree fallback if needed)
    cache_dir = repo_root / ".otagate_cache" / "engines"
    base_src = get_git_content_by_sha(repo_root, base_sha, "firmware/aeb/controller.py")
    head_src = _resolve_head_controller_source(repo_root, prov, "firmware/aeb/controller.py")

    engine_base = build_engine(base_src, cache_dir)
    engine_cand = build_engine(head_src, cache_dir)

    # Re-run simulation traces
    trace_b = trace(engine_base, scen_obj, seed, role=0)
    trace_c = trace(engine_cand, scen_obj, seed, role=0)

    diffs: list[str] = []

    # Verify scalar run metrics against scenario.json stored outputs if present
    stored_cand = ce_data.get("candidate", {})
    if stored_cand:
        for metric in ("min_gap", "impact", "peak_decel"):
            if metric in stored_cand:
                act = float(trace_c[metric])
                exp = float(stored_cand[metric])
                if abs(act - exp) > 1e-9:
                    diffs.append(f"Candidate {metric}: actual {act} != stored {exp}")

        if "collided" in stored_cand:
            act_col = bool(trace_c["collided"])
            exp_col = bool(stored_cand["collided"])
            if act_col != exp_col:
                diffs.append(f"Candidate collided: actual {act_col} != stored {exp_col}")

    stored_base = ce_data.get("baseline", {})
    if stored_base:
        for metric in ("min_gap", "impact", "peak_decel"):
            if metric in stored_base:
                act = float(trace_b[metric])
                exp = float(stored_base[metric])
                if abs(act - exp) > 1e-9:
                    diffs.append(f"Baseline {metric}: actual {act} != stored {exp}")

    # Verify stored .npz arrays if present
    cand_npz = ce_dir / "candidate.npz"
    if cand_npz.exists():
        stored_npz = np.load(cand_npz)
        for key in ("t", "ego_v", "lead_v", "gap", "decel_applied"):
            if key in stored_npz and not np.allclose(trace_c[key], stored_npz[key], atol=1e-9):
                diffs.append(f"Array mismatch in candidate.npz for series '{key}'")

    base_npz = ce_dir / "baseline.npz"
    if base_npz.exists():
        stored_npz = np.load(base_npz)
        for key in ("t", "ego_v", "lead_v", "gap", "decel_applied"):
            if key in stored_npz and not np.allclose(trace_b[key], stored_npz[key], atol=1e-9):
                diffs.append(f"Array mismatch in baseline.npz for series '{key}'")

    success = len(diffs) == 0
    status = "REPRODUCED" if success else "MISMATCH"

    return ReplayResult(
        success=success,
        status=status,
        counterexample_index=counterexample_index,
        differences=diffs,
        details={
            "baseline": {
                "min_gap": trace_b["min_gap"],
                "collided": trace_b["collided"],
                "impact": trace_b["impact"],
            },
            "candidate": {
                "min_gap": trace_c["min_gap"],
                "collided": trace_c["collided"],
                "impact": trace_c["impact"],
            },
        },
    )
