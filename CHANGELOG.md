# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Performance benchmark suite (`scripts/measure_performance.py`) and measured report (`docs/PERFORMANCE.md`).
- Container build (`Dockerfile`, `.dockerignore`) and local container verification (`scripts/docker_smoke.py`).
- Cross-platform demo launcher (`scripts/demo.py`) and bundled frontend wheel assets staged via `scripts/build_web.py` into `src/otagate/web_dist`.
- Full repository documentation (`docs/ARCHITECTURE.md`, `docs/DEMO_SCRIPT.md`, `CONTRIBUTING.md`) and fallback demonstration screenshots under `docs/assets/fallback/`.
- Shared `otagate.git_refs` utilities handling cold-clone `origin/release/*` refs, `baseline` tag diagnostics, stale-branch warnings, `-`/`..`/control-char ref sanitization, and shallow-clone refusal (exit `2`).
- `otagate doctor --fix` targeted cleanup of `.otagate_cache/engines` without deleting other workspace files.

### Changed
- Made heavy CLI imports (`scipy`, `sklearn`, `pandas`, `matplotlib`, `fastapi`, `uvicorn`) lazy across `cli.py`, `strategies/base.py`, `gate/evidence.py`, and package `__init__.py` modules; reduced `otagate --help` package import time from `5.12 s` to `4.5 ms` (`otagate.cli` `481 ms`) and improved warm `r00` gate median from `8.14 s` to `2.58 s`.
- Enforced clean working tree by default on `otagate gate` with explicit `--allow-dirty` escape hatch.
- Updated CI workflows (`.github/workflows/tests.yml`, `.github/workflows/ota-gate.yml`) and `scripts/run_ci_locally.py` to support full-depth PR merge checkouts (`fetch-depth: 0`), PR merge-commit replay provenance (`pr_base_sha`/`pr_head_sha`), and clone-valid `REPRODUCE.md` / PR comments.
- Surfaced `Cached result (computed earlier)` badge cleanly on repeated UI runs without presenting cached compute times as fresh runs; raised Playwright `webServer.timeout` to `120 s`.

## [0.1.0] - 2026-12-01

### Added
- Initial OTA-Gate prototype (`otagate` CLI, FastAPI REST/SSE API, and offline React/TypeScript SPA).
- AST-based controller diff mapper (`config/blocks.yaml`), directed safety impact graph (`config/impact_graph.yaml`), risk tier budgeting (`config/tiers.yaml`), and differential oracle (`config/oracle.yaml`).
- 6,000-scenario baseline corpus (`golden/corpus.npz`), 39 simulated firmware branches (`release/r00`..`r12`, `release/auto-101`..`126`) branched from `baseline`, Numba JIT simulation engine builder, counterexample shrinker, HTML/SVG evidence packs, and deterministic `otagate replay`.
- Full comparative experiment suite (`results/results.json`, `summary.csv`, `stream.json`, `sensitivity.json`) with frozen golden parity tests and Playwright E2E + axe-core accessibility tests.
