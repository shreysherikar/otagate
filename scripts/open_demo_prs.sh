#!/usr/bin/env bash
set -euo pipefail

# Create the three demonstration pull requests against main using GitHub CLI (gh).
# Requires: authenticated `gh` CLI, and main + demo release branches pushed to origin.

if ! command -v gh >/dev/null 2>&1; then
  echo "Error: GitHub CLI (gh) is not installed." >&2
  exit 1
fi

gh auth status >/dev/null

declare -a BRANCHES=(
  "release/r00-refactor"
  "release/r11-lowgrip-trigger-floor"
  "release/r05-brake-demand-reduced"
)

declare -A TITLES=(
  ["release/r00-refactor"]="chore(hmi): update display strings and maintainer comments (r00 GO demo)"
  ["release/r11-lowgrip-trigger-floor"]="fix(trigger): introduce low-grip high-speed trigger floor (r11 NO-GO demo)"
  ["release/r05-brake-demand-reduced"]="perf(braking): reduce peak AEB braking demand (r05 NO-GO demo)"
)

declare -A BODIES=(
  ["release/r00-refactor"]="Demonstration PR with zero functional changes to firmware/aeb/controller.py decision logic. Expects OTA-Gate GO (exit 0)."
  ["release/r11-lowgrip-trigger-floor"]="Demonstration PR introducing a low-grip high-speed TTC trigger floor regression in ttc_trigger. Expects OTA-Gate NO-GO (exit 1)."
  ["release/r05-brake-demand-reduced"]="Demonstration PR reducing brake_actuation peak demand from 9.0 to 3.5 m/s^2. Expects OTA-Gate NO-GO (exit 1)."
)

for branch in "${BRANCHES[@]}"; do
  existing_url=$(gh pr list --base main --head "$branch" --json url --jq '.[0].url // empty')
  if [ -n "$existing_url" ]; then
    echo "PR already exists for $branch: $existing_url"
  else
    gh pr create \
      --base main \
      --head "$branch" \
      --title "${TITLES[$branch]}" \
      --body "${BODIES[$branch]}"
  fi
done
