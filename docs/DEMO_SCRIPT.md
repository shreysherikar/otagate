# OTA-Gate 5-Minute Prototype Demo Script

This script walks through the OTA-Gate prototype end-to-end in roughly 5 minutes using local git branches, precomputed baseline corpus data, and offline UI assets.

Measured runtime figures below come directly from `docs/PERFORMANCE.md` (CPU `11th Gen Intel i5-1145G7`, Windows 11, Python 3.14.7, Numba 0.68.1).

## Pre-Demo Check (~30 s)

Run environment diagnostics and start the local server from the repository root (`otagate` installed via `pip install -e ".[dev]" -c constraints.txt`):

```powershell
# Windows PowerShell
otagate doctor
python scripts\demo.py --host 127.0.0.1 --port 8000
```

```bash
# Linux / macOS bash
otagate doctor
python3 scripts/demo.py --host 127.0.0.1 --port 8000
```

- **Expected output:** `otagate doctor` finishes in `~2.77 s` (`All diagnostics passed.` with `baseline=9ce86f4b, release branches=39`, `6000 scenarios at corpus.npz`, Numba engine compiled). `scripts/demo.py` opens `http://127.0.0.1:8000/` (`API first byte`: `2.5 ms` median; `Playwright UI load`: `0.28 s` median).
- **Fallback:** If Chromium/browser cannot launch or live server is unavailable, run the CLI commands directly below and refer to the captured screenshots under `docs/assets/fallback/`.

---

## Part 1: Non-Functional Refactor (`release/r00-refactor` -> `GO`, ~45 s)

1. **UI Actions:**
   - Open the **Gate** tab (`/`).
   - Select **`release/r00-refactor`** from the **Release branch** dropdown (`[data-testid="release-select"]`).
   - Click **`Run Gate`** (`[data-testid="run-gate-btn"]`, or click **`Skip playback`** if desired).
2. **Expected Output:**
   - Diff preview lists `firmware/hmi/strings.py` (`none` touched controller blocks).
   - **Risk Card** shows **Risk Score `0.0`** and **Tier 0 (`20`-run budget)**.
   - **Counters** finish at **`20 / 20`** runs, **`0`** violations, **`0`** behaviour differences.
   - Green **Verdict Banner** displays **`Verdict: GO`** with *"No regression found within this budget (20 runs)"* and a link to **Limitations & Assumptions**.
   - **Evidence Pack -> Reproduce locally** shows:
     ```bash
     otagate gate --base baseline --head release/r00-refactor --seed 1
     ```
     (No `--counterexample` or `otagate replay` command appears on a `GO` run.)
3. **CLI Alternative & Timing:**
   ```bash
   otagate gate --base baseline --head release/r00-refactor --seed 1
   ```
   - Exits `0`; measured median: **`2.58 s`** (warm Numba cache) / **`6.07 s`** (cold cache).
4. **Fallback:** Open static capture [docs/assets/fallback/r00-go.png](assets/fallback/r00-go.png).

---

## Part 2: Subtle Low-Grip Trigger Regression (`release/r11-lowgrip-trigger-floor` -> `NO-GO`, ~60 s)

1. **UI Actions:**
   - On the **Gate** tab, select **`release/r11-lowgrip-trigger-floor`** from **Release branch** (`seed = 1`).
   - Click **`Run Gate`**.
2. **Expected Output:**
   - Diff preview shows the candidate addition in `firmware/aeb/controller.py` inside `adjust_trigger`.
   - Impact graph highlights **`ttc_trigger`** -> **`REQ-AEB-01`** (`crit 5 / dist 1 = +5.00`) and **`REQ-AEB-02`** (`crit 4 / dist 1 = +4.00`).
   - **Risk Card** displays **Risk Score `9.0`** and **Tier 2 (`500`-run budget)**.
   - Execution halts early on first counterexample at **run `#39`**; **Playback status** reports `Server compute time` separately from `Browser playback time`.
   - Red **Verdict Banner** displays **`Verdict: NO-GO`** noting a collision regression at run `39`.
   - Clicking **`#39`** in the Run Grid shows **`0 m (collision)`** candidate minimum gap.
3. **CLI Alternative & Timing:**
   ```bash
   otagate gate --base baseline --head release/r11-lowgrip-trigger-floor --seed 1
   ```
   - Exits `1` (`NO-GO`); measured warm median stopping at run 39: **`3.76 s`** (`4.36 s` median for full 500-run `--full` sweep).
   - Quick note on **cached runs**: re-clicking `Run Gate` with the identical ref and seed triggers an instant cache hit displaying the **`Cached result (computed earlier)`** badge without misreporting prior compute time as fresh.
4. **Fallback:** Open static capture [docs/assets/fallback/r11-nogo.png](assets/fallback/r11-nogo.png).

---

## Part 3: Counterexample Replay, Scrubber & Evidence Verification (~60 s)

1. **UI Actions:**
   - Scroll to **Counterexample Replay** below the Run Grid.
   - Drag the time scrubber slider (`[data-testid="replay-scrubber"]`) to `3.50 s` (total `4.04 s`) to inspect ego vs lead kinematics, gap closure, and delayed trigger/deceleration.
   - Inspect shrunk counterexample parameters alongside original failing scenario values (`v0`, `gap0`, `mu`, `lat`, `p_drop`).
   - In **Evidence Pack**, copy the relative command `otagate replay evidence/<id> --counterexample 1`, click **`Re-verify`** (`[data-testid="reverify-btn"]`), and optionally click **`Download evidence pack (.zip)`** or **`Open HTML report`**.
2. **Expected Output:**
   - Kinematics canvas and SVG speed/gap/decel charts update cleanly at `3.50s / 4.04s`.
   - Clicking **`Re-verify`** displays **`Verification result: REPRODUCED`** (`[data-testid="verify-status"]`).
   - Evidence table lists `verdict.json`, `provenance.json`, `diff.patch`, `impact.json`, `runs.jsonl`, `REPRODUCE.md`, `report.html`, and `counterexamples/1/*`.
3. **CLI Alternative:**
   ```bash
   otagate replay evidence/<pack-id> --counterexample 1
   ```
   - Prints `REPRODUCED` and exits `0`.
4. **Fallback:** Open static capture [docs/assets/fallback/r11-replay.png](assets/fallback/r11-replay.png).

---

## Part 4: Experimental Proof & Honest System Boundaries (~75 s)

1. **UI Actions:**
   - Click **`Proof`** in the top navigation bar (`/proof`).
   - Review the **Detection Rate vs Budget** chart (`Ours` reaching `100%` at `N = 500` across `40` seeds vs `80.6%` uniform random on `hand_rare`), the **Wrong-Diff Control** comparison (`0.9604` vs `0.9562` on `hand_all` at `N = 100`), the **100-Release Stream** summary (`98.6%` caught in `1,737.4` mean runs vs `30,582.7` fixed `500`), and the **Live Lockstep Strategy Race** (`r11` or `r05`).
   - Click **`Status and limits`** in the top navigation bar (`/status`).
   - Review **Implemented**, **Planned (Not Implemented)** (CARLA backend, C/AUTOSAR ECU integration, structural MC/DC instrumentation), and **Limitations & Assumptions**.
2. **CLI Alternative:**
   - Inspect CSV/JSON artefacts (`results/summary.csv`, `results/stream.json`), or re-run end-to-end verification with `python scripts/reproduce_all.py`.
3. **Fallback:** Open [docs/assets/screens/proof-1280x720.png](assets/screens/proof-1280x720.png) for the saved Proof view alongside [LIMITATIONS.md](../LIMITATIONS.md).
