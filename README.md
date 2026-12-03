# OTA-Gate

OTA-Gate is a diff-driven safety regression gate for over-the-air (OTA) autonomous emergency braking (AEB) firmware updates. It maps code changes to safety requirements to assign a run budget and hunts for behavioural regressions against a fixed baseline scenario corpus before merge.

`Simulated: kinematic AEB model (not CARLA)`

## Visual Overview

### Pull-Request Gate Run (`release/r11-lowgrip-trigger-floor`)

![OTA-Gate UI — NO-GO Gate Run on r11](docs/assets/screens/gate-1280x720.png)

### Benchmark Proof, Lockstep Strategy Race & Controls

![OTA-Gate Proof View — Strategy Comparison and Controls](docs/assets/screens/proof-1280x720.png)

## Quick Start

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -e ".[dev]" -c constraints.txt

# Environment and golden corpus checks
otagate doctor
otagate corpus verify

# Diff analysis and regression gates
otagate diff --base baseline --head release/r11-lowgrip-trigger-floor
otagate gate --base baseline --head release/r00-refactor --seed 1
otagate gate --base baseline --head release/r11-lowgrip-trigger-floor --seed 1
otagate replay evidence/<pack-id>

# Full experimental suite and web UI server (or one-command demo launcher)
otagate experiment run
otagate serve --host 127.0.0.1 --port 8000 --open
python scripts/demo.py

# Build and stage the frontend bundle into src/otagate/web_dist for wheel packaging
python scripts/build_web.py
```

### Linux / macOS (bash)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]" -c constraints.txt

# Environment and golden corpus checks
otagate doctor
otagate corpus verify

# Diff analysis and regression gates
otagate diff --base baseline --head release/r11-lowgrip-trigger-floor
otagate gate --base baseline --head release/r00-refactor --seed 1
otagate gate --base baseline --head release/r11-lowgrip-trigger-floor --seed 1
otagate replay evidence/<pack-id>

# Full experimental suite and web UI server (or one-command demo launcher)
otagate experiment run
otagate serve --host 127.0.0.1 --port 8000 --open
python3 scripts/demo.py

# Build and stage the frontend bundle into src/otagate/web_dist for wheel packaging
python3 scripts/build_web.py
```

### Packaging & Standalone Wheel Boundaries

Running `python scripts/build_web.py` builds `web/dist` and stages it into `src/otagate/web_dist` (both git-ignored) so `pip install . -c constraints.txt` or `pip wheel .` bundles the compiled SPA inside the wheel. Installed in a standalone environment without Node or a git checkout, `otagate serve` still starts and serves `GET /` and `GET /api/health`, while running `otagate gate`, `otagate diff`, `otagate releases list`, `otagate corpus`, and `otagate replay` requires pointing `--repo` (or working directory) to a cloned repository containing `.git/`, `config/`, `firmware/`, and a baseline corpus (`golden/corpus.npz`).

### Docker Image (Verified)

Build and run the multi-stage non-root container (`node:22-slim` frontend builder + `python:3.12-slim` non-root `otagate` user with pre-warmed Numba cache and all `39` `release/*` refs + `baseline` tag; verified on Docker `29.9.2` with `1327.1 MiB` image size and `6.84 s` warm `/api/health` startup):

```bash
docker build -t otagate .
docker run -p 8000:8000 otagate
```

To run the automated container build, health, non-root UI/API, `otagate doctor`, and `r00`/`r11` smoke suite:

```bash
python scripts/docker_smoke.py
```

```powershell
python scripts\docker_smoke.py
```

A standard `git clone` fetches tags (`baseline`) and remote-tracking `origin/release/*` refs; no manual branch fetch is needed because `otagate` CLI, API, `gate`, and `replay` automatically fall back to `origin/<ref>`. If you used `--single-branch` or `--no-tags`, run `git fetch origin "+refs/heads/release/*:refs/remotes/origin/release/*"` and `git fetch origin tag baseline` first.

Both `otagate gate` and the web/REST API (`otagate serve`) evaluate **committed local git refs only** (uncommitted working-tree edits are ignored, and uploaded code is never accepted). By default, `otagate gate` refuses to run on a dirty working tree (exit code `2`) unless `--allow-dirty` is passed.

## How the Gate Works

