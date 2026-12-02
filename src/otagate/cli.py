"""Command-line interface for OTA-Gate."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

from otagate.git_refs import (
    RefResolutionError,
    find_stale_release_refs,
    is_shallow_repository,
    list_release_refs,
    resolve_git_ref,
)

if TYPE_CHECKING:
    from otagate.corpus.corpus import Corpus
    from otagate.gate.config import GateConfig
    from otagate.service.schemas import (
        CoverageEvent,
        DiffEvent,
        GateStartedEvent,
        ImpactEvent,
        RiskEvent,
        RunEvent,
        VerdictEvent,
    )

app = typer.Typer(
    name="otagate",
    help="Diff-driven test prioritisation and safety gate for vehicle OTA updates.",
    no_args_is_help=True,
)
corpus_app = typer.Typer(help="Build and verify baseline scenario corpora.")
experiment_app = typer.Typer(help="Run research reproduction and sensitivity benchmarks.")
releases_app = typer.Typer(help="Inspect repository release branches and diff risk.")

app.add_typer(corpus_app, name="corpus")
app.add_typer(experiment_app, name="experiment")
app.add_typer(releases_app, name="releases")


def _resolve_repo_root(repo: Path | None) -> Path:
    """Resolve repository root cleanly from explicit argument or current git workspace."""
    if repo is not None:
        return repo.resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "config" / "blocks.yaml").exists():
        return cwd
    res = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip()).resolve()
    return cwd


def _resolve_cli_ref(repo_root: Path, ref: str) -> tuple[str, str]:
    """Resolve a git ref (or unambiguous glob pattern like release/r11-*) to (ref_name, sha)."""
    try:
        return resolve_git_ref(repo_root, ref, allow_glob=True)
    except RefResolutionError as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _check_git_ref(repo_root: Path, ref: str) -> str:
    """Resolve a git ref (or unambiguous glob pattern like release/r11-*) to SHA or exit 2."""
    _, sha = _resolve_cli_ref(repo_root, ref)
    return sha


def _ensure_not_shallow_repository(repo_root: Path) -> None:
    """Exit with code 2 when the repository is a shallow clone."""
    if is_shallow_repository(repo_root):
        typer.secho(
            "Error: repository is a shallow clone; full commit history is required for "
            "diff and replay verification. Run: git fetch --unshallow",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)


def _ensure_clean_working_tree(repo_root: Path) -> None:
    """Exit with code 2 when the repository working tree has uncommitted changes."""
    res = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        typer.secho(
            f"Error: unable to inspect git working tree in {repo_root}: {res.stderr.strip()}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)
    if res.stdout.strip():
        typer.secho(
            "Error: working tree has uncommitted changes; both the gate CLI and the web API "
            "use committed local refs only (working-tree edits are ignored). Commit or stash "
            "changes, or pass --allow-dirty to proceed.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)


def _get_git_file(repo_root: Path, rev: str, rel_path: str) -> str:
    """Read file content at git revision via git show."""
    res = subprocess.run(
        ["git", "show", "--end-of-options", f"{rev}:{rel_path}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        typer.secho(
            f"Error: failed reading {rel_path} at {rev}: {res.stderr.strip()}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)
    return res.stdout


def _load_configs(repo_root: Path, evidence_dir: Path | None = None) -> GateConfig:
    """Load and validate Gate YAML configuration files, exiting with 3 on config errors."""
    import yaml

    from otagate.gate.config import GateConfig

    cfg = GateConfig.load_default(repo_root)
    if evidence_dir is not None:
        cfg = GateConfig(
            blocks_yaml=cfg.blocks_yaml,
            impact_graph_yaml=cfg.impact_graph_yaml,
            tiers_yaml=cfg.tiers_yaml,
            oracle_yaml=cfg.oracle_yaml,
            cache_dir=cfg.cache_dir,
            evidence_dir=evidence_dir.resolve(),
        )
    required = (cfg.blocks_yaml, cfg.impact_graph_yaml, cfg.tiers_yaml, cfg.oracle_yaml)
    for p in required:
        if not p.is_file():
            typer.secho(f"Configuration error: missing {p}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=3)
    try:
        for p in required:
            with open(p, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if not isinstance(data, dict):
                raise TypeError(f"Expected mapping in {p}")
    except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        typer.secho(f"Configuration error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=3) from exc
    return cfg


def _load_verified_corpus(
    repo_root: Path,
    corpus_path: Path,
    base_ref_label: str,
    base_ctrl_hash: str,
) -> Corpus:
    """Load corpus and refuse baseline mismatch even when .json sidecar is absent."""
    from otagate.corpus.corpus import Corpus

    try:
        loaded = Corpus.load(corpus_path, verify_baseline_hash=base_ctrl_hash)
    except ValueError as exc:
        typer.secho(f"Configuration error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=3) from exc
    except (OSError, KeyError) as exc:
        typer.secho(f"Error loading corpus {corpus_path}: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    if loaded.baseline_hash is None:
        golden_corpus = (repo_root / "golden" / "corpus.npz").resolve()
        if corpus_path == golden_corpus:
            res_base_tag = subprocess.run(
                ["git", "rev-parse", "--verify", "baseline^{commit}"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if res_base_tag.returncode == 0:
                ref_ctrl_src = _get_git_file(
                    repo_root, res_base_tag.stdout.strip(), "firmware/aeb/controller.py"
                )
                ref_ctrl_hash = hashlib.sha256(ref_ctrl_src.encode("utf-8")).hexdigest()
                if base_ctrl_hash != ref_ctrl_hash:
                    typer.secho(
                        f"Configuration error: Corpus {corpus_path.name} matches baseline "
                        f"({ref_ctrl_hash[:12]}), but --base {base_ref_label} resolves to "
                        f"controller hash {base_ctrl_hash[:12]}. Build a matching corpus with "
                        "`otagate corpus build`.",
                        fg=typer.colors.RED,
                        err=True,
                    )
                    raise typer.Exit(code=3)
    return loaded


def _format_github_markdown(
    base: str,
    head: str,
    started_evt: GateStartedEvent,
    diff_evt: DiffEvent | None,
    impact_evt: ImpactEvent | None,
    risk_evt: RiskEvent | None,
    coverage_evt: CoverageEvent | None,
    first_failure_evt: RunEvent | None,
    verdict_evt: VerdictEvent,
    pr_head_sha: str | None = None,
) -> str:
    """Format gate summary as GitHub-flavoured markdown suitable for a PR comment."""
    from otagate.gate.evidence import reproducible_gate_refs
    from otagate.service.schemas import SIMULATOR_DISCLAIMER

    _ = diff_evt
    effective_pr_head = pr_head_sha
    if not effective_pr_head:
        prov_path = Path(verdict_evt.evidence_dir) / "provenance.json"
        if prov_path.is_file():
            try:
                prov_data = json.loads(prov_path.read_text(encoding="utf-8"))
                raw_pr_head = prov_data.get("pr_head_sha")
                if isinstance(raw_pr_head, str) and raw_pr_head.strip():
                    effective_pr_head = raw_pr_head.strip()
            except (OSError, json.JSONDecodeError):
                pass
    repro_base, repro_base_sha, repro_head, repro_head_sha = reproducible_gate_refs(
        base,
        head,
        started_evt.base_sha,
        started_evt.head_sha,
        pr_head_sha=effective_pr_head,
    )
    lines: list[str] = [f"### OTA-Gate: {verdict_evt.verdict}"]

    tier = risk_evt.tier if risk_evt else 0
    budget = risk_evt.budget if risk_evt else 0
    score = risk_evt.score if risk_evt else 0.0
    blocks = impact_evt.blocks if impact_evt else []
    blocks_str = ", ".join(f"`{b}`" for b in blocks) if blocks else "`none` (no functional change)"

    lines.append(
        f"**Tier {tier} ({budget}-run budget)** · risk score {score:.1f} · "
        f"changed block(s): {blocks_str}"
    )
    lines.append("")

    if risk_evt and risk_evt.terms:
        lines.append("| Requirement | Criticality | Distance | Via Block | Contribution |")
        lines.append("|---|---|---|---|---|")
        for t in risk_evt.terms:
            lines.append(
                f"| {t.requirement} | {t.criticality} | {t.distance} | "
                f"`{t.via_block}` | {t.contribution:.2f} |"
            )
        lines.append("")

    if verdict_evt.verdict == "NO-GO" and first_failure_evt is not None:
        sc = first_failure_evt.scenario
        lines.append(
            f"**First failure at run {first_failure_evt.index}** (`{first_failure_evt.source}`, "
            f"seed `{first_failure_evt.seed}`): "
            f"`v0={sc['v0']:.1f}` km/h, `gap0={sc['gap0']:.1f}` m, "
            f"`vl_frac={sc['vl_frac']:.2f}`, `a_lead={sc['a_lead']:.2f}` m/s², "
            f"`mu={sc['mu']:.2f}`, `lat={sc['lat']:.2f}` m"
        )
        base_r = first_failure_evt.baseline
        cand_r = first_failure_evt.candidate
        base_desc = (
            f"collides at {base_r.impact * 3.6:.1f} km/h"
            if base_r.collided
            else f"stops {base_r.min_gap:.2f} m short"
        )
        cand_desc = (
            f"collides at {cand_r.impact * 3.6:.1f} km/h ({cand_r.impact:.2f} m/s)"
            if cand_r.collided
            else f"min gap {cand_r.min_gap:.2f} m (decel {cand_r.peak_decel:.2f} m/s²)"
        )
        lines.append(f"- Baseline: {base_desc}")
        lines.append(f"- Candidate: {cand_desc}")
        lines.append("")
    else:
        lines.append(
            f"No regression found within {verdict_evt.runs} runs (budget {budget}) "
            f"comparing `{repro_base}` (`{repro_base_sha[:8]}`) to "
            f"`{repro_head}` (`{repro_head_sha[:8]}`)."
        )
        lines.append("")

    if coverage_evt is not None:
        cov = coverage_evt.coverage
        lines.append(
            f"Coverage: {cov.runs} runs · {cov.near_miss_replays} near-miss replays · "
            f"{cov.false_activation_probes} probes · {cov.fresh_samples} fresh · "
            f"cells {cov.operating_domain_cells} · MC/DC: {cov.mc_dc}"
        )
        lines.append("")

    pack_id = Path(verdict_evt.evidence_dir).name
    repro_cmd = (
        f"otagate gate --base {repro_base} --head {repro_head} --seed {started_evt.seed}"
        if verdict_evt.verdict == "GO"
        else f"otagate replay evidence/{pack_id}"
    )
    lines.append(f"Evidence pack: `{pack_id}` · Reproduce: `{repro_cmd}`")
    lines.append("")
    lines.append(
        f'_GO means "no regression found within this budget", not proof of absence of defects. '
        f"{SIMULATOR_DISCLAIMER}; risk weights are placeholders._"
    )
    return "\n".join(lines)


@app.command()
def gate(
    head: Annotated[str, typer.Option("--head", help="Candidate git reference.")],
    base: Annotated[str, typer.Option("--base", help="Baseline git reference.")] = "baseline",
    seed: Annotated[int, typer.Option("--seed", help="RNG seed for scenario selection.")] = 1,
    budget: Annotated[
        int | None, typer.Option("--budget", help="Optional scenario budget override.")
    ] = None,
    full: Annotated[
        bool, typer.Option("--full", help="Run full budget without stopping at first failure.")
    ] = False,
    events: Annotated[
        str | None,
        typer.Option("--events", help="Write JSON Lines events to FILE or '-' for stdout."),
    ] = None,
    evidence_dir: Annotated[
        Path | None,
        typer.Option("--evidence-dir", help="Base directory for generated evidence packs."),
    ] = None,
    fmt: Annotated[
        str, typer.Option("--format", help="Output format: text, json, or github.")
    ] = "text",
    corpus: Annotated[
        Path | None,
        typer.Option("--corpus", help="Path to corpus .npz file (defaults to golden/corpus.npz)."),
    ] = None,
    repo: Annotated[
        Path | None, typer.Option("--repo", help="Git repository root directory.")
    ] = None,
    pr_base_sha: Annotated[
        str | None,
        typer.Option("--pr-base-sha", help="Pull request base commit SHA for CI provenance."),
    ] = None,
    pr_head_sha: Annotated[
        str | None,
        typer.Option("--pr-head-sha", help="Pull request head commit SHA for CI provenance."),
    ] = None,
    allow_dirty: Annotated[
        bool,
        typer.Option(
            "--allow-dirty",
            help=(
                "Allow running the gate when the working tree has uncommitted changes "
                "(both CLI and web API use committed local refs only)."
            ),
        ),
    ] = False,
) -> None:
    """Run the OTA-Gate verification pipeline between committed BASE and HEAD refs."""
    from otagate.gate.engine import Gate
    from otagate.gate.evidence import reproducible_gate_refs
    from otagate.service.schemas import (
        SIMULATOR_DISCLAIMER,
        CoverageEvent,
        DiffEvent,
        GateStartedEvent,
        ImpactEvent,
        RiskEvent,
        RunEvent,
        VerdictEvent,
    )

    if fmt not in ("text", "json", "github"):
        typer.secho(
            f"Configuration error: unsupported format '{fmt}' (expected text, json, or github)",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=3)

    repo_root = _resolve_repo_root(repo)
    _ensure_not_shallow_repository(repo_root)
    if not allow_dirty:
        _ensure_clean_working_tree(repo_root)
    cfg = _load_configs(repo_root, evidence_dir=evidence_dir)

    corpus_path = corpus.resolve() if corpus is not None else (repo_root / "golden" / "corpus.npz")
    if not corpus_path.is_file():
        typer.secho(
            f"Configuration error: corpus file not found at {corpus_path}. "
            f"Build one with: otagate corpus build --out {corpus_path}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=3)

    base_ref_resolved, base_sha = _resolve_cli_ref(repo_root, base)
    head_ref_resolved, _ = _resolve_cli_ref(repo_root, head)

    base_ctrl_src = _get_git_file(repo_root, base_sha, "firmware/aeb/controller.py")
    base_ctrl_hash = hashlib.sha256(base_ctrl_src.encode("utf-8")).hexdigest()
    loaded_corpus = _load_verified_corpus(repo_root, corpus_path, base, base_ctrl_hash)

    stream_to_stdout = events == "-"
    started_evt: GateStartedEvent | None = None
    diff_evt: DiffEvent | None = None
    impact_evt: ImpactEvent | None = None
    risk_evt: RiskEvent | None = None
    coverage_evt: CoverageEvent | None = None
    first_failure_evt: RunEvent | None = None
    verdict_evt: VerdictEvent | None = None

    with contextlib.ExitStack() as stack:
        events_fh = None
        if events is not None and not stream_to_stdout:
            ev_out_path = Path(events)
            ev_out_path.parent.mkdir(parents=True, exist_ok=True)
            events_fh = stack.enter_context(open(ev_out_path, "w", encoding="utf-8"))

        resolved_pr_base = pr_base_sha or os.environ.get("OTAGATE_PR_BASE_SHA") or None
        resolved_pr_head = pr_head_sha or os.environ.get("OTAGATE_PR_HEAD_SHA") or None
        try:
            gate_obj = Gate(repo=repo_root, corpus_path=corpus_path, cfg=cfg, corpus=loaded_corpus)
            for evt in gate_obj.run(
                base_ref_resolved,
                head_ref_resolved,
                seed=seed,
                budget=budget,
                full=full,
                pr_base_sha=resolved_pr_base,
                pr_head_sha=resolved_pr_head,
            ):
                if stream_to_stdout:
                    sys.stdout.write(evt.model_dump_json() + "\n")
                    sys.stdout.flush()
                elif events_fh is not None:
                    events_fh.write(evt.model_dump_json() + "\n")
                    events_fh.flush()

                if isinstance(evt, GateStartedEvent):
                    started_evt = evt
                elif isinstance(evt, DiffEvent):
                    diff_evt = evt
                elif isinstance(evt, ImpactEvent):
                    impact_evt = evt
                elif isinstance(evt, RiskEvent):
                    risk_evt = evt
                elif isinstance(evt, RunEvent):
                    if evt.violated and first_failure_evt is None:
                        first_failure_evt = evt
                elif isinstance(evt, CoverageEvent):
                    coverage_evt = evt
                elif isinstance(evt, VerdictEvent):
                    verdict_evt = evt
        except subprocess.CalledProcessError as exc:
            typer.secho(f"Git error: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            typer.secho(f"Tool error: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2) from exc

    if verdict_evt is None or started_evt is None:
        typer.secho("Tool error: gate terminated without verdict", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    out_stream_err = stream_to_stdout
    if fmt == "json":
        summary_payload = {
            "verdict": verdict_evt.verdict,
            "gate_run_id": verdict_evt.gate_run_id,
            "base": base_ref_resolved,
            "head": head_ref_resolved,
            "base_sha": started_evt.base_sha,
            "head_sha": started_evt.head_sha,
            "seed": seed,
            "runs": verdict_evt.runs,
            "first_failure_run": verdict_evt.first_failure_run,
            "blocks": impact_evt.blocks if impact_evt else [],
            "risk_score": risk_evt.score if risk_evt else 0.0,
            "tier": risk_evt.tier if risk_evt else 0,
            "budget": risk_evt.budget if risk_evt else 0,
            "coverage": coverage_evt.coverage.model_dump() if coverage_evt else {},
            "counterexample": first_failure_evt.scenario if first_failure_evt else None,
            "evidence_dir": verdict_evt.evidence_dir,
            "simulator_label": SIMULATOR_DISCLAIMER,
        }
        typer.echo(json.dumps(summary_payload, indent=2), err=out_stream_err)
    elif fmt == "github":
        md = _format_github_markdown(
            base=base_ref_resolved,
            head=head_ref_resolved,
            started_evt=started_evt,
            diff_evt=diff_evt,
            impact_evt=impact_evt,
            risk_evt=risk_evt,
            coverage_evt=coverage_evt,
            first_failure_evt=first_failure_evt,
            verdict_evt=verdict_evt,
            pr_head_sha=resolved_pr_head,
        )
        typer.echo(md, err=out_stream_err)
    else:
        blocks_list = impact_evt.blocks if impact_evt else []
        tier = risk_evt.tier if risk_evt else 0
        bud = risk_evt.budget if risk_evt else 0
        sc_val = risk_evt.score if risk_evt else 0.0
        typer.echo(f"Simulator       : {SIMULATOR_DISCLAIMER}", err=out_stream_err)
        typer.echo(
            f"Diff            : {base_ref_resolved} ({started_evt.base_sha[:8]}) -> "
            f"{head_ref_resolved} ({started_evt.head_sha[:8]})",
            err=out_stream_err,
        )
        typer.echo(
            f"Changed blocks  : {', '.join(blocks_list) if blocks_list else 'none'}",
            err=out_stream_err,
        )
        typer.echo(
            f"Risk            : {sc_val:.1f} -> Tier {tier} (budget {bud} runs)",
            err=out_stream_err,
        )
        typer.echo(f"Runs executed   : {verdict_evt.runs}", err=out_stream_err)
        typer.echo(f"Verdict         : {verdict_evt.verdict}", err=out_stream_err)
        if coverage_evt is not None:
            c = coverage_evt.coverage
            typer.echo(
                f"Coverage        : near_miss={c.near_miss_replays}, probes={c.false_activation_probes}, "
                f"fresh={c.fresh_samples}, diff_behav={c.behaviour_differed_from_baseline}, "
                f"req01={c.req01_checked}, req02={c.req02_checked}, "
                f"cells={c.operating_domain_cells}, mc_dc={c.mc_dc}",
                err=out_stream_err,
            )
        if verdict_evt.verdict == "NO-GO" and first_failure_evt is not None:
            sc_p = first_failure_evt.scenario
            typer.echo(
                f"Counterexample  : run #{first_failure_evt.index} ({first_failure_evt.source}, "
                f"seed={first_failure_evt.seed})",
                err=out_stream_err,
            )
            typer.echo(
                f"  Scenario      : v0={sc_p['v0']:.3f}, gap0={sc_p['gap0']:.3f}, "
                f"vl_frac={sc_p['vl_frac']:.3f}, a_lead={sc_p['a_lead']:.3f}, "
                f"mu={sc_p['mu']:.3f}, lat={sc_p['lat']:.3f}, "
                f"sigma={sc_p['sigma']:.3f}, p_drop={sc_p['p_drop']:.3f}",
                err=out_stream_err,
            )
            typer.echo(
                f"  Baseline      : min_gap={first_failure_evt.baseline.min_gap:.3f} m, "
                f"collided={first_failure_evt.baseline.collided}",
                err=out_stream_err,
            )
            typer.echo(
                f"  Candidate     : min_gap={first_failure_evt.candidate.min_gap:.3f} m, "
                f"collided={first_failure_evt.candidate.collided}, "
                f"impact={first_failure_evt.candidate.impact:.3f} m/s",
                err=out_stream_err,
            )
        else:
            typer.echo(
                "Note            : No regression found within this budget "
                "(not proof of absence of defects).",
                err=out_stream_err,
            )
        typer.echo(f"Evidence        : {verdict_evt.evidence_dir}", err=out_stream_err)
        if verdict_evt.verdict == "GO":
            repro_base, _, repro_head, _ = reproducible_gate_refs(
                base_ref_resolved,
                head_ref_resolved,
                started_evt.base_sha,
                started_evt.head_sha,
                pr_head_sha=resolved_pr_head,
            )
            typer.echo(
                f"Reproduce       : otagate gate --base {repro_base} "
                f"--head {repro_head} --seed {started_evt.seed}",
                err=out_stream_err,
            )
        else:
            typer.echo(
                f"Replay          : otagate replay {verdict_evt.evidence_dir}", err=out_stream_err
            )

    raise typer.Exit(code=1 if verdict_evt.verdict == "NO-GO" else 0)


@app.command()
def diff(
    head: Annotated[str, typer.Option("--head", help="Candidate git reference.")],
    base: Annotated[str, typer.Option("--base", help="Baseline git reference.")] = "baseline",
    fmt: Annotated[str, typer.Option("--format", help="Output format: text or json.")] = "text",
    repo: Annotated[
        Path | None, typer.Option("--repo", help="Git repository root directory.")
    ] = None,
) -> None:
    """Analyse code diff between BASE and HEAD, map blocks, and calculate risk tier."""
    from otagate.diff.astmap import ControllerASTMapper
    from otagate.diff.gitdiff import changed_files
    from otagate.risk.graph import ImpactGraph
    from otagate.risk.score import TierConfig, risk

    if fmt not in ("text", "json"):
        typer.secho(f"Configuration error: invalid format '{fmt}'", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=3)

    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    base_resolved, base_sha = _resolve_cli_ref(repo_root, base)
    head_resolved, head_sha = _resolve_cli_ref(repo_root, head)

    cf = changed_files(repo_root, base=base_sha, head=head_sha)
    old_srcs: dict[str, str] = {}
    new_srcs: dict[str, str] = {}
    for fc in cf:
        if fc.path.endswith(".py"):
            res_old = subprocess.run(
                ["git", "show", f"{base_sha}:{fc.path}"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            old_srcs[fc.path] = res_old.stdout if res_old.returncode == 0 else ""
            res_new = subprocess.run(
                ["git", "show", f"{head_sha}:{fc.path}"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            new_srcs[fc.path] = res_new.stdout if res_new.returncode == 0 else ""

    mapper = ControllerASTMapper(cfg.blocks_yaml)
    map_res = mapper.map_changes(cf, old_srcs, new_srcs)
    graph = ImpactGraph(cfg.impact_graph_yaml)
    tier_cfg = TierConfig.from_yaml(cfg.tiers_yaml)
    risk_res = risk(
        blocks=map_res.blocks,
        graph=graph,
        tier_config=tier_cfg,
        unmapped=map_res.unmapped,
        is_non_functional=map_res.is_non_functional,
        warning=map_res.warning,
    )

    if fmt == "json":
        payload = {
            "base": base_resolved,
            "head": head_resolved,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "blocks": sorted(map_res.blocks),
            "changed_symbols": map_res.changed_symbols,
            "unmapped": map_res.unmapped,
            "is_non_functional": map_res.is_non_functional,
            "warning": risk_res.warning,
            "score": risk_res.score,
            "tier": risk_res.tier,
            "budget": risk_res.budget,
            "terms": [
                {
                    "requirement": t.requirement,
                    "criticality": t.criticality,
                    "distance": t.distance,
                    "via_block": t.via_block,
                    "contribution": t.contribution,
                }
                for t in risk_res.terms
            ],
        }
        typer.echo(json.dumps(payload, indent=2))
    else:
        typer.echo(
            f"Diff            : {base_resolved} ({base_sha[:8]}) -> "
            f"{head_resolved} ({head_sha[:8]})"
        )
        typer.echo(f"Changed files   : {', '.join(f.path for f in cf) if cf else 'none'}")
        typer.echo(
            f"Changed blocks  : {', '.join(sorted(map_res.blocks)) if map_res.blocks else 'none'}"
        )
        if risk_res.warning:
            typer.secho(f"Warning         : {risk_res.warning}", fg=typer.colors.YELLOW)
        typer.echo(f"Risk score      : {risk_res.score:.1f}")
        typer.echo(f"Tier            : Tier {risk_res.tier} (budget {risk_res.budget} runs)")
        for t in risk_res.terms:
            typer.echo(
                f"  - {t.requirement} (crit={t.criticality}, dist={t.distance}, "
                f"via={t.via_block}) -> +{t.contribution:.2f}"
            )


@corpus_app.command("build")
def corpus_build(
    out: Annotated[Path, typer.Option("--out", help="Output .npz path.")] = Path("corpus.npz"),
    n: Annotated[int, typer.Option("--n", help="Number of baseline scenarios.")] = 6000,
    rng_seed: Annotated[int, typer.Option("--rng-seed", help="RNG seed for scenario draws.")] = 777,
    seed0: Annotated[int, typer.Option("--seed0", help="Starting sensor noise seed.")] = 5_000_000,
    base: Annotated[str, typer.Option("--base", help="Baseline git reference.")] = "baseline",
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Build a baseline regression corpus and write its .npz and metadata .json files."""
    from otagate.corpus.corpus import build_corpus
    from otagate.sim.build import build_engine

    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    base_sha = _check_git_ref(repo_root, base)
    base_src = _get_git_file(repo_root, base_sha, "firmware/aeb/controller.py")
    base_hash = hashlib.sha256(base_src.encode("utf-8")).hexdigest()

    engine_base = build_engine(base_src, cfg.cache_dir)
    c = build_corpus(
        engine_base,
        n=n,
        rng_seed=rng_seed,
        seed0=seed0,
        baseline_hash=base_hash,
    )
    out_path = out if out.is_absolute() else (Path.cwd() / out)
    c.save(out_path)
    typer.echo(
        f"Built corpus ({len(c)} scenarios, near_miss={len(c.collision_boundary())}, "
        f"fa_pool={len(c.false_activation_pool())}) -> {out_path}"
    )


