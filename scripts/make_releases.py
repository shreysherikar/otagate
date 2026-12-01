"""Generate release branches representing real code diffs from main.

Creates release branches for hand-made faults 1 to 12, non-functional refactor (r00),
and automatic faults from automut_screen.json, as well as the 'baseline' tag on main.
Idempotent: deletes and recreates branches if they already exist.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTROLLER_REL_PATH = "firmware/aeb/controller.py"
STRINGS_REL_PATH = "firmware/hmi/strings.py"


def run_git(args: list[str], check: bool = True) -> str:
    """Run a git command in the repository root and return stripped stdout."""
    git_env = os.environ.copy()
    git_env.setdefault("GIT_AUTHOR_NAME", "OTA-Gate Release Generator")
    git_env.setdefault("GIT_AUTHOR_EMAIL", "otagate-releases@example.invalid")
    git_env.setdefault("GIT_COMMITTER_NAME", "OTA-Gate Release Generator")
    git_env.setdefault("GIT_COMMITTER_EMAIL", "otagate-releases@example.invalid")
    res = subprocess.run(
        [
            "git",
            "-c",
            f"user.name={git_env['GIT_AUTHOR_NAME']}",
            "-c",
            f"user.email={git_env['GIT_AUTHOR_EMAIL']}",
            *args,
        ],
        cwd=str(REPO_ROOT),
        env=git_env,
        capture_output=True,
        text=True,
        check=check,
    )
    return res.stdout.strip()


def delete_branch_if_exists(branch: str) -> None:
    """Delete local branch if it already exists."""
    branches = run_git(["branch", "--list", branch])
    if branches:
        run_git(["branch", "-D", branch])


def delete_tag_if_exists(tag: str) -> None:
    """Delete local tag if it already exists."""
    tags = run_git(["tag", "--list", tag])
    if tags:
        run_git(["tag", "-d", tag])


def create_release_branch(
    branch_name: str,
    file_mods: dict[str, str],
    commit_msg: str,
) -> None:
    """Create a release branch from main, apply modifications, and commit."""
    delete_branch_if_exists(branch_name)
    run_git(["checkout", "-b", branch_name, "main"])
    for rel_path, content in file_mods.items():
        full_path = REPO_ROOT / rel_path
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)
        run_git(["add", rel_path])
    run_git(["commit", "-m", commit_msg])


def main() -> None:
    # Ensure tracked files have no uncommitted changes
    diff_index = run_git(["diff-index", "--name-only", "HEAD", "--"])
    if diff_index and diff_index != "scripts/make_releases.py":
        print(f"Error: Working tree has tracked modifications:\n{diff_index}", file=sys.stderr)
        sys.exit(1)

    initial_branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"])

    # 1. Create baseline tag on main
    delete_tag_if_exists("baseline")
    run_git(["tag", "baseline", "main"])
    print("Tagged main as 'baseline'")

    # Read base controller source from main
    base_controller = subprocess.run(
        ["git", "show", "main:firmware/aeb/controller.py"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    # 2. Release r00-refactor (no functional change)
    r00_controller = (
        base_controller + "\n# Routine maintenance comments: baseline logic unchanged\n"
    )
    r00_strings = (
        '"""Human-Machine Interface (HMI) display strings."""\n\n'
        'SYSTEM_READY = "AEB System Active and Ready"\n'
        'BRAKE_WARNING = "COLLISION WARNING - BRAKE NOW!"\n'
    )
    create_release_branch(
        "release/r00-refactor",
        {
            CONTROLLER_REL_PATH: r00_controller,
            STRINGS_REL_PATH: r00_strings,
        },
        "chore(hmi): update interface display strings and add maintainer comments",
    )
    print("Created release/r00-refactor")

    # 3. Hand-made faults 1 to 12
    # Fault 1: A_TRIG 4.0 -> 6.5
    f1_controller = base_controller.replace("A_TRIG = 4.0", "A_TRIG = 6.5", 1)
    create_release_branch(
        "release/r01-trigger-threshold-late",
        {CONTROLLER_REL_PATH: f1_controller},
        "fix(trigger): increase required trigger threshold to 6.5 m/s2",
    )
    print("Created release/r01-trigger-threshold-late")

    # Fault 2: closing_basis uses ego speed instead of closing speed
    f2_controller = base_controller.replace(
        "def closing_basis(ve, vc_f):\n    return vc_f",
        "def closing_basis(ve, vc_f):\n    return ve",
        1,
    )
    create_release_branch(
        "release/r02-required-decel-ego-speed",
        {CONTROLLER_REL_PATH: f2_controller},
        "fix(trigger): evaluate required deceleration basis using ego speed",
    )
    print("Created release/r02-required-decel-ego-speed")

    # Fault 3: GATE_HI 60 -> 50 km/h
    f3_controller = base_controller.replace("GATE_HI = 60.0 / 3.6", "GATE_HI = 50.0 / 3.6", 1)
    create_release_branch(
        "release/r03-speed-gate-upper-bound-50",
        {CONTROLLER_REL_PATH: f3_controller},
        "fix(gate): reduce speed gate upper cutoff from 60 to 50 km/h",
    )
    print("Created release/r03-speed-gate-upper-bound-50")

    # Fault 4: GATE_LO unit slip (10 m/s instead of 10/3.6)
    f4_controller = base_controller.replace("GATE_LO = 10.0 / 3.6", "GATE_LO = 10.0", 1)
    create_release_branch(
        "release/r04-speed-gate-unit-slip",
        {CONTROLLER_REL_PATH: f4_controller},
        "fix(gate): update speed gate lower threshold unit definition",
    )
    print("Created release/r04-speed-gate-unit-slip")

    # Fault 5: A_BRAKE 9.0 -> 3.5
    f5_controller = base_controller.replace("A_BRAKE = 9.0", "A_BRAKE = 3.5", 1)
    create_release_branch(
        "release/r05-brake-demand-reduced",
        {CONTROLLER_REL_PATH: f5_controller},
        "fix(actuation): cap commanded brake acceleration at 3.5 m/s2",
    )
    print("Created release/r05-brake-demand-reduced")

    # Fault 6: ALPHA 0.35 -> 0.04
    f6_controller = base_controller.replace("ALPHA = 0.35", "ALPHA = 0.04", 1)
    create_release_branch(
        "release/r06-rate-filter-sluggish",
        {CONTROLLER_REL_PATH: f6_controller},
        "fix(filter): smooth closing speed rate filter with alpha 0.04",
    )
    print("Created release/r06-rate-filter-sluggish")

    # Fault 7: lateral gate boundary expanded to 2.6 m
    f7_controller = base_controller.replace(
        "def in_path(lat):\n    return abs(lat) < LAT_TH",
        "def in_path(lat):\n    return abs(lat) < 2.6",
        1,
    )
    create_release_branch(
        "release/r07-lateral-limit-expanded",
        {CONTROLLER_REL_PATH: f7_controller},
        "fix(lateral): expand lateral in-path tracking limit to 2.6 m",
    )
    print("Created release/r07-lateral-limit-expanded")

    # Fault 8: brake released early when a_req < 2.0
    f8_controller = base_controller.replace(
        "def release_early(brake_on, a_req):\n    return brake_on",
        "def release_early(brake_on, a_req):\n    if a_req < 2.0:\n        return False\n    return brake_on",
        1,
    )
    create_release_branch(
        "release/r08-brake-release-early",
        {CONTROLLER_REL_PATH: f8_controller},
        "fix(actuation): release braking pressure early when deceleration demand drops",
    )
    print("Created release/r08-brake-release-early")

    # Fault 9: range measurement quantised to 2 m
    f9_controller = base_controller.replace(
        "def range_measure(g):\n    return g",
        "def range_measure(g):\n    return np.round(g / 2.0) * 2.0",
        1,
    )
    create_release_branch(
        "release/r09-range-quantised",
        {CONTROLLER_REL_PATH: f9_controller},
        "fix(filter): quantise radar range measurement to 2 m resolution",
    )
    print("Created release/r09-range-quantised")

    # Fault 10: track dropped on any missed update
    f10_controller = base_controller.replace(
        "def track_after_dropout(track):\n    return track",
        "def track_after_dropout(track):\n    return False",
        1,
    )
    create_release_branch(
        "release/r10-track-drop-on-miss",
        {CONTROLLER_REL_PATH: f10_controller},
        "fix(track): immediately invalidate track on sensor dropout",
    )
    print("Created release/r10-track-drop-on-miss")

    # Fault 11: low-grip high-speed floor
    # if mu < 0.5 and ve > 45/3.6 and vc > 10: trig = max(trig, 3.0)
    f11_target = "def adjust_trigger(trig, mu, ve, vc_f):\n    return trig"
    f11_replacement = (
        "def adjust_trigger(trig, mu, ve, vc_f):\n"
        "    if mu < 0.5 and ve > 45.0 / 3.6 and vc_f > 10.0:\n"
        "        return max(trig, 3.0)\n"
        "    return trig"
    )
    f11_controller = base_controller.replace(f11_target, f11_replacement, 1)
    create_release_branch(
        "release/r11-lowgrip-trigger-floor",
        {CONTROLLER_REL_PATH: f11_controller},
        "fix(trigger): introduce low-grip high-speed trigger floor",
    )
    print("Created release/r11-lowgrip-trigger-floor")

    # Fault 12: GATE_HI 60 -> 56 km/h
    f12_controller = base_controller.replace("GATE_HI = 60.0 / 3.6", "GATE_HI = 56.0 / 3.6", 1)
    create_release_branch(
        "release/r12-speed-gate-upper-bound-56",
        {CONTROLLER_REL_PATH: f12_controller},
        "fix(gate): adjust speed gate upper bound to 56 km/h",
    )
    print("Created release/r12-speed-gate-upper-bound-56")

    # 4. Automatic faults (26 kept mutants from automut_screen.json)
    automut_path = REPO_ROOT / "golden" / "automut_screen.json"
    with open(automut_path, "r", encoding="utf-8") as f:
        automut_all = json.load(f)
    kept_automut = [m for m in automut_all if m.get("screen_rate", 0) >= 0.0002]

    cp_lines = {
        0: ("A_TRIG = 4.0", "A_TRIG = {}"),
        1: ("A_BRAKE = 9.0", "A_BRAKE = {}"),
        2: ("ALPHA = 0.35", "ALPHA = {}"),
        3: ("LAT_TH = 1.5", "LAT_TH = {}"),
        4: ("GATE_LO = 10.0 / 3.6", "GATE_LO = {}"),
        5: ("GATE_HI = 60.0 / 3.6", "GATE_HI = {}"),
        6: ("MU_K = 0.5", "MU_K = {}"),
        7: ("OFFSET = 1.0", "OFFSET = {}"),
        8: ("HOLD_MAX = 0.3", "HOLD_MAX = {}"),
        9: ("DELAY_STEPS = 7", "DELAY_STEPS = {}"),
        10: ("JERK = 40.0", "JERK = {}"),
    }

    for idx, m in enumerate(kept_automut):
        auto_id = 101 + idx
        branch_name = f"release/auto-{auto_id}"
        cp_idx = m["idx"]
        target_orig, target_fmt = cp_lines[cp_idx]

        # Use exact value from m["cp"][cp_idx]
        val = m["cp"][cp_idx]
        if cp_idx == 9:
            val_str = str(round(val))
        else:
            val_str = repr(val)

        replacement = target_fmt.format(val_str)
        auto_controller = base_controller.replace(target_orig, replacement, 1)

        create_release_branch(
            branch_name,
            {CONTROLLER_REL_PATH: auto_controller},
            f"fix(firmware): calibrate controller constant {m['label']}",
        )
        print(f"Created {branch_name} ({m['label']})")

    # Return to initial branch
    run_git(["checkout", initial_branch])
    print(f"Returned to {initial_branch}. All release branches successfully created.")


if __name__ == "__main__":
    main()