1. **Git Diff Extraction ([src/otagate/diff/gitdiff.py](src/otagate/diff/gitdiff.py)):** Compares `--base` against `--head`, normalising paths including brace renames and separating non-safety paths (`firmware/hmi/**`, `docs/**`, repo tooling) from safety-critical firmware (`firmware/aeb/controller.py` and other files under `firmware/`).
2. **AST Block Mapping ([config/blocks.yaml](config/blocks.yaml), [src/otagate/diff/astmap.py](src/otagate/diff/astmap.py)):** Maps changed Python definitions and constants into named architectural blocks (`ttc_trigger`, `brake_actuation`, `sensor_filter`, `lateral_gate`, `speed_gate`, `track_mgmt`). Comments, formatting, and HMI strings yield zero touched blocks; unrecognised or unmapped safety file edits escalate conservatively to `unmapped`.
3. **Safety Impact Graph & Risk Tiers ([config/impact_graph.yaml](config/impact_graph.yaml), [config/tiers.yaml](config/tiers.yaml)):** Traverses shortest directed path distances from touched blocks to requirements (`REQ-AEB-01`, `REQ-AEB-02`) and computes the criticality-weighted risk score mapped to a budget:
   - **Tier 0** (score `< 3.0`): `20` simulation runs
   - **Tier 1** (`3.0 <= score < 7.0`): `100` simulation runs
   - **Tier 2** (score `>= 7.0` or `unmapped`): `500` simulation runs
4. **Corpus Selection & Differential Oracle ([src/otagate/corpus/](src/otagate/corpus/), [config/oracle.yaml](config/oracle.yaml)):** Draws near-miss replays (`7` per `10`-run block), false-activation probes (`2` per `10`-run block), and reach-filtered fresh samples (`1` per `10`-run block) from a `6,000`-scenario baseline corpus, running baseline, candidate, and coasting engines identically at `dt = 0.02 s` (`50 Hz` kinematics, `25 Hz` noisy radar updates). Violations fail `REQ-AEB-01` (impact speed margin exceeded) or `REQ-AEB-02` (unintended braking above `2.0 m/s^2` when coasting is safe).
5. **Evidence Pack & Deterministic Replay ([src/otagate/gate/evidence.py](src/otagate/gate/evidence.py), [src/otagate/gate/replay.py](src/otagate/gate/replay.py)):** Writes `verdict.json`, `diff.patch`, `impact.json`, `runs.jsonl`, `provenance.json`, `REPRODUCE.md`, `report.html`, and on `NO-GO`, numbered `counterexamples/<n>/` packs containing `scenario.json`, `baseline.npz`, `candidate.npz`, `coast.npz`, `plot.svg`, and `shrunk.json`. Running `otagate replay <dir>` rebuilds both controller revisions from their git SHAs (including `git merge-tree` fallback for ephemeral CI PR merge commits) and verifies exact trace equality.

### CLI Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | `GO` (no regression found within budget), or `otagate replay` reproduced, or check command succeeded |
| `1` | `NO-GO` (regression counterexample found), or `otagate replay` mismatch |
| `2` | Operational / git / I/O error (dirty working tree without `--allow-dirty`, shallow clone, missing or unknown git ref, missing evidence pack) |
| `3` | Configuration error (invalid YAML config, missing corpus file, unsupported `--format`, or `--base` controller differs from corpus baseline) |

## Honest Boundaries & Results Summary

- **What GO means: no regression found within this budget, not proof of safety.**
- **Coverage honesty:** Structural `MC/DC not measured`; false-activation (`REQ-AEB-02`) checks remain thinner than collision-mitigation (`REQ-AEB-01`) checks.
- **Reliability on rare faults vs speed:** The main advantage is detection reliability on rare boundary faults rather than single-run speed. Across `40` repeats of `38` fault releases ([results/summary.csv](results/summary.csv)), our method reaches `100%` detection at `N = 500` versus `80.6%` (`hand_rare`) and `86.4%` (`auto_rare`) for uniform random sampling. On a `100`-release stream ([results/stream.json](results/stream.json)), tiered budgeting (`20` / `100` / `500`) catches `98.6%` of faults using `1,737.4` mean total runs versus `30,582.7` runs for fixed `500`.
- **Wrong-diff control:** Telling our selector the wrong modified block (`ours_wrongdiff`) matches `ours` (`N = 100`: `0.9604` vs `0.9562` on `hand_all`; `0.9827` vs `0.9837` on `auto_all`), establishing that **the AST diff sets the test tier budget, not the scenario choice**.
- **Surrogate search:** Under its `150`-run experimental budget, Gaussian-process active search (`search`) performed similarly to random sampling (`hand_all` at `N = 150`: `0.7854` vs `0.7938`) and is excluded from the production gate.

