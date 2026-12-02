# OTA-Gate Architecture

OTA-Gate is a diff-driven safety regression gate for autonomous emergency braking (`AEB`) firmware updates. It analyzes committed git revisions, maps AST-level controller changes to safety requirements, allocates an execution budget, runs baseline/candidate/coast simulations against a frozen scenario corpus, and emits self-contained evidence packs for independent deterministic replay.

## Module Layout

### Python Backend (`src/otagate/`)

| Module / Package | Responsibility |
|---|---|
| `src/otagate/cli.py` | Typer CLI (`gate`, `diff`, `replay`, `doctor`, `serve`, `corpus`, `experiment`, `releases`); defers analytical/server imports to command runtime |
| `src/otagate/git_refs.py` | Shared git reference validation, local and `origin/<ref>` resolution, release listing, shallow-clone check, and stale-branch check |
| `src/otagate/diff/gitdiff.py` | Extracts changed files and unified diffs between two git revisions (`--end-of-options`) |
| `src/otagate/diff/astmap.py` | Parses Python firmware AST line ranges, ignores comment/whitespace-only edits, maps touched definitions/constants via `config/blocks.yaml`, escalates unmapped edits |
| `src/otagate/risk/graph.py` | Loads directed block-to-requirement-to-hazard graph (`config/impact_graph.yaml`) and computes shortest path distances (`BFS`) |
| `src/otagate/risk/score.py` | Validates and loads tier thresholds (`min_score`, `max_score`, `budget`, `unmapped_tier`) from `config/tiers.yaml`, computes criticality-weighted scores, and forces `unmapped_tier` when `unmapped=True` |
| `src/otagate/corpus/corpus.py` | Builds, loads, and validates the 6,000-scenario baseline `.npz` corpus with shared baseline-controller SHA-256 verification and near-miss / false-activation pools |
| `src/otagate/sim/scenario.py` | `Scenario` (8D ODD vector), `RunResult` (7 metrics), and `Judgement` dataclasses |
| `src/otagate/sim/engine_template.py` | Longitudinal 50 Hz kinematic plant + 25 Hz noisy radar template compiled with Numba `@njit(cache=True)` |
| `src/otagate/sim/build.py` | Combines candidate `firmware/aeb/controller.py` with `ENGINE_TEMPLATE_CODE` into a SHA-256-keyed cached module wrapped by `Engine` |
| `src/otagate/sim/trace.py` | Records tick-by-tick trajectory arrays for counterexample inspection and plotting |
| `src/otagate/sim/oracle.py` | Differential oracle (`OracleConfig`) checking `REQ-AEB-01` (collision mitigation) and `REQ-AEB-02` (no false activation) |
| `src/otagate/strategies/base.py`, `catalogue.py` | Selection strategies (`OursStrategy` schedule `7` near-miss / `2` false-activation probe / `1` fresh reach-filtered draw per `10` runs, plus benchmark baselines `RandomStrategy`, `BoundaryStrategy`, `SuiteStrategy`, `SearchStrategy`) |
| `src/otagate/gate/config.py` | Paths to YAML configs, `.otagate_cache/engines`, and `evidence/` |
| `src/otagate/gate/coverage.py` | Tracks scenario counts, requirement checks, behavioural divergences, and 576 operating-domain grid cells (`MC/DC: not measured`) |
| `src/otagate/gate/shrink.py` | Binary-search counterexample minimizer along continuous ODD axes toward benign margin |
| `src/otagate/gate/evidence.py` | Writes self-contained evidence packs, SVG kinematics plots (`matplotlib`, loaded lazily on failures), `REPRODUCE.md`, and `report.html` |
| `src/otagate/gate/replay.py` | Rebuilds baseline/candidate engines from stored SHAs (or `git merge-tree` CI PR fallback) and verifies numerical trace parity |
| `src/otagate/gate/engine.py` | Orchestrates the gate pipeline (`Gate.run`), yields structured `GateEvent` records, handles early stop on `NO-GO` unless `--full` is set |
| `src/otagate/experiments/` | Experiment harness (`runner.py`), bootstrap tables (`analysis.py`), `100`-release stream sim (`stream.py`), corpus sensitivity (`sensitivity.py`), live lockstep race (`race.py`), coverage breakdown (`coverage.py`) |
| `src/otagate/service/schemas.py` | Pydantic event models (`GateEvent` union) and REST/SSE request/response schemas |
| `src/otagate/service/api.py` | FastAPI server (`create_app`), bounded `RunManager` worker pool & baseline-corpus guard, SSE streaming (`/api/gate/runs/{id}/events`), static UI asset delivery (`web/dist` or `otagate/web_dist`), evidence/replay/proof/status endpoints |

### Configuration, Firmware, and Frontend

