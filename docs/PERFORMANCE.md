# OTA-Gate Measured Performance Report

Measured with `scripts/measure_performance.py` without tuning thresholds, budgets, or engine code.

## Test Machine

- **CPU:** 11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz (8 logical CPUs)
- **RAM:** 15.7 GiB
- **OS:** Windows-11-10.0.26300-SP0
- **Python:** 3.14.7
- **Numba:** 0.68.1
- **Repetitions per benchmark:** `5`

## Benchmark Results (After Lazy Imports)

| Workload | Goal | Min | Median | Max | Unit | Status |
|---|---|---|---|---|---|---|
| r00 gate (cold cache) | < 10 s | 5.25 | 6.07 | 12.76 | s | PASS |
| r00 gate (warm cache) | < 5 s | 2.27 | 2.58 | 2.87 | s | PASS |
| r11 gate warm (stops run 39) | < 10 s | 3.47 | 3.76 | 4.27 | s | PASS |
| r11 gate --full (500 runs) | < 60 s | 4.32 | 4.36 | 4.96 | s | PASS |
| API first byte (/api/health) | < 200 ms | 2.0 | 2.5 | 17.3 | ms | PASS |
| UI load (Playwright /) | < 2 s | 0.26 | 0.28 | 8.92 | s | PASS |

All measured medians met their configured performance goals.

## Before vs After Benchmark Comparison

Lazy-loading heavy analytical and server dependencies (`scipy`, `sklearn`, `pandas`, `matplotlib`, `fastapi`, `uvicorn`) so CLI subcommands import only what they execute:

| Workload | Goal | Before Median (Status) | After Median (Status) | Speedup |
|---|---|---|---|---|
| r00 gate (cold cache) | < 10 s | 11.66 s (**MISSED**) | 6.07 s (PASS) | 1.92x |
| r00 gate (warm cache) | < 5 s | 8.14 s (**MISSED**) | 2.58 s (PASS) | 3.16x |
| r11 gate warm (stops run 39) | < 10 s | 7.62 s (PASS) | 3.76 s (PASS) | 2.03x |
| r11 gate --full (500 runs) | < 60 s | 9.91 s (PASS) | 4.36 s (PASS) | 2.27x |
| API first byte (/api/health) | < 200 ms | 12.7 ms (PASS) | 2.5 ms (PASS) | 5.1x |
| UI load (Playwright /) | < 2 s | 1.01 s (PASS) | 0.28 s (PASS) | 3.6x |

## CLI Startup & `python -X importtime` Profiles (Before vs After)

### Top-Level Package Cumulative Time & Wall Summary

| Command | Before `otagate` Import | After `otagate` Import | After Wall Time | Notes |
|---|---|---|---|---|
| `otagate --help` | 5122.1 ms | 4.5 ms | 0.68 s | `otagate.cli` importtime median: 481 ms (Typer only) |
| `otagate doctor` | 5456.8 ms | 6.1 ms | 2.77 s | Uses `importlib.metadata` for dependency versions |
| `otagate gate` (`r00`, warm) | 4812.4 ms | 7.2 ms | 2.58 s median (5-run) | Skips `sklearn`, `pandas`, `matplotlib`, `uvicorn` |

### Top 10 Slowest Top-Level Imports (Before Lazy Loading)

Measured via `python -X importtime -m otagate.cli ...`:

| Rank | `otagate --help` | `otagate doctor` | `otagate gate` (`r00`, warm) |
|---|---|---|---|
| 1 | `scipy` (2428.1 ms) | `scipy` (2644.9 ms) | `scipy` (2832.3 ms) |
| 2 | `sklearn` (1644.6 ms) | `numba` (1801.4 ms) | `sklearn` (981.2 ms) |
| 3 | `matplotlib` (1162.6 ms) | `sklearn` (1785.3 ms) | `pandas` (972.6 ms) |
| 4 | `pandas` (1003.6 ms) | `matplotlib` (1539.9 ms) | `numba` (713.5 ms) |
| 5 | `typer` (473.7 ms) | `fastapi` (1360.3 ms) | `matplotlib` (416.7 ms) |
| 6 | `rich` (425.7 ms) | `pandas` (981.0 ms) | `uvicorn` (330.9 ms) |
| 7 | `markdown_it` (324.8 ms) | `narwhals` (506.3 ms) | `joblib` (231.2 ms) |
| 8 | `narwhals` (323.3 ms) | `coverage` (323.5 ms) | `numpy` (228.3 ms) |
| 9 | `uvicorn` (259.3 ms) | `pydantic` (265.2 ms) | `coverage` (222.3 ms) |
| 10 | `pydantic` (253.7 ms) | `rich` (254.0 ms) | `narwhals` (204.3 ms) |

### Top 10 Slowest Top-Level Imports (After Lazy Loading)

| Rank | `otagate --help` | `otagate doctor` | `otagate gate` (`r00`, warm) |
|---|---|---|---|
| 1 | `markdown_it` (216.9 ms) | `numba` (1092.6 ms) | `numba` (1160.2 ms) |
| 2 | `typer` (192.9 ms) | `numpy` (266.2 ms) | `numpy` (229.5 ms) |
| 3 | `zipfile` (56.2 ms) | `coverage` (203.0 ms) | `pydantic` (229.3 ms) |
| 4 | `inspect` (45.6 ms) | `typer` (165.0 ms) | `coverage` (196.4 ms) |
| 5 | `shutil` (36.9 ms) | `pydantic` (78.6 ms) | `typer` (195.9 ms) |
| 6 | `traceback` (34.5 ms) | `scipy` (58.5 ms, numba probe) | `pydantic_core` (100.6 ms) |
| 7 | `site` (30.1 ms) | `yaml` (54.3 ms) | `scipy` (58.3 ms, numba probe) |
| 8 | `subprocess` (27.8 ms) | `zipfile` (47.6 ms) | `zipfile` (56.4 ms) |
| 9 | `pathlib` (25.3 ms) | `inspect` (41.9 ms) | `yaml` (52.8 ms) |
| 10 | `re` (23.9 ms) | `pydantic_core` (41.0 ms) | `inspect` (44.7 ms) |

## Optimization Notes

1. `src/otagate/cli.py` defers importing `uvicorn`, `yaml`, `Corpus`, `ControllerASTMapper`, `Gate`, `experiments.*`, `risk.*`, `service.*`, and `sim.*` inside each subcommand, and uses `importlib.metadata.version` inside `otagate doctor`.
2. `src/otagate/strategies/base.py` imports `scipy.stats.qmc` inside `SearchStrategy.__init__` and `sklearn.gaussian_process` inside `SearchStrategy._refill_queue`.
3. `src/otagate/gate/evidence.py` imports `matplotlib` inside `generate_trace_plot_svg()`, so `GO` runs without plots skip plotting overhead.
4. `src/otagate/gate/__init__.py`, `src/otagate/experiments/__init__.py`, and `src/otagate/strategies/__init__.py` resolve package-level exports lazily via PEP 562 `__getattr__`.
5. `playwright.config.ts` raises `webServer.timeout` to `120_000` (120 s) to accommodate cold Numba / FastAPI startup during browser test suites.
