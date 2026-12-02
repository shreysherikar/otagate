# OTA-Gate Measured Performance Report

Measured with `scripts/measure_performance.py` without tuning thresholds, budgets, or engine code.

## Test Machine

- **CPU:** 11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz (8 logical CPUs)
- **RAM:** 15.7 GiB
- **OS:** Windows-11-10.0.26300-SP0
- **Python:** 3.14.7
- **Node:** v25.9.0
- **Numba:** 0.68.1
- **Repetitions per benchmark:** `5`

## Benchmark Results

| Workload | Goal | Min | Median | Max | Unit | Status |
|---|---|---|---|---|---|---|
| r00 gate (cold cache) | < 10 s | 6.94 | 7.13 | 8.74 | s | PASS |
| r00 gate (warm cache) | < 5 s | 3.06 | 3.36 | 3.60 | s | PASS |
| r11 gate warm (stops run 39) | < 10 s | 4.40 | 4.58 | 4.84 | s | PASS |
| r11 gate --full (500 runs) | < 60 s | 5.98 | 6.02 | 6.13 | s | PASS |
| API first byte (/api/health) | < 200 ms | 2.4 | 2.7 | 16.4 | ms | PASS |
| UI load (Playwright /) | < 2 s | 0.41 | 0.52 | 10.94 | s | PASS |

All measured medians met their configured performance goals.

## Container Startup & Build Smoke Benchmark

Measured with `scripts/docker_smoke.py` on Docker Engine `29.9.2` (`python:3.12-slim` + `node:22-slim` multi-stage runtime as non-root user `otagate`, `uid=999`):

- **Image size:** `1,391,588,686` bytes (`1,327.1 MiB`)
- **Warm container `/api/health` startup:** `6.84 s` (`/` UI served `200 OK`, `otagate doctor` PASS, `r11` exit `1` at run `39`, `r00` exit `0` at run `20`)

## CLI Startup & Lazy-Import Architecture

Lazy-loading heavy analytical and server dependencies (`scipy`, `sklearn`, `pandas`, `matplotlib`, `fastapi`, `uvicorn`) ensures CLI commands import only what they execute:

1. `src/otagate/cli.py` defers importing `uvicorn`, `yaml`, `Corpus`, `ControllerASTMapper`, `Gate`, `experiments.*`, `risk.*`, `service.*`, and `sim.*` inside each subcommand, and uses `importlib.metadata.version` inside `otagate doctor`.
2. `src/otagate/strategies/base.py` imports `scipy.stats.qmc` inside `SearchStrategy.__init__` and `sklearn.gaussian_process` inside `SearchStrategy._refill_queue`.
3. `src/otagate/gate/evidence.py` imports `matplotlib` inside `generate_trace_plot_svg()`, so `GO` runs without plots skip plotting overhead.
4. Package `__init__.py` modules expose lightweight exports cleanly while CLI subcommands keep heavy analytics and server stacks deferred.
5. `playwright.config.ts` raises `webServer.timeout` to `120_000` (120 s) to accommodate cold Numba / FastAPI startup during browser test suites.
