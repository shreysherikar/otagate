# 0003. CI Pull-Request Architecture Over Legacy Release Forks

Date: 2026-12-01  
Status: Accepted

## Context

The `baseline` tag and the 39 `release/*` fault-injection branches fork from commit `9ce86f4` (the baseline AEB firmware decomposition), which predates the gate engine, CLI, evidence generator, and GitHub Actions workflow files implemented on `develop`. Meanwhile, `develop` never modified `firmware/` after `9ce86f4` (`git diff 9ce86f4 develop -- firmware/` is empty).

Re-basing or regenerating the 39 `release/*` branches via `scripts/make_releases.py` would change all 39 commit SHAs, alter generated evidence directory names (`evidence/<head_sha>-<run_id>`), and create avoidable churn relative to existing test expectations and captured screenshots.

## Decision

1. **Preserve `baseline` and all 39 `release/*` branches unchanged at `9ce86f4`.** Do not rewrite or regenerate them.
2. **Publish gate tooling on `main` via fast-forward merge from `develop`.** Because `origin/main -> main -> develop` is strictly linear and `develop` made zero modifications under `firmware/`, any pull request from a `release/*` branch targeting `main` produces a conflict-free GitHub PR merge commit (`refs/pull/<n>/merge`) combining:
   - the `otagate` CLI, gate engine, YAML configs, `golden/corpus.npz`, and `.github/workflows/ota-gate.yml` from `main`; and
   - the candidate `firmware/` update from the `release/*` branch.
3. **Compare against merge-base in pull-request workflows.** On `pull_request`, `.github/workflows/ota-gate.yml` checks out `HEAD` with `fetch-depth: 0`, computes `BASE_REF=$(git merge-base "origin/${GITHUB_BASE_REF}" HEAD)`, records `OTAGATE_PR_BASE_SHA` (`github.event.pull_request.base.sha`) and `OTAGATE_PR_HEAD_SHA` (`github.event.pull_request.head.sha`), and executes `otagate gate --base "$BASE_REF" --head HEAD --format github`. On `workflow_dispatch`, the operator supplies explicit `base` and `head` git refs (defaulting to `baseline` and `release/r11-lowgrip-trigger-floor`).
4. **CI provenance and replay of temporary merge commits.** Evidence packs from CI pull-request runs store `base_sha`, `head_sha` (the temporary merge commit), `pr_base_sha`, and `pr_head_sha` in `provenance.json`. `otagate replay` tries `git show <head_sha>:firmware/aeb/controller.py` first; if an ephemeral CI merge commit is absent locally, it reconstructs the merged controller source read-only via `git merge-tree --write-tree <pr_base_sha_or_base_sha> <pr_head_sha>` and verifies numerical equivalence (`atol=1e-9`) against the stored `scenario.json` and `.npz` traces.

## Consequences

- Zero commit SHAs on `baseline` or `release/*` change; all evidence IDs, `golden/`, and `results/` files stay intact.
- Fork pull requests without write tokens still receive full diagnostics via `$GITHUB_STEP_SUMMARY` and uploaded evidence artifacts when PR comment creation returns `403`.
- Before pull-request checks can fire against `release/*` branches on GitHub, the repository owner fast-forwards `main` to `develop` and pushes `main` along with any demo `release/*` branches.