- `config/blocks.yaml`: Architectural block map (`ttc_trigger`, `brake_actuation`, `sensor_filter`, `lateral_gate`, `speed_gate`, `track_mgmt`) and `non_safety_globs`.
- `config/impact_graph.yaml`: Requirements (`REQ-AEB-01` criticality `5`, `REQ-AEB-02` criticality `4`), hazards (`H1`, `H2`), and directed edges.
- `config/tiers.yaml`: Score bounds (`< 3.0` -> Tier `0`, `20` runs; `3.0..7.0` -> Tier `1`, `100` runs; `>= 7.0` -> Tier `2`, `500` runs; `unmapped_tier: 2`).
- `config/oracle.yaml`: Oracle tolerances (`impact_tolerance: 1.0`, `lateral_overlap_threshold: 1.8`, `peak_decel_threshold: 2.0`, `safe_coast_min_gap: 5.0`).
- `firmware/aeb/controller.py` & `firmware/hmi/strings.py`: Baseline AEB control logic and non-safety HMI display strings.
- `web/src/`: Offline React/TypeScript SPA (`Gate`, `Proof`, `Pipeline`, `Status and limits` views), zero external network requests.

## Pipeline Data Flow

```text
git diff (base_sha -> head_sha)
   │
   ▼ [otagate.diff.gitdiff + astmap]
changed blocks + patch (comments/HMI ignored; unmapped safety edits escalated)
   │
   ▼ [otagate.risk.graph + score]
sum(criticality / distance) -> Tier 0 (20) / Tier 1 (100) / Tier 2 (500)
   │
   ▼ [otagate.sim.build]
Numba @njit(cache=True) compiled Engine(baseline) & Engine(candidate)
   │
   ▼ [otagate.strategies.OursStrategy + otagate.corpus.Corpus]
per 10-run block: 7 near-miss replays + 2 false-activation probes + 1 fresh reach-filtered draw
   │  for each scenario: simulate role=0 (baseline, candidate) & role=-1 (coast)
   ▼ [otagate.sim.oracle.judge]
REQ-AEB-01 / REQ-AEB-02 violation?
   ├── Yes ──▶ record counterexample, shrink ODD bounds, record trace, stop (unless --full) ──▶ NO-GO (exit 1)
   └── No  ──▶ continue to budget ───────────────────────────────────────────────────────────▶ GO    (exit 0)
   │
   ▼ [otagate.gate.evidence.write_evidence_pack]
verdict.json, provenance.json, impact.json, runs.jsonl, counterexamples/<n>/, REPRODUCE.md, report.html
```

Both CLI (`otagate gate`) and REST/SSE (`POST /api/gate/runs` + `GET /api/gate/runs/{id}/events`) enforce committed local/remote-tracking git refs only and reject arbitrary code uploads or unvalidated refs.

## Streaming Event Schema (`GateEvent`)

Every event in `src/otagate/service/schemas.py` inherits from `BaseEvent` (`type`, `ts` UTC ISO-8601, `gate_run_id`):

| `type` | Emitted When | Key Payload Fields |
|---|---|---|
| `gate_started` | Run begins | `base`, `head`, `base_sha`, `head_sha`, `seed`, `budget_override` |
| `stage` | Boundary of each pipeline stage (note `oracle` checks run inline per scenario inside `simulate`, with `oracle` `started`/`done` markers emitted after the loop completes) | `name` (`diff` \| `impact` \| `risk` \| `select` \| `simulate` \| `oracle` \| `verdict`), `status` (`started` \| `done`) |
| `diff` | Git diff and AST mapping finish | `files` (`[{path, added, removed, blocks_touched}]`), `patch` (capped at `200 KiB`), `truncated` |
| `impact` | Impact graph traversal finishes | `blocks`, `reachable_requirements` (`[{id, distance, criticality}]`), `graph_subset` |
| `risk` | Risk calculation finishes | `score`, `terms` (`[{requirement, criticality, distance, via_block, contribution}]`), `tier`, `budget` |
| `run` | Each scenario finishes simulation & oracle | `index`, `source` (`near_miss` \| `false_activation_probe` \| `fresh`), `scenario`, `seed`, `baseline`, `candidate`, `coast`, `req01`, `req02`, `violated` |
| `coverage` | Periodic progress and completion | `coverage` (`runs`, `near_miss_replays`, `false_activation_probes`, `fresh_samples`, `behaviour_differed_from_baseline`, `req01_checked`, `req02_checked`, `operating_domain_cells`, `mc_dc`) |
| `verdict` | Gate concludes and evidence is written | `verdict` (`GO` \| `NO-GO`), `runs`, `first_failure_run`, `evidence_dir` |

## Evidence Pack Directory Layout

Evidence packs are created at `evidence/<head_sha[:8]>-<gate_run_id>/` (or `--evidence-dir` in CLI runs):

