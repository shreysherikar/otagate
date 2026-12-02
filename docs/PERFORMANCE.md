# OTA-Gate Measured Performance Report

Measured with `scripts/measure_performance.py` without tuning thresholds, budgets, or engine code.

## Test Machine

- **CPU:** 11th Gen Intel(R) Core(TM) i5-1145G7 @ 2.60GHz (8 logical CPUs)
- **RAM:** 15.7 GiB
- **OS:** Windows-11-10.0.26300-SP0
- **Python:** 3.14.7
- **Numba:** 0.68.1
- **Repetitions per benchmark:** `5`

## Benchmark Results

| Workload | Goal | Min | Median | Max | Unit | Status |
|---|---|---|---|---|---|---|
| r00 gate (cold cache) | < 10 s | 11.02 | 11.66 | 12.33 | s | **MISSED** |
| r00 gate (warm cache) | < 5 s | 6.65 | 8.14 | 8.52 | s | **MISSED** |
| r11 gate warm (stops run 39) | < 10 s | 7.19 | 7.62 | 8.50 | s | PASS |
| r11 gate --full (500 runs) | < 60 s | 8.60 | 9.91 | 12.32 | s | PASS |
| API first byte (/api/health) | < 200 ms | 3.6 | 12.7 | 27.8 | ms | PASS |
| UI load (Playwright /) | < 2 s | 0.50 | 1.01 | 10.87 | s | PASS |

## Missed Goal Profiles (`cProfile` Top 15 by Cumulative Time)

### r00 gate (cold cache) (median 11.66 s vs goal < 10 s)

```text
7391793 function calls (7125292 primitive calls) in 9.078 seconds

   Ordered by: cumulative time
   List reduced from 3451 to 15 due to restriction <15>

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
       43    0.000    0.000    9.086    0.211 engine.py:108(run)
       43    0.002    0.000    9.086    0.211 engine.py:158(_run_pipeline)
       60    0.002    0.000    8.286    0.138 build.py:30(run)
        2    0.000    0.000    8.283    4.142 dispatcher.py:342(_compile_for_args)
    200/2    0.005    0.000    8.266    4.133 dispatcher.py:873(compile)
 1580/310    0.007    0.000    7.798    0.025 compiler_lock.py:32(_acquire_compile_lock)
     42/2    0.000    0.000    7.762    3.881 dispatcher.py:79(compile)
     42/2    0.000    0.000    7.762    3.881 dispatcher.py:86(_compile_cached)
     42/2    0.002    0.000    7.762    3.881 dispatcher.py:101(_compile_core)
     42/2    0.000    0.000    7.761    3.880 compiler.py:713(compile_extra)
     44/2    0.000    0.000    7.759    3.879 compiler.py:433(compile_extra)
     44/2    0.000    0.000    7.748    3.874 compiler.py:500(_compile_bytecode)
     44/2    0.001    0.000    7.748    3.874 compiler.py:456(_compile_core)
     44/2    0.006    0.000    7.747    3.873 compiler_machinery.py:342(run)
  1188/54    0.045    0.000    7.744    0.143 compiler_machinery.py:267(_runPass)
```

### r00 gate (warm cache) (median 8.14 s vs goal < 5 s)

```text
58891 function calls (56937 primitive calls) in 0.662 seconds

   Ordered by: cumulative time
   List reduced from 426 to 15 due to restriction <15>

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
       43    0.000    0.000    0.662    0.015 engine.py:108(run)
       43    0.002    0.000    0.662    0.015 engine.py:158(_run_pipeline)
       11    0.000    0.000    0.590    0.054 subprocess.py:513(run)
       11    0.000    0.000    0.551    0.050 subprocess.py:1177(communicate)
       11    0.000    0.000    0.547    0.050 subprocess.py:1622(_communicate)
       22    0.000    0.000    0.546    0.025 threading.py:1097(join)
       22    0.006    0.000    0.545    0.025 {method 'join' of '_thread._ThreadHandle' objects}
    22/11    0.000    0.000    0.539    0.049 threading.py:1030(_bootstrap)
    22/11    0.010    0.000    0.539    0.049 threading.py:1065(_bootstrap_inner)
    22/11    0.000    0.000    0.534    0.049 {method 'run' of '_contextvars.Context' objects}
    22/11    0.001    0.000    0.534    0.049 threading.py:1013(run)
    22/11    0.000    0.000    0.532    0.048 subprocess.py:1613(_readerthread)
    66/58    0.001    0.000    0.362    0.006 {method 'close' of '_io.TextIOWrapper' objects}
        6    0.000    0.000    0.342    0.057 engine.py:59(_get_git_content)
    30/19    0.523    0.017    0.169    0.009 {method 'read' of '_io.TextIOWrapper' objects}
```
