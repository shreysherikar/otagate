"""Shared git reference resolution and release branch listing utilities."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


class RefResolutionError(ValueError):
    """Raised when a git reference cannot be validated or resolved."""


class AmbiguousRefError(RefResolutionError):
    """Raised when a git reference wildcard matches multiple refs."""


def _validate_ref_syntax(ref: str) -> None:
    """Reject empty, traversal, option-like, or control-character ref strings."""
    if (
        not ref
        or ".." in ref
        or "\\" in ref
        or ref.startswith(("-", "/"))
        or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in ref)
    ):
        raise RefResolutionError(f"Invalid repository ref: {ref!r}")


def _verify_commit(repo_root: Path, rev: str) -> str | None:
    """Resolve a git revision to its 40-character commit SHA if it resolves cleanly."""
    res = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        return res.stdout.strip()
    return None


def is_shallow_repository(repo_root: Path) -> bool:
    """Return True when git reports the repository checkout is shallow."""
    res = subprocess.run(
        ["git", "rev-parse", "--is-shallow-repository"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and res.stdout.strip().lower() == "true"


def find_stale_release_refs(repo_root: Path) -> list[tuple[str, str, str]]:
    """Return sorted ``(ref_name, local_sha, origin_sha)`` where local and origin diverge."""
    res = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--format=%(refname)%09%(refname:short)%09%(objectname)",
            "refs/heads/release",
            "refs/remotes/origin/release",
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    locals_by_name: dict[str, str] = {}
    origins_by_name: dict[str, str] = {}
    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 2)
        if len(parts) < 3:
            continue
        full_name, short_name, sha = parts[0], parts[1], parts[2]
        if full_name.startswith("refs/heads/"):
            locals_by_name[short_name] = sha
        elif full_name.startswith("refs/remotes/origin/"):
            origins_by_name[short_name.removeprefix("origin/")] = sha

    stale: list[tuple[str, str, str]] = []
    for name in sorted(set(locals_by_name) & set(origins_by_name)):
        if locals_by_name[name] != origins_by_name[name]:
            stale.append((name, locals_by_name[name], origins_by_name[name]))
    return stale


def list_repo_refs(repo_root: Path) -> dict[str, tuple[str, str]]:
    """List local branches, tags, and origin remote-tracking refs preferring local refs."""
    res = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--format=%(refname)%09%(refname:short)%09%(objectname)%09%(subject)",
            "refs/heads",
            "refs/tags",
            "refs/remotes/origin",
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    local_and_tags: dict[str, tuple[str, str]] = {}
    remote_refs: dict[str, tuple[str, str]] = {}

    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 3)
        if len(parts) < 3:
            continue
        full_name, short_name, sha = parts[0], parts[1], parts[2]
        subject = parts[3] if len(parts) > 3 else ""

        if full_name.startswith("refs/remotes/origin/"):
            if full_name == "refs/remotes/origin/HEAD":
                continue
            remote_refs[short_name] = (sha, subject)
        else:
            local_and_tags[short_name] = (sha, subject)

    merged = dict(local_and_tags)
    for remote_short, val in remote_refs.items():
        merged.setdefault(remote_short, val)
        bare_name = remote_short.removeprefix("origin/")
        merged.setdefault(bare_name, val)
    return merged


def list_release_refs(repo_root: Path) -> list[tuple[str, str, str]]:
    """List release/* refs from local heads and origin remotes, deduplicated preferring local."""
    res = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--format=%(refname)%09%(refname:short)%09%(objectname)%09%(subject)",
            "refs/heads/release",
            "refs/remotes/origin/release",
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    by_short_name: dict[str, tuple[int, str, str]] = {}
    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 3)
        if len(parts) < 3:
            continue
        full_name, short_name, sha = parts[0], parts[1], parts[2]
        subject = parts[3] if len(parts) > 3 else ""

        if full_name.startswith("refs/heads/"):
            canonical = short_name
            priority = 0
        else:
            canonical = short_name.removeprefix("origin/")
            priority = 1

        existing = by_short_name.get(canonical)
        if existing is None or priority < existing[0]:
            by_short_name[canonical] = (priority, sha, subject)

    return sorted((name, sha, subj) for name, (_, sha, subj) in by_short_name.items())


def resolve_git_ref(
    repo_root: Path,
    ref: str,
    *,
    allow_glob: bool = False,
    strict_repo_refs: bool = False,
) -> tuple[str, str]:
    """Resolve a git ref (local first, falling back to origin/<name>) to (ref_label, commit_sha)."""
    _validate_ref_syntax(ref)
    if strict_repo_refs:
        refs = list_repo_refs(repo_root)
        if ref in refs:
            return ref, refs[ref][0]

        if ref == "HEAD":
            head_sha = _verify_commit(repo_root, "HEAD")
            if head_sha is not None:
                return "HEAD", head_sha

        if _COMMIT_SHA_RE.match(ref):
            res_type = subprocess.run(
                ["git", "cat-file", "-t", "--end-of-options", ref],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if res_type.returncode == 0 and res_type.stdout.strip() == "commit":
                commit_sha = _verify_commit(repo_root, ref)
                if commit_sha is not None:
                    return ref, commit_sha

        raise RefResolutionError(f"Unknown repository ref: {ref!r}")

    has_glob = allow_glob and any(ch in ref for ch in ("*", "?"))
    if not has_glob:
        direct_sha = _verify_commit(repo_root, ref)
        if direct_sha is not None:
            return ref, direct_sha

        if not ref.startswith("origin/") and ref != "HEAD" and not _COMMIT_SHA_RE.match(ref):
            origin_sha = _verify_commit(repo_root, f"origin/{ref}")
            if origin_sha is not None:
                return ref, origin_sha
    else:
        for patterns in (
            [f"refs/heads/{ref}", f"refs/tags/{ref}"],
            [f"refs/remotes/origin/{ref}"],
        ):
            glob_res = subprocess.run(
                [
                    "git",
                    "for-each-ref",
                    "--format=%(refname:short)%09%(objectname)",
                    *patterns,
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            matches: list[tuple[str, str]] = []
            for line in glob_res.stdout.splitlines():
                if "\t" not in line:
                    continue
                short_name, sha = line.split("\t", 1)
                clean_name = short_name.strip().removeprefix("origin/")
                matches.append((clean_name, sha.strip()))
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                names = ", ".join(m[0] for m in matches)
                raise AmbiguousRefError(f"ambiguous git reference pattern '{ref}': matches {names}")

    raise RefResolutionError(f"git reference not found: {ref}")
