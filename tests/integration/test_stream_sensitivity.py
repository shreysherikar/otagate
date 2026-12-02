"""Integration tests reproducing stream and corpus-size sensitivity results."""

import json
import subprocess
from pathlib import Path

import pytest

from otagate.experiments.sensitivity import run_sensitivity_study
from otagate.experiments.stream import budget, run_stream_simulation, score
from otagate.sim.build import build_engine

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS_JSON_PATH = REPO_ROOT / "results" / "results.json"
SAVED_STREAM_PATH = REPO_ROOT / "results" / "stream.json"
SAVED_SENSITIVITY_PATH = REPO_ROOT / "results" / "sensitivity.json"
AUTOMUT_PATH = REPO_ROOT / "golden" / "automut_screen.json"
CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


def test_stream_full_reproduction_matches_saved(tmp_path: Path) -> None:
    """Regenerate the complete 2,000-trial stream simulation and verify exact match to results/stream.json.

    Covered: full ``run_stream_simulation`` (all 2,000 draws, ``rng_seed=11``, all 5 policies),
    plus ``score`` and ``budget`` tier assignments across all blocks in ``stream.py``.
    """
    with open(RESULTS_JSON_PATH, encoding="utf-8") as f:
        results = json.load(f)
    with open(SAVED_STREAM_PATH, encoding="utf-8") as f:
        saved = json.load(f)

    assert score("ttc_trigger") == 9.0 and budget("ttc_trigger") == 500
    assert score("brake_actuation") == 5.0 and budget("brake_actuation") == 100
    assert score("sensor_filter") == 4.5 and budget("sensor_filter") == 100

    out_path = tmp_path / "stream.json"
    regen = run_stream_simulation(
        results,
        automut_path=AUTOMUT_PATH,
        rng_seed=11,
        n_iter=2000,
        output_file=out_path,
    )
    assert out_path.is_file()
    assert regen == saved
    assert json.loads(out_path.read_text(encoding="utf-8")) == saved


def test_sensitivity_subset_reproduction_matches_saved(tmp_path: Path) -> None:
    """Regenerate the ``size=300, corpus_0`` cell across all 38 faults x 10 seeds and compare to saved.

    Covered here (fast CI subset): ``build_corpus(n=300, rng_seed=0)``, full ``run_sensitivity_study``
    execution path (all 38 faults, 10 seeds, N=50/100 metric aggregation, JSON output), and exact
    parity with ``results/sensitivity.json["details"]["300"]["corpus_0"]``.

    Not covered here (covered by ``@pytest.mark.slow``): larger corpora ``(600, 1000, 1500, 6000)``
    and multi-corpus aggregation across ``corpus_0``..``corpus_4``.
    """
    with open(SAVED_SENSITIVITY_PATH, encoding="utf-8") as f:
        saved = json.load(f)

    base_src = subprocess.check_output(
        ["git", "show", "baseline:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    engine_base = build_engine(base_src, CACHE_DIR)
    out_path = tmp_path / "sensitivity_subset.json"
    subset = run_sensitivity_study(
        repo_root=REPO_ROOT,
        cache_dir=CACHE_DIR,
        engine_baseline=engine_base,
        automut_path=AUTOMUT_PATH,
        sizes=(300,),
        n_corpora=1,
        n_seeds=10,
        output_file=out_path,
    )

    assert out_path.is_file()
    assert subset["details"]["300"]["corpus_0"] == saved["details"]["300"]["corpus_0"]
    assert (
        subset["summary"]["300"]["50"]["all_faults_mean"]
        == (saved["details"]["300"]["corpus_0"]["50"]["all_faults"])
    )
    assert (
        subset["summary"]["300"]["100"]["rare_faults_mean"]
        == (saved["details"]["300"]["corpus_0"]["100"]["rare_faults"])
    )


@pytest.mark.slow
def test_sensitivity_full_regeneration_matches_saved(tmp_path: Path) -> None:
    """Full regeneration of results/sensitivity.json across all 5 sizes x 5 corpora x 38 faults x 10 seeds.

    Excluded from default fast runs via ``-m 'not slow'`` in pyproject.toml; run explicitly with:
    ``pytest -q -m slow tests/integration/test_stream_sensitivity.py``.
    """
    with open(SAVED_SENSITIVITY_PATH, encoding="utf-8") as f:
        saved = json.load(f)

    base_src = subprocess.check_output(
        ["git", "show", "baseline:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    engine_base = build_engine(base_src, CACHE_DIR)
    out_path = tmp_path / "sensitivity_full.json"
    full = run_sensitivity_study(
        repo_root=REPO_ROOT,
        cache_dir=CACHE_DIR,
        engine_baseline=engine_base,
        automut_path=AUTOMUT_PATH,
        sizes=(300, 600, 1000, 1500, 6000),
        n_corpora=5,
        n_seeds=10,
        output_file=out_path,
    )
    assert full == saved
