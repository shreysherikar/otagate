# OTA-Gate Known Limitations and Scope Boundaries

OTA-Gate is a research and engineering prototype for regression-gating autonomous emergency braking (AEB) firmware updates. The points below state what the system models, what it assumes, and what remains outside its scope.

## Simulator, Baseline, and Fault Model

- **Kinematics only (not CARLA):** Physics are modeled with a 25 Hz discrete longitudinal kinematic AEB plant (`ego_x`, `lead_x`, `v0`, `gap0`, deceleration delay, jerk limit, tire-road friction `mu`, sensor noise `sigma`, packet drop `p_drop`). Lateral geometry is represented solely by a scalar offset (`lat`).
- **Project-authored baseline and faults:** Both the baseline controller (`baseline:firmware/aeb/controller.py`) and the 39 simulated fault streams (`release/r00`–`release/r38`) are self-authored in this repository rather than field OEM binaries.
- **Single function:** Only longitudinal AEB is modeled and gated. Multi-feature vehicle interactions (ACC, LKA, torque blending) are not simulated.

## Risk Scoring, Oracles, and Coverage

- **Placeholder weights and thresholds:** Safety impact graph distances, requirement criticality weights, and Tier 0/1/2 budgets (`20` / `100` / `500` runs) are engineering placeholders and are not calibrated from empirical fleet defect history.
- **Differential oracle blindness:** The differential oracle compares candidate runs against the baseline on `REQ-AEB-01` (collision mitigation) and `REQ-AEB-02` (avoiding false activations). Any defect already present identically in the baseline will not be flagged as a regression.
- **Diff sets budget, not scenario choice:** As shown in the wrong-diff control experiment, the AST impact mapping controls the test tier budget rather than choosing per-block test scenarios; scenario selection relies on baseline near-miss replays, false-activation probes, and fresh domain samples.
- **Surrogate search:** Gaussian-process surrogate search did not outperform near-miss replay + random sampling within the fixed 500-run evaluation budget and is omitted from the production gate loop.
- **Thinner `REQ-AEB-02` and unmeasured MC/DC:** Operating-domain coverage for false activation (`REQ-AEB-02`) is thinner than collision mitigation (`REQ-AEB-01`). Structural MC/DC coverage of controller branches is reported explicitly as `not measured`.
- **Verdict meaning:** A `GO` verdict means strictly *"no regression found within this budget"* and never constitutes proof of the absence of defects.

## Out-of-Scope Fault Classes & Security Boundary

- **Out-of-scope defects:** Hardware timing/WCET violations, memory corruption, RTOS concurrency races, camera/radar/lidar perception pipelines, and cybersecurity attacks are out of scope.
- **Code execution boundary:** Evaluating a release compiles and executes Python/Numba controller code loaded from git commits. OTA-Gate must not be exposed to untrusted external inputs; the API only accepts validated local repository refs and rejects arbitrary paths or uploaded code.
