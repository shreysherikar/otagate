"""Git diff extraction utilities."""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_BRACE_RENAME_RE = re.compile(r"\{[^{}]*? => ([^{}]*?)\}")
_DIFF_GIT_HEADER_RE = re.compile(r'^diff --git (?:"a/(.*?)"|a/(\S+)) (?:"b/(.*?)"|b/(\S+))$')


def _resolve_numstat_path(raw_path: str) -> str:
    """Normalise a git --numstat path including brace and plain renames."""
    norm = raw_path.replace("\\", "/").strip().strip('"')
    if " => " in norm:
        if "{" in norm and "}" in norm:
            norm = _BRACE_RENAME_RE.sub(r"\1", norm)
            while "//" in norm:
                norm = norm.replace("//", "/")
            norm = norm.lstrip("/")
        else:
            norm = norm.split(" => ", 1)[-1].strip().strip('"')
    return norm


def _parse_diff_git_b_path(line: str) -> str | None:
    """Extract the destination path from a `diff --git a/... b/...` header."""
    m = _DIFF_GIT_HEADER_RE.match(line)
    if m:
        b_path = m.group(3) if m.group(3) is not None else m.group(4)
        return b_path.replace("\\", "/") if b_path is not None else None
    parts = line.split(" ")
    if len(parts) >= 4:
        return parts[-1].removeprefix("b/").strip('"').replace("\\", "/")
    return None


@dataclass(frozen=True)
class FileChange:
    """Represents changes in a single file between two revisions."""

    path: str
    added_lines: int
    deleted_lines: int
    new_line_ranges: list[tuple[int, int]]  # [(start_line, count)] in new file
    old_line_ranges: list[tuple[int, int]]  # [(start_line, count)] in old file


def _parse_hunk_header(line: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """Parse hunk header e.g. @@ -10,3 +10,4 @@ or @@ -5 +5,2 @@."""
    parts = line.split("@@")
    if len(parts) < 3:
        raise ValueError(f"Malformed hunk line: {line}")
    hunk_info = parts[1].strip()
    old_part, new_part = hunk_info.split(" ")

    def parse_part(part: str) -> tuple[int, int]:
        p = part.lstrip("-+")
        if "," in p:
            start_s, count_s = p.split(",", 1)
            return int(start_s), int(count_s)
        return int(p), 1

    return parse_part(old_part), parse_part(new_part)


def unified_patch(
    repo_root: Path | str,
    base: str | None = None,
    head: str | None = None,
    base_dir: Path | str | None = None,
    head_dir: Path | str | None = None,
) -> str:
    """Produce the unified diff text between two git refs or two directories."""
    if base_dir is not None and head_dir is not None:
        cmd = ["git", "diff", "--no-index", "--", str(base_dir), str(head_dir)]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        # git diff --no-index returns 1 if changes found, 0 if clean
        return res.stdout

    if base is None or head is None:
        raise ValueError("Must provide either base and head refs, or base_dir and head_dir")

    cmd = (
        ["git", "diff", "--end-of-options", f"{base}...{head}"]
        if "..." in f"{base}{head}"
        else ["git", "diff", "--end-of-options", base, head]
    )
    res = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, check=True)
    return res.stdout


def changed_files(
    repo_root: Path | str,
    base: str | None = None,
    head: str | None = None,
    base_dir: Path | str | None = None,
    head_dir: Path | str | None = None,
) -> list[FileChange]:
    """Extract list of changed files with added/removed counts and line ranges."""
    repo_path = Path(repo_root)

    # 1. Obtain numstat
    if base_dir is not None and head_dir is not None:
        cmd_numstat = ["git", "diff", "--no-index", "--numstat", "--", str(base_dir), str(head_dir)]
        res_numstat = subprocess.run(cmd_numstat, capture_output=True, text=True, check=False)
        numstat_out = res_numstat.stdout
        cmd_u0 = ["git", "diff", "--no-index", "-U0", "--", str(base_dir), str(head_dir)]
        res_u0 = subprocess.run(cmd_u0, capture_output=True, text=True, check=False)
        u0_out = res_u0.stdout
    else:
        if base is None or head is None:
            raise ValueError("Must provide either base and head refs, or base_dir and head_dir")
        cmd_numstat = ["git", "diff", "--numstat", "--end-of-options", base, head]
        res_numstat = subprocess.run(
            cmd_numstat, cwd=str(repo_path), capture_output=True, text=True, check=True
        )
        numstat_out = res_numstat.stdout
        cmd_u0 = ["git", "diff", "-U0", "--end-of-options", base, head]
        res_u0 = subprocess.run(
            cmd_u0, cwd=str(repo_path), capture_output=True, text=True, check=True
        )
        u0_out = res_u0.stdout

    # Parse numstat
    # Format: added \t deleted \t filename
    files_map: dict[str, dict] = {}
    for line in numstat_out.strip().splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added_str, deleted_str, raw_path = parts[0], parts[1], parts[2]
        added = int(added_str) if added_str != "-" else 0
        deleted = int(deleted_str) if deleted_str != "-" else 0

        # Normalise path (handles brace renames `{old => new}`, plain renames, and quotes)
        norm_path = _resolve_numstat_path(raw_path)

        if base_dir is not None and head_dir is not None:
            # strip base/head dir prefix if present
            base_dir_str = str(base_dir).replace("\\", "/").rstrip("/")
            head_dir_str = str(head_dir).replace("\\", "/").rstrip("/")
            if norm_path.startswith(head_dir_str + "/"):
                norm_path = norm_path[len(head_dir_str) + 1 :]
            elif norm_path.startswith(base_dir_str + "/"):
                norm_path = norm_path[len(base_dir_str) + 1 :]
            elif norm_path.startswith(head_dir_str):
                norm_path = os.path.relpath(norm_path, head_dir_str).replace("\\", "/")
            elif norm_path.startswith(base_dir_str):
                norm_path = os.path.relpath(norm_path, base_dir_str).replace("\\", "/")

        files_map[norm_path] = {
            "added": added,
            "deleted": deleted,
            "new_ranges": [],
            "old_ranges": [],
        }

    # Parse -U0 diff for line ranges
    current_file: str | None = None
    for line in u0_out.splitlines():
        if line.startswith("diff --git"):
            norm_b = _parse_diff_git_b_path(line)
            if norm_b is not None:
                # Find matching file in files_map
                current_file = norm_b if norm_b in files_map else None
                if current_file is None:
                    # check ends_with or relpath
                    for k in files_map:
                        if k.endswith(norm_b) or norm_b.endswith(k):
                            current_file = k
                            break
        elif line.startswith("@@") and current_file:
            old_rng, new_rng = _parse_hunk_header(line)
            files_map[current_file]["old_ranges"].append(old_rng)
            files_map[current_file]["new_ranges"].append(new_rng)

    result = []
    for path, data in files_map.items():
        result.append(
            FileChange(
                path=path,
                added_lines=data["added"],
                deleted_lines=data["deleted"],
                new_line_ranges=data["new_ranges"],
                old_line_ranges=data["old_ranges"],
            )
        )
    return result