@corpus_app.command("verify")
def corpus_verify(
    corpus_path: Annotated[
        Path | None,
        typer.Option("--corpus", help="Path to corpus .npz (defaults to golden/corpus.npz)."),
    ] = None,
    base: Annotated[str, typer.Option("--base", help="Baseline git reference.")] = "baseline",
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Verify corpus integrity and consistency against the baseline controller."""
    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    target = corpus_path.resolve() if corpus_path else (repo_root / "golden" / "corpus.npz")
    if not target.is_file():
        typer.secho(
            f"Configuration error: corpus file not found at {target}. "
            f"Build one with: otagate corpus build --out {target}",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=3)

    base_sha = _check_git_ref(repo_root, base)
    base_src = _get_git_file(repo_root, base_sha, "firmware/aeb/controller.py")
    base_hash = hashlib.sha256(base_src.encode("utf-8")).hexdigest()
    loaded = _load_verified_corpus(repo_root, target, base, base_hash)

    # Verify manifest SHA if verifying golden/corpus.npz
    manifest_p = repo_root / "golden" / "manifest.json"
    if target == (repo_root / "golden" / "corpus.npz").resolve() and manifest_p.is_file():
        with open(manifest_p, encoding="utf-8") as f:
            manifest = json.load(f)
        expected_sha = manifest.get("files", {}).get("corpus.npz")
        actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            typer.secho(
                f"Corpus SHA mismatch against golden/manifest.json: {actual_sha} != {expected_sha}",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=3)

    # Spot-check simulation consistency against compiled baseline engine
    from otagate.sim.build import build_engine

    engine_base = build_engine(base_src, cfg.cache_dir)
    n_len = len(loaded)
    check_indices = sorted({0, min(100, n_len - 1), min(3997, n_len - 1), n_len - 1})
    for idx in check_indices:
        x = loaded.X[idx]
        seed = int(loaded.S[idx])
        overlap = abs(x[5]) < 1.8
        g = engine_base.run_arr(x, seed, role=0)
        expected_rg = 30.0 if not overlap else (g[0] if g[1] == 0 else -g[2])
        if abs(expected_rg - float(loaded.rg[idx])) > 1e-9:
            typer.secho(
                f"Corpus verification failed at index {idx}: "
                f"engine rg={expected_rg} != corpus rg={loaded.rg[idx]}",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=3)

    typer.secho(
        f"Corpus verified: {target} ({len(loaded)} scenarios, "
        f"near_miss={len(loaded.collision_boundary())}, baseline_sha={base_sha[:8]})",
        fg=typer.colors.GREEN,
    )


@app.command("replay")
def replay_cmd(
    evidence_dir: Annotated[Path, typer.Argument(help="Path to evidence pack directory.")],
    counterexample: Annotated[
        int, typer.Option("--counterexample", help="Counterexample index.")
    ] = 1,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Rebuild baseline/candidate engines from stored SHAs and verify counterexample trace."""
    from otagate.gate.replay import replay

    repo_root = _resolve_repo_root(repo)
    ev_dir = evidence_dir.resolve()
    if not ev_dir.is_dir():
        typer.secho(f"Error: evidence directory not found: {ev_dir}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)

    try:
        res = replay(ev_dir, counterexample_index=counterexample, repo_root=repo_root)
    except subprocess.CalledProcessError as exc:
        typer.secho(f"Git error during replay: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except (OSError, KeyError, ValueError) as exc:
        typer.secho(f"Replay error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    res.print_summary()
    raise typer.Exit(code=0 if res.success else 1)


@experiment_app.command("run")
def experiment_run(
    all_trials: Annotated[
        bool, typer.Option("--all", help="Run all 38 faults across all methods.")
    ] = True,
    out: Annotated[Path | None, typer.Option("--out", help="Output results.json path.")] = None,
    jobs: Annotated[int, typer.Option("--jobs", help="Number of parallel worker processes.")] = 4,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Execute the comparative experimental suite and save results.json."""
    from otagate.corpus.corpus import Corpus
    from otagate.experiments.runner import run_all_experiments

    _ = all_trials
    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    corpus_path = repo_root / "golden" / "corpus.npz"
    automut_path = repo_root / "golden" / "automut_screen.json"
    out_path = out.resolve() if out else (repo_root / "results" / "results.json")

    loaded_corpus = Corpus.load(corpus_path)
    results = run_all_experiments(
        repo_root=repo_root,
        cache_dir=cfg.cache_dir,
        corpus=loaded_corpus,
        automut_path=automut_path,
        n_jobs=jobs,
        output_file=out_path,
    )
    typer.echo(f"Completed {len(results)} trials -> {out_path}")


@experiment_app.command("analyze")
def experiment_analyze(
    results_path: Annotated[
        Path | None, typer.Option("--results", help="Path to results.json.")
    ] = None,
    out: Annotated[Path | None, typer.Option("--out", help="Output summary.csv path.")] = None,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Aggregate experiment results.json into summary.csv with bootstrap intervals."""
    from otagate.experiments.analysis import generate_summary_csv

    repo_root = _resolve_repo_root(repo)
    in_path = results_path.resolve() if results_path else (repo_root / "results" / "results.json")
    if not in_path.is_file():
        typer.secho(f"Error: results file not found: {in_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    out_path = out.resolve() if out else (repo_root / "results" / "summary.csv")
    automut_path = repo_root / "golden" / "automut_screen.json"

    with open(in_path, encoding="utf-8") as f:
        results = json.load(f)
    df = generate_summary_csv(results, automut_path=automut_path, output_csv=out_path)
    typer.echo(f"Wrote {len(df)} summary rows -> {out_path}")


@experiment_app.command("stream")
def experiment_stream(
    results_path: Annotated[
        Path | None, typer.Option("--results", help="Path to results.json.")
    ] = None,
    out: Annotated[Path | None, typer.Option("--out", help="Output stream.json path.")] = None,
    seed: Annotated[int, typer.Option("--seed", help="RNG seed for stream Monte Carlo.")] = 11,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Simulate a 100-release stream comparing tiered vs fixed budgets."""
    from otagate.experiments.stream import run_stream_simulation

    repo_root = _resolve_repo_root(repo)
    in_path = results_path.resolve() if results_path else (repo_root / "results" / "results.json")
    if not in_path.is_file():
        typer.secho(f"Error: results file not found: {in_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    out_path = out.resolve() if out else (repo_root / "results" / "stream.json")
    automut_path = repo_root / "golden" / "automut_screen.json"

    with open(in_path, encoding="utf-8") as f:
        results = json.load(f)
    summary = run_stream_simulation(
        results,
        automut_path=automut_path,
        rng_seed=seed,
        output_file=out_path,
    )
    typer.echo(json.dumps(summary, indent=2))


@experiment_app.command("sensitivity")
def experiment_sensitivity(
    out: Annotated[Path | None, typer.Option("--out", help="Output sensitivity.json path.")] = None,
    n_corpora: Annotated[
        int, typer.Option("--n-corpora", help="Number of independent corpora per size.")
    ] = 5,
    n_seeds: Annotated[int, typer.Option("--n-seeds", help="Seeds evaluated per fault.")] = 10,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """Run the corpus-size sensitivity study."""
    from otagate.experiments.sensitivity import run_sensitivity_study
    from otagate.sim.build import build_engine

    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    out_path = out.resolve() if out else (repo_root / "results" / "sensitivity.json")
    automut_path = repo_root / "golden" / "automut_screen.json"

    base_src = _get_git_file(repo_root, "baseline", "firmware/aeb/controller.py")
    engine_base = build_engine(base_src, cfg.cache_dir)
    res = run_sensitivity_study(
        repo_root=repo_root,
        cache_dir=cfg.cache_dir,
        engine_baseline=engine_base,
        automut_path=automut_path,
        n_corpora=n_corpora,
        n_seeds=n_seeds,
        output_file=out_path,
    )
    typer.echo(f"Sensitivity study complete -> {out_path} ({len(res['sizes'])} sizes)")


@releases_app.command("list")
def releases_list(
    base: Annotated[
        str, typer.Option("--base", help="Baseline reference to diff against.")
    ] = "baseline",
    fmt: Annotated[str, typer.Option("--format", help="Output format: text or json.")] = "text",
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
) -> None:
    """List release refs with changed architectural blocks and computed risk score."""
    from otagate.diff.astmap import ControllerASTMapper
    from otagate.diff.gitdiff import changed_files
    from otagate.risk.graph import ImpactGraph
    from otagate.risk.score import TierConfig, risk

    if fmt not in ("text", "json"):
        typer.secho(f"Configuration error: invalid format '{fmt}'", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=3)

    repo_root = _resolve_repo_root(repo)
    cfg = _load_configs(repo_root)
    base_sha = _check_git_ref(repo_root, base)

    mapper = ControllerASTMapper(cfg.blocks_yaml)
    graph = ImpactGraph(cfg.impact_graph_yaml)
    tier_cfg = TierConfig.from_yaml(cfg.tiers_yaml)

    rows: list[dict[str, Any]] = []
    for ref, sha, subject in list_release_refs(repo_root):
        cf = changed_files(repo_root, base=base_sha, head=sha)
        old_srcs: dict[str, str] = {}
        new_srcs: dict[str, str] = {}
        for fc in cf:
            if fc.path.endswith(".py"):
                old_srcs[fc.path] = _get_git_file(repo_root, base_sha, fc.path)
                new_srcs[fc.path] = _get_git_file(repo_root, sha, fc.path)
        map_res = mapper.map_changes(cf, old_srcs, new_srcs)
        risk_res = risk(
            blocks=map_res.blocks,
            graph=graph,
            tier_config=tier_cfg,
            unmapped=map_res.unmapped,
            is_non_functional=map_res.is_non_functional,
        )
        rows.append(
            {
                "ref": ref,
                "sha": sha[:12],
                "subject": subject,
                "blocks": sorted(map_res.blocks),
                "score": risk_res.score,
                "tier": risk_res.tier,
                "budget": risk_res.budget,
            }
        )

    if fmt == "json":
        typer.echo(json.dumps(rows, indent=2))
    else:
        typer.echo(f"{'Ref':<38} | {'SHA':<8} | {'Blocks':<20} | {'Score':<5} | {'Tier':<6}")
        typer.echo("-" * 88)
        for r in rows:
            blks = ",".join(r["blocks"]) if r["blocks"] else "none"
            typer.echo(
                f"{r['ref']:<38} | {r['sha'][:8]:<8} | {blks:<20} | "
                f"{r['score']:<5.1f} | Tier {r['tier']}"
            )


@app.command()
def doctor(
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
    corpus: Annotated[Path | None, typer.Option("--corpus", help="Corpus .npz path.")] = None,
    fix: Annotated[
        bool,
        typer.Option("--fix", help="Clear compile cache if corrupted and retry build."),
    ] = False,
) -> None:
    """Check environment health, git refs, configuration files, corpus, and Numba compile."""
    repo_root = _resolve_repo_root(repo)
    all_ok = True
    has_warn = False
    exit_err = 2

    def _report(ok: bool, name: str, detail: str) -> None:
        nonlocal all_ok
        label = "[PASS]" if ok else "[FAIL]"
        color = typer.colors.GREEN if ok else typer.colors.RED
        typer.secho(f"{label} {name:<24} {detail}", fg=color)
        if not ok:
            all_ok = False

    def _report_warn(name: str, detail: str) -> None:
        nonlocal has_warn
        has_warn = True
        typer.secho(f"[WARN] {name:<24} {detail}", fg=typer.colors.YELLOW)

    # 1. Python version
    py_ver = sys.version_info
    py_ok = py_ver >= (3, 11)
    _report(py_ok, "Python runtime", f"{py_ver.major}.{py_ver.minor}.{py_ver.micro}")

    # 2. Required dependencies (use distribution metadata to avoid heavy C-extension imports)
    missing_deps: list[str] = []
    versions_found: list[str] = []
    dep_dists = (
        ("numpy", "numpy"),
        ("numba", "numba"),
        ("scipy", "scipy"),
        ("sklearn", "scikit-learn"),
        ("pydantic", "pydantic"),
        ("yaml", "PyYAML"),
        ("typer", "typer"),
        ("fastapi", "fastapi"),
    )
    for mod_name, dist_name in dep_dists:
        try:
            v = importlib.metadata.version(dist_name)
            versions_found.append(f"{mod_name}={v}")
        except importlib.metadata.PackageNotFoundError:
            if importlib.util.find_spec(mod_name) is not None:
                versions_found.append(f"{mod_name}=ok")
            else:
                missing_deps.append(mod_name)
    _report(
        len(missing_deps) == 0,
        "Dependencies",
        ", ".join(versions_found) if not missing_deps else f"missing: {', '.join(missing_deps)}",
    )

    # 3. Git repository & baseline ref
    if is_shallow_repository(repo_root):
        _report(
            False,
            "Git history",
            "shallow clone detected; run: git fetch --unshallow",
        )
    else:
        _report(True, "Git history", "complete commit history (not shallow)")

    base_src = ""
    base_hash = ""
    release_refs = list_release_refs(repo_root)
    n_releases = len(release_refs)
    stale_refs = find_stale_release_refs(repo_root)
    res_git = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", "refs/tags/baseline^{commit}"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res_git.returncode == 0:
        base_sha = res_git.stdout.strip()
        res_src = subprocess.run(
            ["git", "show", "--end-of-options", f"{base_sha}:firmware/aeb/controller.py"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if res_src.returncode == 0:
            base_src = res_src.stdout
            base_hash = hashlib.sha256(base_src.encode("utf-8")).hexdigest()
            if n_releases > 0:
                _report(
                    True,
                    "Git repository",
                    f"baseline={base_sha[:8]}, release branches={n_releases}",
                )
            else:
                _report_warn(
                    "Git repository",
                    f"baseline={base_sha[:8]}, release branches=0; run: "
                    'git fetch origin "+refs/heads/release/*:refs/remotes/origin/release/*"',
                )
        else:
            _report(False, "Git repository", "baseline lacks firmware/aeb/controller.py")
    else:
        _report_warn("Baseline tag", "missing 'baseline' tag; run: git fetch origin tag baseline")
        if n_releases > 0:
            _report(True, "Release branches", f"release branches={n_releases}")
        else:
            _report_warn(
                "Release branches",
                "release branches=0; run: "
                'git fetch origin "+refs/heads/release/*:refs/remotes/origin/release/*"',
            )

    if stale_refs:
        stale_names = ", ".join(name for name, _, _ in stale_refs)
        _report_warn(
            "Stale release branches",
            f"local differs from origin on {len(stale_refs)} branch(es): {stale_names}; run: "
            'git fetch origin "+refs/heads/release/*:refs/remotes/origin/release/*"',
        )

    # 4. Config YAML files
    import yaml

    from otagate.corpus.corpus import Corpus
    from otagate.diff.astmap import ControllerASTMapper
    from otagate.gate.config import GateConfig
    from otagate.risk.graph import ImpactGraph
    from otagate.risk.score import TierConfig
    from otagate.sim.build import build_engine
    from otagate.sim.oracle import OracleConfig
    from otagate.sim.scenario import Scenario

    cfg = GateConfig.load_default(repo_root)
    cfg_ok = True
    cfg_detail = ""
    try:
        for p in (cfg.blocks_yaml, cfg.impact_graph_yaml, cfg.tiers_yaml, cfg.oracle_yaml):
            if not p.is_file():
                raise FileNotFoundError(f"Missing {p.name}")
            with open(p, encoding="utf-8") as f:
                yaml.safe_load(f)
        OracleConfig.load_default(cfg.oracle_yaml)
        TierConfig.from_yaml(cfg.tiers_yaml)
        ImpactGraph(cfg.impact_graph_yaml)
        ControllerASTMapper(cfg.blocks_yaml)
        cfg_detail = "blocks, impact_graph, tiers, oracle valid"
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
        cfg_ok = False
        cfg_detail = str(exc)
        exit_err = 3
    _report(cfg_ok, "Configuration YAMLs", cfg_detail)

    # 5. Corpus verification
    corpus_p = corpus.resolve() if corpus else (repo_root / "golden" / "corpus.npz")
    corp_ok = False
    corp_detail = ""
    loaded_corpus: Corpus | None = None
    if not corpus_p.is_file():
        corp_detail = f"missing {corpus_p} (run: otagate corpus build --out {corpus_p})"
        exit_err = 3
    else:
        try:
            loaded_corpus = Corpus.load(
                corpus_p, verify_baseline_hash=base_hash if base_hash else None
            )
            corp_ok = True
            corp_detail = f"{len(loaded_corpus)} scenarios at {corpus_p.name}"
        except (OSError, ValueError, KeyError) as exc:
            corp_detail = str(exc)
            exit_err = 3
    _report(corp_ok, "Scenario corpus", corp_detail)

    # 6. Numba compile & simulation check
    if fix:
        if cfg.cache_dir.is_dir():
            removed_entries = sorted(p.name for p in cfg.cache_dir.iterdir())
            shutil.rmtree(cfg.cache_dir)
            typer.secho(
                f"[FIX ] {'Numba cache':<24} removed {cfg.cache_dir} "
                f"({len(removed_entries)} entries)",
                fg=typer.colors.CYAN,
            )
        else:
            typer.secho(
                f"[FIX ] {'Numba cache':<24} no cache directory at {cfg.cache_dir}",
                fg=typer.colors.CYAN,
            )

    comp_ok = False
    comp_detail = ""
    if base_src:
        for attempt in range(2):
            try:
                eng = build_engine(base_src, cfg.cache_dir)
                if loaded_corpus is not None and len(loaded_corpus) > 0:
                    x0 = loaded_corpus.X[0]
                    s0 = int(loaded_corpus.S[0])
                    r0 = eng.run(Scenario.from_array(x0), s0, role=0)
                    overlap = abs(x0[5]) < 1.8
                    rg0 = 30.0 if not overlap else (r0.min_gap if not r0.collided else -r0.impact)
                    if abs(rg0 - float(loaded_corpus.rg[0])) > 1e-9:
                        raise RuntimeError(
                            f"Baseline simulation mismatch against corpus row 0: "
                            f"{rg0} != {loaded_corpus.rg[0]}"
                        )
                else:
                    scen = Scenario(50.0, 30.0, 0.5, 2.0, 0.7, 0.0, 0.1, 0.05)
                    eng.run(scen, 1, role=0)
                comp_ok = True
                comp_detail = f"engine compiled and verified (cache={cfg.cache_dir.name})"
                break
            except (OSError, RuntimeError, ImportError, ValueError) as exc:
                if fix and attempt == 0 and cfg.cache_dir.exists():
                    shutil.rmtree(cfg.cache_dir, ignore_errors=True)
                    continue
                comp_detail = str(exc)
                break
    else:
        comp_detail = "skipped (no baseline controller source)"
    _report(comp_ok, "Numba engine compile", comp_detail)

    if all_ok:
        if has_warn:
            typer.secho("Diagnostics completed with warnings.", fg=typer.colors.YELLOW)
        else:
            typer.secho("All diagnostics passed.", fg=typer.colors.GREEN)
        raise typer.Exit(code=0)

    typer.secho("One or more diagnostics failed.", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=exit_err)


@app.command()
def serve(
    host: Annotated[str, typer.Option("--host", help="Bind host address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind TCP port.")] = 8000,
    open_browser: Annotated[
        bool,
        typer.Option("--open", help="Open the UI URL in the default browser after startup."),
    ] = False,
    repo: Annotated[Path | None, typer.Option("--repo", help="Git repository root.")] = None,
    corpus: Annotated[Path | None, typer.Option("--corpus", help="Corpus .npz path.")] = None,
) -> None:
    """Start the OTA-Gate FastAPI REST/SSE server (uses committed local refs only)."""
    import uvicorn

    from otagate.service.api import create_app

    repo_root = _resolve_repo_root(repo)
    application = create_app(repo_root=repo_root, corpus_path=corpus)
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    if open_browser:
        target_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        url = f"http://{target_host}:{port}/"
        timer = threading.Timer(0.8, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run(application, host=host, port=port)


if __name__ == "__main__":
    app()
