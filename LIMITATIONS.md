# OTA-Gate Known Limitations and Scope Boundaries

OTA-Gate is a research and engineering prototype for regression-gating autonomous emergency braking (AEB) firmware updates. The points below state what the system models, what it assumes, and what remains outside its scope.

## Simulator, Baseline, and Fault Model

- **Kinematics only (not CARLA):** Physics are integrated with a discrete longitudinal kinematic AEB plant at fixed step `dt = 0.02 s` (`50 Hz`) over `nsteps = 600` steps (`12.0 s`), with radar sensor updates every 2nd step (`25 Hz`, `k % 2 == 0`), actuator transport delay `DELAY_STEPS = 7` (`0.14 s`), and jerk limit `JERK = 40.0 m/s^3` (`v0`, `gap0`, `vl_frac`, `a_lead`, `mu`, `sigma`, `p_drop`). Lateral geometry is represented solely by a scalar offset `lat` (physical overlap `abs(lat) < 1.8 m`; controller threshold `LAT_TH = 1.5 m`).
- **Project-authored baseline and faults:** Both `baseline:firmware/aeb/controller.py` and the 39 simulated `release/*` branches — `release/r00` (refactor control), 12 hand-authored faults (`release/r01` to `release/r12`), and 26 automatically generated faults (`release/auto-101` to `release/auto-126`), totaling 38 fault-injected releases — are self-authored in this repository rather than production OEM binaries.
- **Single function:** Only longitudinal AEB (`firmware/aeb/controller.py`) is modeled and gated. Multi-feature vehicle interactions (ACC, LKA, torque blending) are not simulated.

## Risk Scoring, Oracles, Corpus Guard, and Coverage

- **Placeholder weights and thresholds:** Safety impact graph distances, requirement criticality weights (`REQ-AEB-01` criticality `5`, `REQ-AEB-02` criticality `4`), and Tier 0/1/2 budgets (`20` / `100` / `500` runs) are engineering placeholders and are not calibrated from empirical fleet defect history.
- **Corpus baseline-controller lock (exit code 3):** Both `otagate gate` and `otagate corpus verify` verify that the `--base` revision's `firmware/aeb/controller.py` equals the baseline controller the loaded corpus was built from (including `baseline:firmware/aeb/controller.py` when using the default `golden/corpus.npz`). If they differ, the CLI fails with a configuration error and exits with code `3`, requiring `otagate corpus build`.
- **Differential oracle blindness:** The differential oracle compares candidate runs against the baseline on `REQ-AEB-01` (`impact_tolerance = 1.0 m/s`) and `REQ-AEB-02` (`peak_decel_threshold = 2.0 m/s^2`, `safe_coast_min_gap = 5.0 m`). Any defect already present identically in the baseline will not be flagged as a regression.
- **Diff sets budget, not scenario choice:** As shown in the wrong-diff control experiment (`results/summary.csv`: e.g. at `N = 100`, `ours` `0.9604` vs `ours_wrongdiff` `0.9562` on `hand_all`, and `0.9827` vs `0.9837` on `auto_all`), the AST impact mapping controls the test tier budget rather than choosing per-block test scenarios; scenario selection relies on baseline near-miss replays, false-activation probes, and fresh domain samples.
- **Surrogate search budget and parity with random sampling:** In the benchmark experiments (`results/summary.csv`, `results/results.json`), Gaussian-process surrogate search (`search`) was evaluated under a `150`-run budget (20 initial Sobol points plus GP refills up to `150` runs, vs `500` runs for the other sampling methods) and performed about the same as random sampling up to `N = 150` (`hand_all`: `0.7854` vs `0.7938`; `hand_rare`: `0.3750` vs `0.3813`; `auto_all`: `0.8231` vs `0.8462`; `auto_rare`: `0.4107` vs `0.4464`), after which `random` continued improving out to `N = 500` (`0.9354`, `0.8063`, `0.9635`, `0.8643`). Surrogate search is therefore omitted from the production gate loop.
- **Thinner `REQ-AEB-02` and unmeasured MC/DC:** Operating-domain coverage (`576` grid cells) checks false activation (`REQ-AEB-02`) less densely than collision mitigation (`REQ-AEB-01`) (each 10-run schedule block uses `7` near-miss replays vs `2` false-activation probes). Structural MC/DC coverage of controller branches is reported explicitly as `not measured`.
- **Verdict meaning:** A `GO` verdict means strictly *"no regression found within this budget"* and never constitutes proof of the absence of defects.

## Out-of-Scope Fault Classes & Security Boundary

- **Out-of-scope defects:** Hardware timing/WCET violations, memory corruption, RTOS concurrency races, camera/radar/lidar perception pipelines, and cybersecurity attacks are out of scope.
- **Code execution boundary:** Evaluating a release compiles and executes Python/Numba controller code loaded from git commits. OTA-Gate must not be exposed to untrusted external inputs; the API only accepts validated local repository refs and rejects arbitrary paths or uploaded code.