```text
evidence/<id>/
├── verdict.json                  # Verdict, tier, budget, run count, risk score/terms, coverage, oracle thresholds, assumptions
├── diff.patch                    # Full unified diff between base_sha and head_sha
├── impact.json                   # Changed blocks, changed symbols, unmapped flag, reachable requirements
├── runs.jsonl                    # One JSON RunEvent per executed simulation
├── provenance.json               # Versions (otagate, python, numpy), refs, SHAs, pr_base_sha/pr_head_sha, seed, corpus_hash, config SHA-256 hashes
├── REPRODUCE.md                  # Clone-valid reproduction command (otagate gate on GO, otagate replay on NO-GO)
├── report.html                   # Self-contained offline HTML report with inline SVG trace plots
└── counterexamples/              # Empty on GO; numbered subdirectories 1..N on NO-GO
    └── 1/
        ├── scenario.json         # Scenario parameters, noise seed, source tag, baseline/candidate/coast outcomes
        ├── baseline.npz          # Baseline tick trajectory arrays
        ├── candidate.npz         # Candidate tick trajectory arrays
        ├── coast.npz             # Coasting (AEB disabled) tick trajectory arrays
        ├── plot.svg              # 3-panel speed / gap / deceleration SVG comparison
        └── shrunk.json           # Reduced counterexample along safe ODD margins (when shrink succeeds)
```

## Extension Guides

### How to Add a Fault Release Branch

1. Check out a clean branch directly from the `baseline` tag (`9ce86f4`), modifying only `firmware/aeb/controller.py` (never touch `golden/`, `results/`, `config/`, or existing `release/*` branches):
   ```bash
   git checkout -b release/custom-fault baseline
   ```
2. Edit only controller logic inside `firmware/aeb/controller.py` using Numba `@njit`-compatible constructs, then commit on that branch and switch back to `develop`:
   ```bash
   git commit -am "fault(aeb): inject custom candidate defect"
   git checkout develop
   ```
3. Run `otagate diff --base baseline --head release/custom-fault` and `otagate gate --base baseline --head release/custom-fault --seed 1` to verify block mapping, tier budget, and verdict. If generating automated branches programmatically in a scratch script, follow the `git commit-tree` / `git update-ref` pattern in `scripts/make_releases.py`.

### How to Add an Architectural Block

1. **Declare the block in `config/blocks.yaml`:** Add the block key under `blocks:` listing its `description`, `constants`, and `functions` (each symbol in `firmware/aeb/controller.py` must belong to at most one block).
2. **Declare graph edges in `config/impact_graph.yaml`:** Connect the new block name (`from: "<new_block>"`) to intermediate signals or directly to requirements (`R1`, `R2`).
3. **Update firmware and reach filter:** Implement the functions/constants in `firmware/aeb/controller.py` (annotated `# block: <new_block>`), invoke them in `src/otagate/sim/engine_template.py`, and map `<new_block>` in `REACH_KIND` (`src/otagate/corpus/corpus.py` and `src/otagate/gate/engine.py`, default kind `3` hits all scenarios if no narrower predicate applies).
4. **Rebuild baseline corpus and run checks:** Only use `--corpus` pointed to a newly built `.npz` file when testing an altered baseline (`otagate corpus build --out /tmp/custom_corpus.npz`); do not overwrite `golden/corpus.npz`.

### How to Add a Simulator Backend

To integrate a higher-fidelity simulator (for example a CARLA adapter or FMU/co-simulation harness) without changing the differential oracle or evidence pack format:

1. **Implement the `Engine` contract (`src/otagate/sim/build.py`):** Provide a wrapper exposing:
   - `run(scenario: Scenario, seed: int, role: int = 0) -> RunResult` (`role=0` executes the active controller under test; `role=-1` executes the coasting reference with AEB disabled), returning `min_gap`, `collided`, `impact` (m/s), `peak_decel` (m/s^2), `m_trig`, `m_gate`, `m_lat`.
   - `run_arr(x: np.ndarray, seed: int, role: int = 0) -> tuple` matching the 7-tuple order in `RunResult.as_tuple()`.
   - `trace(scenario: Scenario | np.ndarray, seed: int, role: int = 0) -> dict[str, Any]` returning arrays `t`, `ego_x`, `lead_x`, `ego_v`, `lead_v`, `gap`, `decel_cmd`, `decel_applied`, `brake_on`, `a_req`, `track_ok` plus scalars `min_gap`, `collided`, `impact`, `peak_decel`.
2. **Wire backend selection cleanly:** Add a backend builder/registry keyed by configuration (`GateConfig` / CLI option) so `Gate.run()` (`src/otagate/gate/engine.py`) and `replay()` (`src/otagate/gate/replay.py`) construct identical baseline/candidate/coast engines from git revision controller files.
3. **Regenerate matching corpus & verify determinism:** Build a matching baseline corpus (`otagate corpus build --out <path>`) so baseline controller behavior in the new simulator aligns with stored corpus reference values, and record backend identifier + versions in `provenance.json` (`src/otagate/gate/evidence.py`) and `SIMULATOR_DISCLAIMER` (`src/otagate/service/schemas.py`).