For the full boundaries and implemented/planned breakdown, read [LIMITATIONS.md](LIMITATIONS.md) and [docs/STATUS.yaml](docs/STATUS.yaml). For module layout and extension guides, demo walk-throughs, benchmark measurements, release history, and contributor rules, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/PERFORMANCE.md](docs/PERFORMANCE.md), [CHANGELOG.md](CHANGELOG.md), and [CONTRIBUTING.md](CONTRIBUTING.md).

## Release Branches & Demo Pull Requests

All `39` `release/*` branches (`release/r00-refactor`, `release/r01`–`release/r12`, and `release/auto-101`–`release/auto-126`) represent simulated firmware releases, each branched directly from the `baseline` tag (`9ce86f4`) and modifying only `firmware/`. Opening a pull request from a `release/*` branch into `main` triggers [.github/workflows/ota-gate.yml](.github/workflows/ota-gate.yml) against the synthetic PR merge commit combining the `otagate` gate tooling on `main` with the candidate firmware change (see [docs/adr/0003-ci-gate-architecture.md](docs/adr/0003-ci-gate-architecture.md)).

Only the `ota-gate` check is meant to turn red (`NO-GO`) on regression demo PRs; repository lint and test workflows target `main` and `develop`.

### Demo PR Matrix (`base: main`)

| Head Branch | Changed Block | Tier (Budget) | Expected Verdict | Outcome Notes |
|---|---|---|---|---|
| `release/r00-refactor` | `none` | Tier 0 (`20` runs) | **GO** (`exit 0`) | Comments and HMI string updates only; zero functional diff; prints `otagate gate` reproduction command |
| `release/r05-brake-demand-reduced` | `brake_actuation` | Tier 1 (`100` runs) | **NO-GO** (`exit 1`) | Weakens `A_BRAKE` (`9.0 -> 3.5 m/s^2`); fails `REQ-AEB-01` at run `2`; `ota-gate` check turns red |
| `release/r11-lowgrip-trigger-floor` | `ttc_trigger` | Tier 2 (`500` runs) | **NO-GO** (`exit 1`) | Low-grip high-speed trigger floor fails `REQ-AEB-01` at run `39` (`seed 1`); `ota-gate` check turns red and uploads evidence pack |

To create the demo PRs manually once `main` and the three demo `release/*` branches are pushed to `origin` and `gh auth status` succeeds:

```bash
gh pr create --base main --head release/r00-refactor --title "chore(hmi): update display strings and maintainer comments (r00 GO demo)" --body "Zero functional changes to controller.py; expects GO."
gh pr create --base main --head release/r05-brake-demand-reduced --title "perf(braking): reduce peak AEB braking demand (r05 NO-GO demo)" --body "Reduces brake_actuation peak demand; expects NO-GO at run 2."
gh pr create --base main --head release/r11-lowgrip-trigger-floor --title "fix(trigger): introduce low-grip high-speed trigger floor (r11 NO-GO demo)" --body "Low-grip trigger regression in ttc_trigger; expects NO-GO at run 39."
```

## Repository Layout

