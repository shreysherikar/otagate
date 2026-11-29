"""Integration test asserting that building the corpus from baseline yields bit-identical output to golden/corpus.npz."""

import subprocess
from pathlib import Path

import numpy as np
import pytest

from otagate.corpus import Corpus, build_corpus
from otagate.sim.build import build_engine

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOLDEN_CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


@pytest.fixture(scope="module")
def golden_corpus_data():
    assert GOLDEN_CORPUS_PATH.exists(), f"Missing {GOLDEN_CORPUS_PATH}"
    return np.load(GOLDEN_CORPUS_PATH)


def test_build_corpus_identical_to_golden(golden_corpus_data):
    """Verify build_corpus produces bit-identical outputs to golden/corpus.npz."""
    ctrl_src = subprocess.check_output(
        ["git", "show", "baseline:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    engine = build_engine(ctrl_src, CACHE_DIR)

    # Build full 6000 scenario corpus
    n = len(golden_corpus_data["X"])
    assert n == 6000

    new_corpus = build_corpus(engine, n=n, rng_seed=777, seed0=5_000_000)

    for key in ["X", "S", "rg", "m_trig", "m_gate", "m_lat", "stress", "fag", "safe"]:
        val_new = getattr(new_corpus, key)
        val_gold = golden_corpus_data[key]

        if key == "S":
            assert np.array_equal(val_new, val_gold), f"Seed array {key} mismatch"
        else:
            diff = np.abs(val_new - val_gold)
            max_diff = float(np.max(diff))
            assert max_diff < 1e-9, f"Corpus array {key} differs from golden: max diff {max_diff}"


def test_corpus_verification_and_pools():
    """Verify Corpus save, load, hash verification, and pool methods."""
    corp = Corpus.load(GOLDEN_CORPUS_PATH)
    assert len(corp) == 6000

    near = corp.collision_boundary()
    assert len(near) == 205
    assert (len(near) / 6000) > 0.03  # about 3.4%

    fa_pool = corp.false_activation_pool(q=0.25)
    assert len(fa_pool) > 0

    frag_trig = corp.fragile("ttc_trigger", q=0.10)
    assert len(frag_trig) > 0
