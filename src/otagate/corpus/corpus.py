"""Corpus data model, validation, and builders for regression testing."""

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from otagate.sim.build import Engine
from otagate.sim.scenario import Scenario

# Fixed ODD boundaries from kinematic AEB model
NAMES = ["v0", "gap0", "vl_frac", "a_lead", "mu", "lat", "sigma", "p_drop"]
LO = np.array([15.0, 15.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0], dtype=np.float64)
HI = np.array([60.0, 80.0, 1.1, 8.0, 1.0, 3.2, 0.4, 0.3], dtype=np.float64)

FUNCS = [
    "ttc_trigger",
    "speed_gate",
    "lateral_gate",
    "sensor_filter",
    "track_mgmt",
    "brake_actuation",
]
REACH_KIND = {
    "ttc_trigger": 0,
    "brake_actuation": 1,
    "track_mgmt": 2,
    "speed_gate": 3,
    "lateral_gate": 3,
    "sensor_filter": 3,
}


def denorm(u: np.ndarray) -> np.ndarray:
    """Scale unit hypercube vector [0, 1]^8 into ODD range [LO, HI]."""
    return LO + (HI - LO) * np.clip(u, 0.0, 1.0)


def wrong_func(func: str) -> str:
    """Cyclic successor function for the 'wrong-diff' control strategy."""
    idx = FUNCS.index(func)
    return FUNCS[(idx + 1) % len(FUNCS)]


def reached(x: np.ndarray, seed: int, kind: int, engine: Engine | None = None) -> bool:
    """Determine whether the baseline run reaches the changed code path.

    kind:
      0: trigger evaluated (m_trig < 999.0)
      1: brake engaged (peak_decel > 0.0)
      2: sensor dropout occurs (p_drop > 0.02)
      3: always reaches (True)
    """
    if kind == 3:
        return True
    if kind == 2:
        return bool(x[7] > 0.02)

    # For kind 0 or 1, run the baseline engine
    if engine is not None:
        res = engine.run_arr(x, seed, role=0)
        if kind == 0:
            return bool(res[4] < 999.0)
        if kind == 1:
            return bool(res[3] > 0.0)

    return True


