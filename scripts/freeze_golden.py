"""Freeze golden reference data from legacy research code.

This script executes the research implementation of the AEB simulator and
differential oracle across fixed test scenarios and records the deterministic
reference outputs, hashes, and environment details into golden/.
"""

import hashlib
import json
import platform
import shutil
import sys
from pathlib import Path

import numpy as np

# Ensure research modules can be imported
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "research"))

import aebsim
import stream


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    golden_dir = REPO_ROOT / "golden"
    golden_dir.mkdir(exist_ok=True)
    research_dir = REPO_ROOT / "research"

    # 1. Generate fixed 600 scenarios: rng seed 4242, uniform over [LO, HI]
    n_scenarios = 600
    rng = np.random.default_rng(4242)
    X = aebsim.LO + (aebsim.HI - aebsim.LO) * rng.random((n_scenarios, 8))
    seeds = np.arange(1, n_scenarios + 1)  # seeds 1 to 600

    # 2. Hand-made faults: [-1, 0, 1..12]
    hand_mutants = [-1, 0] + list(range(1, 13))

    # 3. Automatic faults: 26 kept mutants from automut_screen.json
    automut_path = research_dir / "automut_screen.json"
    with open(automut_path, "r", encoding="utf-8") as f:
        automut_all = json.load(f)
    kept_automut = [m for m in automut_all if m.get("screen_rate", 0) >= 0.0002]

    # Pre-allocate arrays
    # sim_cp returns (min_gap, collided, impact, peak_decel, m_trig, m_gate, m_lat) -> shape 7
    # evaluate2 / evaluate_cp returns (viol, rc, rg, fa_c, fa_g, div) -> shape 6

    hand_sim = np.zeros((len(hand_mutants), n_scenarios, 7), dtype=np.float64)
    auto_sim = np.zeros((len(kept_automut), n_scenarios, 7), dtype=np.float64)

    hand_judge = np.zeros((len(range(1, 13)), n_scenarios, 6), dtype=np.float64)
    auto_judge = np.zeros((len(kept_automut), n_scenarios, 6), dtype=np.float64)

    print("Computing sim_fingerprint for hand mutants...")
    for m_idx, mut in enumerate(hand_mutants):
        for i in range(n_scenarios):
            hand_sim[m_idx, i] = aebsim.sim_cp(X[i], mut, int(seeds[i]), aebsim.DEFAULT_CP)

    print("Computing sim_fingerprint for automatic mutants...")
    for a_idx, m in enumerate(kept_automut):
        cp = np.array(m["cp"], dtype=np.float64)
        for i in range(n_scenarios):
            auto_sim[a_idx, i] = aebsim.sim_cp(X[i], 0, int(seeds[i]), cp)

    sim_fingerprint_path = golden_dir / "sim_fingerprint.npz"
    np.savez_compressed(
        sim_fingerprint_path,
        scenarios=X,
        seeds=seeds,
        hand_mutants=np.array(hand_mutants),
        hand_sim=hand_sim,
        auto_sim=auto_sim,
    )
    print(f"Saved {sim_fingerprint_path}")

    print("Computing judgement_fingerprint for hand mutants (1..12)...")
    for m_idx, mut in enumerate(range(1, 13)):
        for i in range(n_scenarios):
            hand_judge[m_idx, i] = aebsim.evaluate2(X[i], mut, int(seeds[i]))

    print("Computing judgement_fingerprint for automatic mutants...")
    for a_idx, m in enumerate(kept_automut):
        cp = np.array(m["cp"], dtype=np.float64)
        for i in range(n_scenarios):
            auto_judge[a_idx, i] = aebsim.evaluate_cp(X[i], cp, int(seeds[i]))

    judgement_fingerprint_path = golden_dir / "judgement_fingerprint.npz"
    np.savez_compressed(
        judgement_fingerprint_path,
        hand_judge=hand_judge,
        auto_judge=auto_judge,
    )
    print(f"Saved {judgement_fingerprint_path}")

    # 4. Copy research data files into golden/
    files_to_copy = [
        "corpus.npz",
        "automut_screen.json",
        "results.json",
        "summary.csv",
        "ev_0.json",
        "ev_11.json",
    ]
    for filename in files_to_copy:
        src = research_dir / filename
        dst = golden_dir / filename
        shutil.copy2(src, dst)
        print(f"Copied {filename} to golden/")

    # 5. Compute risk_table.json using stream.score
    blocks = [
        "ttc_trigger",
        "speed_gate",
        "lateral_gate",
        "track_mgmt",
        "brake_actuation",
        "sensor_filter",
    ]
    risk_table = {}
    for b in blocks:
        sc = float(stream.score(b))
        tier = 2 if sc >= 7.0 else (1 if sc >= 3.0 else 0)
        risk_table[b] = {
            "score": sc,
            "tier": tier,
        }
    risk_table["none"] = {"score": 0.0, "tier": 0}

    risk_table_path = golden_dir / "risk_table.json"
    with open(risk_table_path, "w", encoding="utf-8") as f:
        json.dump(risk_table, f, indent=2)
    print(f"Saved {risk_table_path}")

    # 6. Generate manifest.json
    all_golden_files = sorted([p.name for p in golden_dir.glob("*") if p.name != "manifest.json"])
    file_hashes = {}
    for fname in all_golden_files:
        fpath = golden_dir / fname
        file_hashes[fname] = compute_sha256(fpath)

    import numba
    import pandas
    import scipy
    import sklearn

    manifest = {
        "files": file_hashes,
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python_version": sys.version,
            "numpy_version": np.__version__,
            "numba_version": numba.__version__,
            "scipy_version": scipy.__version__,
            "pandas_version": pandas.__version__,
            "sklearn_version": sklearn.__version__,
        },
    }

    manifest_path = golden_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"Saved {manifest_path} with {len(file_hashes)} entries.")


if __name__ == "__main__":
    main()
