# Demo Pull Requests for OTA-Gate CI Verification

Because all 39 `release/*` branches fork cleanly from `9ce86f4` (baseline) and touch only `firmware/`, pull requests against `main` (once `main` is fast-forwarded to `develop`) produce conflict-free PR merge refs containing both the `otagate` gate tool and each candidate change.

## Expected Check Results

| Head Branch | Changed Block | Tier / Budget | Expected Verdict | Exit Code | Key Findings |
|---|---|---|---|---|---|
| `release/r00-refactor` | `none` | Tier 0 (20 runs) | **GO** | `0` (green) | Comments and HMI strings only; zero behavioural difference; no regression found within 20-run budget; prints `otagate gate` re-run command. |
| `release/r11-lowgrip-trigger-floor` | `ttc_trigger` | Tier 2 (500 runs) | **NO-GO** | `1` (red, blocked) | Low-grip high-speed trigger floor misses collision braking at run `39`; evidence artifact uploaded; PR comment links counterexample replay. |
| `release/r05-brake-demand-reduced` | `brake_actuation` | Tier 1 (100 runs) | **NO-GO** | `1` (red, blocked) | `A_BRAKE` weakened (`9.0 -> 3.5 m/s^2`); candidate fails `REQ-AEB-01`; merge blocked by failed check. |

## Prerequisites Before Opening Pull Requests

1. Publish `main` (fast-forwarded to `develop`) and `baseline` to `origin`.
2. Push the three demo release branches (`release/r00-refactor`, `release/r11-lowgrip-trigger-floor`, `release/r05-brake-demand-reduced`) to `origin`.
3. Run `./scripts/open_demo_prs.sh` with an authenticated `gh` CLI session.