@dataclass
class Corpus:
    """In-memory baseline scenario corpus and near-miss / margin analysis."""

    X: np.ndarray  # (N, 8) scenario inputs
    S: np.ndarray  # (N,) noise seeds
    rg: (
        np.ndarray
    )  # (N,) collision margin (min_gap if no collision, else -impact; 30.0 if not overlap)
    m_trig: np.ndarray  # (N,) trigger margin
    m_gate: np.ndarray  # (N,) speed gate margin
    m_lat: np.ndarray  # (N,) lateral margin
    stress: np.ndarray  # (N,) sensor stress
    fag: np.ndarray  # (N,) false alarm indicator / peak decel on safe coasting
    safe: np.ndarray  # (N,) 1.0 if coasting is safe, else 0.0
    baseline_hash: str | None = None
    rng_seed: int = 777

    def __len__(self) -> int:
        return len(self.X)

    def get_scenario(self, idx: int) -> tuple[Scenario, int]:
        """Return Scenario dataclass and seed for index idx."""
        return Scenario.from_array(self.X[idx]), int(self.S[idx])

    def collision_boundary(self) -> np.ndarray:
        """Indices of scenarios on the collision boundary (near-misses)."""
        rg = self.rg
        return np.where(((rg >= 0.0) & (rg < 1.5)) | ((rg < 0.0) & (rg > -2.0)))[0]

    def false_activation_pool(self, q: float = 0.25) -> np.ndarray:
        """Indices where coasting is safe and baseline trigger margin is in lowest quantile q."""
        safe_mask = self.safe > 0.5
        v = self.m_trig
        ok = safe_mask & (v < 999.0)
        if ok.sum() < 20:
            return np.where(safe_mask)[0]
        thr = np.quantile(v[ok], q)
        return np.where(ok & (v <= thr))[0]

    def fragile(self, func: str, q: float = 0.10) -> np.ndarray:
        """Scenarios where the baseline decision made by func was closest to flipping."""
        if func == "ttc_trigger":
            v = self.m_trig
            ok = v < 999.0
            thr = np.quantile(v[ok], q)
            return np.where(ok & (v <= thr))[0]
        if func == "speed_gate":
            v = self.m_gate
            return np.where(v <= np.quantile(v, q))[0]
        if func == "lateral_gate":
            v = self.m_lat
            return np.where(v <= np.quantile(v, q))[0]
        if func in ("sensor_filter", "track_mgmt"):
            v = self.stress
            return np.where(v >= np.quantile(v, 1.0 - q))[0]
        return self.collision_boundary()

    def diff_pool(self, func: str, mode: str = "union") -> np.ndarray:
        """Research diff pool combining fragile scenarios and collision boundary."""
        f = self.fragile(func)
        b = self.collision_boundary()
        if mode == "func":
            return f
        if mode == "union":
            return np.unique(np.concatenate([f, b]))
        if mode == "thin":
            t = np.where(self.rg < 8.0)[0]
            both = np.intersect1d(f, t)
            return both if len(both) >= 60 else f
        raise ValueError(f"Unknown diff_pool mode: {mode}")

    def save(self, npz_path: Path | str) -> None:
        """Save corpus as compressed .npz along with a sidecar JSON metadata file."""
        npz_p = Path(npz_path)
        np.savez_compressed(
            npz_p,
            X=self.X,
            S=self.S,
            rg=self.rg,
            m_trig=self.m_trig,
            m_gate=self.m_gate,
            m_lat=self.m_lat,
            stress=self.stress,
            fag=self.fag,
            safe=self.safe,
        )

        with open(npz_p, "rb") as f:
            sha256 = hashlib.sha256(f.read()).hexdigest()

        meta = {
            "size": len(self.X),
            "rng_seed": self.rng_seed,
            "baseline_hash": self.baseline_hash,
            "sha256": sha256,
        }
        meta_p = npz_p.with_suffix(".json")
        with open(meta_p, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

    @classmethod
    def load(cls, npz_path: Path | str, verify_baseline_hash: str | None = None) -> "Corpus":
        """Load corpus from .npz and verify against sidecar JSON and expected baseline hash."""
        npz_p = Path(npz_path)
        meta_p = npz_p.with_suffix(".json")

        baseline_hash = None
        rng_seed = 777
        if meta_p.exists():
            with open(meta_p, "r", encoding="utf-8") as f:
                meta = json.load(f)
            baseline_hash = meta.get("baseline_hash")
            rng_seed = meta.get("rng_seed", 777)

            if (
                verify_baseline_hash is not None
                and baseline_hash is not None
                and baseline_hash != verify_baseline_hash
            ):
                raise ValueError(
                    f"Corpus baseline mismatch: corpus was built with baseline {baseline_hash}, "
                    f"but current baseline is {verify_baseline_hash}"
                )

        data = np.load(npz_p)
        return cls(
            X=data["X"],
            S=data["S"],
            rg=data["rg"],
            m_trig=data["m_trig"],
            m_gate=data["m_gate"],
            m_lat=data["m_lat"],
            stress=data["stress"],
            fag=data["fag"],
            safe=data["safe"],
            baseline_hash=baseline_hash,
            rng_seed=rng_seed,
        )


def verify_corpus_baseline_match(
    corpus: Corpus,
    *,
    corpus_path: Path,
    repo_root: Path,
    base_ref_label: str,
    base_ctrl_hash: str,
) -> None:
    """Ensure a loaded corpus matches the resolved base revision's AEB controller hash.

    Checks ``corpus.baseline_hash`` from the JSON sidecar when present, and also checks
    against ``refs/tags/baseline`` when using the default ``golden/corpus.npz`` without
    sidecar metadata. Raises ``ValueError`` with remediation instructions on mismatch.
    """
    if corpus.baseline_hash is not None:
        if corpus.baseline_hash != base_ctrl_hash:
            raise ValueError(
                f"Corpus baseline mismatch: corpus was built with baseline {corpus.baseline_hash}, "
                f"but --base {base_ref_label} resolves to controller hash {base_ctrl_hash}. "
                f"Build a matching corpus with `otagate corpus build --out {corpus_path}`."
            )
        return

    golden_corpus = (repo_root / "golden" / "corpus.npz").resolve()
    if corpus_path.resolve() == golden_corpus:
        res_base_tag = subprocess.run(
            ["git", "rev-parse", "--verify", "baseline^{commit}"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if res_base_tag.returncode == 0:
            res_ctrl = subprocess.run(
                [
                    "git",
                    "show",
                    "--end-of-options",
                    f"{res_base_tag.stdout.strip()}:firmware/aeb/controller.py",
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if res_ctrl.returncode == 0:
                ref_ctrl_hash = hashlib.sha256(res_ctrl.stdout.encode("utf-8")).hexdigest()
                if base_ctrl_hash != ref_ctrl_hash:
                    raise ValueError(
                        f"Configuration error: Corpus {corpus_path.name} matches baseline "
                        f"({ref_ctrl_hash[:12]}), but --base {base_ref_label} resolves to "
                        f"controller hash {base_ctrl_hash[:12]}. Build a matching corpus with "
                        "`otagate corpus build`."
                    )


def build_corpus(
    engine_baseline: Engine,
    n: int = 6000,
    rng_seed: int = 777,
    seed0: int = 5_000_000,
    baseline_hash: str | None = None,
) -> Corpus:
    """Build baseline regression corpus using uniform random draws over the 8D ODD with np.random.default_rng(rng_seed) and noise seeds seed0 + i identically to research/build_corpus.py."""
    rng = np.random.default_rng(rng_seed)
    X = LO + (HI - LO) * rng.random((n, 8))
    S = np.arange(n, dtype=np.int64) + seed0

    rg = np.zeros(n, dtype=np.float64)
    m_trig = np.zeros(n, dtype=np.float64)
    m_gate = np.zeros(n, dtype=np.float64)
    m_lat = np.zeros(n, dtype=np.float64)
    stress = np.zeros(n, dtype=np.float64)
    fag = np.zeros(n, dtype=np.float64)
    safe = np.zeros(n, dtype=np.float64)

    for i in range(n):
        x = X[i]
        seed = int(S[i])
        overlap = abs(x[5]) < 1.8

        # 1. Baseline run (role=0)
        g = engine_baseline.run_arr(x, seed, role=0)
        # res: min_gap, collided, impact, peak_decel, m_trig, m_gate, m_lat
        g_min_gap, g_collided, g_impact, g_peak = g[0], g[1], g[2], g[3]
        g_mtrig, g_mgate, g_mlat = g[4], g[5], g[6]

        if not overlap:
            r_g = 30.0
        else:
            r_g = g_min_gap if g_collided == 0 else -g_impact

        rg[i] = r_g
        m_trig[i] = g_mtrig
        m_gate[i] = g_mgate
        m_lat[i] = g_mlat
        stress[i] = 1.0 - (x[6] / 0.4 + x[7] / 0.3) / 2.0

        # 2. Coasting run (role=-1)
        c = engine_baseline.run_arr(x, seed, role=-1)
        c_min_gap, c_collided = c[0], c[1]

        safe_coast = (c_collided == 0) and (c_min_gap > 5.0 or not overlap)
        safe[i] = 1.0 if safe_coast else 0.0

        # fag: baseline peak decel if safe_coast else 0.0
        fag[i] = g_peak if safe_coast else 0.0

    return Corpus(
        X=X,
        S=S,
        rg=rg,
        m_trig=m_trig,
        m_gate=m_gate,
        m_lat=m_lat,
        stress=stress,
        fag=fag,
        safe=safe,
        baseline_hash=baseline_hash,
        rng_seed=rng_seed,
    )