```text
otagate/
├── .github/workflows/
│   ├── ota-gate.yml             # Pull-request safety gate check & artifact upload
│   └── tests.yml                # Lint, mypy, pytest (3.14 & 3.12 repro), web build & Playwright E2E
├── config/
│   ├── blocks.yaml              # AST block mapping rules & non-safety globs
│   ├── impact_graph.yaml        # Blocks -> requirements (REQ-AEB-01/02) -> hazards graph
│   ├── oracle.yaml              # Differential safety tolerances
│   └── tiers.yaml               # Risk score thresholds & budgets (20 / 100 / 500)
├── docs/
│   ├── ARCHITECTURE.md          # Module layout, event schema, evidence layout & extension guides
│   ├── DEMO_SCRIPT.md           # 5-minute walk-through with timings and fallback captures
│   ├── PERFORMANCE.md           # Before/after CLI import profiles & benchmark timings
│   ├── STATUS.yaml              # Implemented vs planned capabilities served at /api/status
│   ├── adr/0003-ci-gate-architecture.md
│   ├── assets/fallback/         # Offline demo fallback PNGs (r00 GO, r11 NO-GO & replay)
│   └── assets/screens/          # Tracked Light-theme Gate & Proof UI screenshots
├── firmware/
│   ├── aeb/controller.py        # Production-structured Python/Numba AEB controller
│   └── hmi/strings.py           # Non-safety HMI string definitions
├── golden/                      # Frozen golden corpus, fingerprints, risk_table & manifest.json
├── research/                    # Original research prototype preserved for equivalence verification
├── results/                     # Reproduced results.json, summary.csv, stream.json, sensitivity.json
├── scripts/
│   ├── build_web.py             # Build web/dist and stage offline SPA assets in src/otagate/web_dist/
│   ├── check_determinism.py     # Repeat-run and PYTHONHASHSEED parity verification script
│   ├── demo.py                  # Cross-platform launcher verifying doctor, corpus, and otagate serve
│   ├── docker_smoke.py          # Container build, /api/health, doctor, and r00/r11 smoke test
│   ├── freeze_golden.py         # Provenance script that froze golden/ artefacts from research/
│   ├── make_releases.py         # Provenance script that generated all 39 release/* branches
│   ├── measure_performance.py   # Benchmark suite writing measured metrics to docs/PERFORMANCE.md
│   ├── reproduce_all.py         # End-to-end results/ regeneration + golden verification
│   └── run_ci_locally.py        # Local GitHub Actions workflow validator & merge-commit gate check
├── src/otagate/                 # Installable gate package (cli, corpus, diff, experiments, gate, risk, service, sim, strategies)
├── tests/                       # golden/, unit/, integration/, and e2e/ suites
├── web/                         # Offline React + TypeScript + Vite SPA
├── .gitattributes
├── .gitignore
├── CHANGELOG.md                 # Project release notes and changelog
├── constraints.txt              # Pinned scientific stack matching golden results
├── CONTRIBUTING.md              # Local setup, checks, and contribution guidelines
├── LIMITATIONS.md               # Honest scope & method limits served at /api/limitations
├── playwright.config.ts
├── pyproject.toml
└── README.md
```

## Reproducing Results & Provenance

- **Full script reproduction & golden check ([scripts/reproduce_all.py](scripts/reproduce_all.py)):** Regenerates `results/results.json` (`9,158` trials), `results/summary.csv`, `results/stream.json`, and `results/sensitivity.json`, verifies `0` trial mismatches against `golden/results.json` and `max_rate_diff < 1e-9` against `golden/summary.csv`, and prints `run_coverage_report`:
  ```bash
  python scripts/reproduce_all.py
  ```
- **Individual CLI commands:** Run any individual computation via `otagate experiment run`, `otagate experiment analyze`, `otagate experiment stream`, or `otagate experiment sensitivity`.
- **Slow full sensitivity check:** Default `pytest -q` checks the full `results/stream.json` table and the `size=300, corpus_0` sensitivity subset. To regenerate all `5` corpus sizes (`300`–`6000`) x `5` corpora (`~15 min`):
  ```bash
  pytest -q -m slow tests/integration/test_stream_sensitivity.py
  ```
- **Golden & release provenance:** [scripts/freeze_golden.py](scripts/freeze_golden.py) documents how the immutable files and SHA-256 checksums in `golden/` were generated from `research/`. [scripts/make_releases.py](scripts/make_releases.py) documents how the `39` `release/*` branches were generated from `baseline`. Neither provenance script needs to run during normal verification; both `golden/` and existing `release/*` branches remain frozen.

## Running Tests and Local CI

```bash
ruff check src tests scripts
ruff format --check src tests scripts
mypy src tests scripts
mypy --platform linux src tests scripts
pytest -q
cd web && npm run build && npm run test:e2e
```

To refresh the tracked screenshots under `docs/assets/screens/` intentionally:

```bash
cd web && npm run screenshots
```

To validate CI workflows and direct vs temporary-merge gate parity locally without GitHub:

```bash
python scripts/run_ci_locally.py
```

## Licence

No open-source licence file has been selected yet for this repository; all rights and reuse terms remain subject to the repository owner's decision.
