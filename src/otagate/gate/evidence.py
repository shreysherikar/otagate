"""Evidence pack generation and self-contained HTML report writer."""

import hashlib
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np

from otagate.gate.shrink import ShrunkResult
from otagate.service.schemas import CoverageDict, RunEvent


def compute_file_hash(path: Path) -> str:
    """Compute SHA-256 fingerprint of a file if it exists."""
    if not path.exists():
        return "not-found"
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def reproducible_gate_refs(
    base_ref: str,
    head_ref: str,
    base_sha: str,
    head_sha: str,
    pr_head_sha: str | None = None,
) -> tuple[str, str, str, str]:
    """Return reproducible ``(base_ref, base_sha, head_ref, head_sha)`` valid outside CI.

    In pull-request CI checkouts ``--head`` can be literal ``HEAD`` or the ephemeral PR merge
    commit, neither of which resolves cleanly on a fresh clone. When ``pr_head_sha`` is known,
    prefer it for the candidate ref/SHA; otherwise replace symbolic ``HEAD`` or ``refs/pull/*``
    refs with their resolved commit SHAs while preserving normal branch and tag names.
    """
    base_clean = base_ref.strip()
    if (
        base_clean.upper() == "HEAD"
        or base_clean.upper().startswith(("HEAD~", "HEAD^"))
        or base_clean.startswith("refs/pull/")
    ):
        repro_base = base_sha
    else:
        repro_base = base_clean or base_sha

    head_clean = head_ref.strip()
    pr_head_clean = pr_head_sha.strip() if pr_head_sha else ""
    if pr_head_clean:
        repro_head = pr_head_clean
        repro_head_sha = pr_head_clean
    elif (
        head_clean.upper() == "HEAD"
        or head_clean.upper().startswith(("HEAD~", "HEAD^"))
        or head_clean.startswith("refs/pull/")
    ):
        repro_head = head_sha
        repro_head_sha = head_sha
    else:
        repro_head = head_clean or head_sha
        repro_head_sha = head_sha

    return repro_base, base_sha, repro_head, repro_head_sha


def generate_trace_plot_svg(
    trace_base: dict[str, Any],
    trace_cand: dict[str, Any],
    title: str = "Counterexample Kinematics",
) -> str:
    """Generate inline SVG plot comparing baseline and candidate traces."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 1, figsize=(9, 8), sharex=True)

    tb = trace_base["t"]
    tc = trace_cand["t"]

    # 1. Speeds
    ax0 = axes[0]
    ax0.plot(tb, trace_base["ego_v"] * 3.6, "b-", label="Baseline Ego Speed (km/h)", linewidth=1.8)
    ax0.plot(
        tc, trace_cand["ego_v"] * 3.6, "r--", label="Candidate Ego Speed (km/h)", linewidth=1.8
    )
    ax0.plot(tb, trace_base["lead_v"] * 3.6, "k:", label="Lead Speed (km/h)", linewidth=1.2)
    ax0.set_ylabel("Speed (km/h)")
    ax0.set_title(title, fontsize=12, fontweight="bold")
    ax0.grid(True, linestyle="--", alpha=0.6)
    ax0.legend(loc="upper right", framealpha=0.9)

    # 2. Gap
    ax1 = axes[1]
    ax1.plot(tb, trace_base["gap"], "b-", label="Baseline Gap (m)", linewidth=1.8)
    ax1.plot(tc, trace_cand["gap"], "r--", label="Candidate Gap (m)", linewidth=1.8)
    ax1.axhline(0.0, color="crimson", linestyle=":", label="Collision Threshold (0m)")
    ax1.set_ylabel("Inter-vehicle Gap (m)")
    ax1.grid(True, linestyle="--", alpha=0.6)
    ax1.legend(loc="upper right", framealpha=0.9)

    # 3. Deceleration
    ax2 = axes[2]
    ax2.plot(
        tb, trace_base["decel_applied"], "b-", label="Baseline Decel Applied (m/s²)", linewidth=1.8
    )
    ax2.plot(
        tc,
        trace_cand["decel_applied"],
        "r--",
        label="Candidate Decel Applied (m/s²)",
        linewidth=1.8,
    )
    ax2.set_xlabel("Time (s)")
    ax2.set_ylabel("Deceleration (m/s²)")
    ax2.grid(True, linestyle="--", alpha=0.6)
    ax2.legend(loc="upper right", framealpha=0.9)

    plt.tight_layout()

    buf = io.StringIO()
    plt.savefig(buf, format="svg", bbox_inches="tight", metadata={"Date": None, "Creator": None})
    plt.close(fig)
    svg_val = buf.getvalue()
    svg_val = re.sub(r"<metadata>.*?</metadata>", "", svg_val, flags=re.DOTALL)
    svg_val = re.sub(r'xmlns:xlink="http://[^"]+"', "", svg_val)
    svg_val = re.sub(r'xmlns="http://[^"]+"', "", svg_val)
    svg_val = re.sub(r"https?://[^\s\"'<>]+", "", svg_val)
    return svg_val


def write_evidence_pack(
    evidence_dir: Path,
    base_ref: str,
    head_ref: str,
    base_sha: str,
    head_sha: str,
    seed: int,
    verdict: str,
    tier: int,
    budget: int,
    risk_score: float,
    risk_terms: list[dict[str, Any]],
    diff_files: list[dict[str, Any]],
    unified_patch_text: str,
    impact_data: dict[str, Any],
    coverage_dict: CoverageDict,
    run_events: list[RunEvent],
    counterexamples: list[dict[str, Any]],
    corpus_hash: str,
    config_paths: dict[str, Path],
    oracle_thresholds: dict[str, float],
    pr_base_sha: str | None = None,
    pr_head_sha: str | None = None,
) -> None:
    """Generate and write complete self-contained evidence pack."""
    evidence_dir.mkdir(parents=True, exist_ok=True)

    # 1. verdict.json
    first_failure = None
    if counterexamples:
        first_failure = counterexamples[0].get("run")

    verdict_data = {
        "verdict": verdict,
        "tier": tier,
        "budget": budget,
        "runs": len(run_events),
        "first_failure_run": first_failure,
        "risk_score": risk_score,
        "risk_terms": risk_terms,
        "coverage": coverage_dict.model_dump(),
        "oracle_thresholds": oracle_thresholds,
        "assumptions": [
            "Kinematic longitudinal plant dynamics with transport delay buffer and jerk rate limit.",
            "Radar sensor modeled with Gaussian range and range-rate noise and packet dropout probability.",
            "Safety requirements evaluate collision prevention (REQ-AEB-01) and false activation resistance (REQ-AEB-02).",
            "GO indicates no regression counterexample detected within budget; does not constitute proof of the absence of defects.",
        ],
    }
    with open(evidence_dir / "verdict.json", "w", encoding="utf-8") as f:
        json.dump(verdict_data, f, indent=2)

    # 2. diff.patch
    with open(evidence_dir / "diff.patch", "w", encoding="utf-8") as f:
        f.write(unified_patch_text)

    # 3. impact.json
    with open(evidence_dir / "impact.json", "w", encoding="utf-8") as f:
        json.dump(impact_data, f, indent=2)

    # 4. runs.jsonl
    with open(evidence_dir / "runs.jsonl", "w", encoding="utf-8") as f:
        f.writelines(r.model_dump_json() + "\n" for r in run_events)

    # 5. counterexamples/<n>/
    ce_root = evidence_dir / "counterexamples"
    ce_root.mkdir(parents=True, exist_ok=True)

    svg_plots: list[tuple[int, str]] = []

    for idx, ce in enumerate(counterexamples, 1):
        ce_dir = ce_root / str(idx)
        ce_dir.mkdir(parents=True, exist_ok=True)

        # scenario.json
        ce_info = {
            "index": idx,
            "run": ce.get("run", idx),
            "seed": ce["seed"],
            "source": ce.get("source", "unknown"),
            "scenario": ce["scenario"],
            "baseline": ce.get("baseline", {}),
            "candidate": ce.get("candidate", {}),
            "coast": ce.get("coast", {}),
            "violated": True,
        }
        with open(ce_dir / "scenario.json", "w", encoding="utf-8") as f:
            json.dump(ce_info, f, indent=2)

        # NPZ traces
        tb = ce.get("trace_baseline")
        tc = ce.get("trace_candidate")
        tn = ce.get("trace_coast")

        if tb is not None:
            np.savez(ce_dir / "baseline.npz", **tb)
        if tc is not None:
            np.savez(ce_dir / "candidate.npz", **tc)
        if tn is not None:
            np.savez(ce_dir / "coast.npz", **tn)

        # SVG plot
        if tb is not None and tc is not None:
            plot_title = f"Counterexample #{idx} (Run {ce.get('run', idx)}: {ce.get('source', '')})"
            svg_text = generate_trace_plot_svg(tb, tc, title=plot_title)
            with open(ce_dir / "plot.svg", "w", encoding="utf-8") as f:
                f.write(svg_text)
            svg_plots.append((idx, svg_text))

        # Shrunk counterexample
        shrunk_res: ShrunkResult | None = ce.get("shrunk_result")
        if shrunk_res is not None:
            with open(ce_dir / "shrunk.json", "w", encoding="utf-8") as f:
                json.dump(shrunk_res.to_dict(), f, indent=2)

    # 6. provenance.json
    provenance_data: dict[str, Any] = {
        "otagate_version": "0.1.0",
        "python_version": sys.version,
        "numpy_version": np.__version__,
        "base_ref": base_ref,
        "head_ref": head_ref,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "seed": seed,
        "corpus_hash": corpus_hash,
        "config_hashes": {name: compute_file_hash(p) for name, p in config_paths.items()},
    }
    if pr_base_sha:
        provenance_data["pr_base_sha"] = pr_base_sha
    if pr_head_sha:
        provenance_data["pr_head_sha"] = pr_head_sha
    with open(evidence_dir / "provenance.json", "w", encoding="utf-8") as f:
        json.dump(provenance_data, f, indent=2)

    # 7. REPRODUCE.md
    repro_base, repro_base_sha, repro_head, repro_head_sha = reproducible_gate_refs(
        base_ref, head_ref, base_sha, head_sha, pr_head_sha=pr_head_sha
    )
    reproduce_lines = [
        f"# Reproduction Guide for Evidence Pack: {evidence_dir.name}",
        "",
        f"**Base Revision:** `{repro_base}` (`{repro_base_sha[:8]}`)",
        f"**Head Revision:** `{repro_head}` (`{repro_head_sha[:8]}`)",
        f"**RNG Seed:** `{seed}`",
        f"**Verdict:** `{verdict}`",
        "",
    ]
    if verdict == "GO" or not counterexamples:
        reproduce_lines.extend(
            [
                "## Reproduce Gate Run",
                "```bash",
                f"otagate gate --base {repro_base} --head {repro_head} --seed {seed}",
                "```",
            ]
        )
    else:
        reproduce_lines.append("## Replay Counterexamples")
        for idx in range(1, len(counterexamples) + 1):
            reproduce_lines.extend(
                [
                    f"### Replay Counterexample #{idx}",
                    "```bash",
                    f"otagate replay evidence/{evidence_dir.name} --counterexample {idx}",
                    "```",
                ]
            )
        reproduce_lines.extend(
            [
                "",
                "## Programmatic Replay Verification",
                "```python",
                "from otagate.gate.replay import replay",
                f"res = replay('evidence/{evidence_dir.name}', counterexample_index=1)",
                "assert res.success",
                "print(res.status)  # REPRODUCED",
                "```",
            ]
        )
    with open(evidence_dir / "REPRODUCE.md", "w", encoding="utf-8") as f:
        f.write("\n".join(reproduce_lines) + "\n")

    # 8. report.html (Single self-contained HTML file)
    report_html = build_report_html(
        verdict=verdict,
        base_ref=repro_base,
        head_ref=repro_head,
        base_sha=repro_base_sha,
        head_sha=repro_head_sha,
        tier=tier,
        budget=budget,
        risk_score=risk_score,
        risk_terms=risk_terms,
        diff_files=diff_files,
        unified_patch_text=unified_patch_text,
        impact_data=impact_data,
        coverage=coverage_dict,
        counterexamples=counterexamples,
        svg_plots=svg_plots,
        evidence_dir_name=evidence_dir.name,
        seed=seed,
        pr_head_sha=pr_head_sha,
    )
    with open(evidence_dir / "report.html", "w", encoding="utf-8") as f:
        f.write(report_html)


def build_report_html(
    verdict: str,
    base_ref: str,
    head_ref: str,
    base_sha: str,
    head_sha: str,
    tier: int,
    budget: int,
    risk_score: float,
    risk_terms: list[dict[str, Any]],
    diff_files: list[dict[str, Any]],
    unified_patch_text: str,
    impact_data: dict[str, Any],
    coverage: CoverageDict,
    counterexamples: list[dict[str, Any]],
    svg_plots: list[tuple[int, str]],
    evidence_dir_name: str,
    seed: int = 1,
    pr_head_sha: str | None = None,
) -> str:
    """Render self-contained HTML report with inline styles and inline SVG."""
    repro_base, repro_base_sha, repro_head, repro_head_sha = reproducible_gate_refs(
        base_ref, head_ref, base_sha, head_sha, pr_head_sha=pr_head_sha
    )
    verdict_color = "#2e7d32" if verdict == "GO" else "#c62828"
    verdict_bg = "#e8f5e9" if verdict == "GO" else "#ffebee"

    # Format diff lines with simple inline CSS coloring
    diff_lines_html = []
    for line in unified_patch_text.splitlines():
        escaped = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if line.startswith("+") and not line.startswith("+++"):
            diff_lines_html.append(f'<span class="diff-add">{escaped}</span>')
        elif line.startswith("-") and not line.startswith("---"):
            diff_lines_html.append(f'<span class="diff-del">{escaped}</span>')
        elif line.startswith("@@"):
            diff_lines_html.append(f'<span class="diff-hunk">{escaped}</span>')
        else:
            diff_lines_html.append(f"<span>{escaped}</span>")
    diff_block = "\n".join(diff_lines_html)

    # Risk terms rows
    risk_rows = []
    for t in risk_terms:
        risk_rows.append(
            f"<tr><td><code>{t['requirement']}</code></td>"
            f"<td>{t['criticality']}</td>"
            f"<td>{t['distance']}</td>"
            f"<td><code>{t.get('via_block', '')}</code></td>"
            f"<td>{t['contribution']:.2f}</td></tr>"
        )
    risk_table_body = (
        "\n".join(risk_rows)
        if risk_rows
        else "<tr><td colspan='5'>No safety requirements impacted (score 0.0)</td></tr>"
    )

    # Counterexamples section
    ce_sections = []
    for idx, ce in enumerate(counterexamples, 1):
        sc = ce["scenario"]
        sc_cells = "".join(f"<tr><td><code>{k}</code></td><td>{v}</td></tr>" for k, v in sc.items())
        plot_html = ""
        for p_idx, svg in svg_plots:
            if p_idx == idx:
                # Extract pure svg element from svg string
                svg_start = svg.find("<svg")
                if svg_start != -1:
                    svg_clean = svg[svg_start:]
                    # Strip XML namespace URLs for pure offline HTML5 embedding
                    svg_clean = re.sub(r'xmlns:xlink="http://[^"]+"', "", svg_clean)
                    svg_clean = re.sub(r'xmlns="http://[^"]+"', "", svg_clean)
                    svg_clean = re.sub(r"http://www\.w3\.org/[^\"'\s>]+", "", svg_clean)
                    plot_html = f"<div class='plot-container'>{svg_clean}</div>"
                break

        shrunk_html = ""
        shrunk_res: ShrunkResult | None = ce.get("shrunk_result")
        if shrunk_res is not None:
            shrunk_dict = shrunk_res.to_dict()
            nec_params = (
                ", ".join(f"<code>{p}</code>" for p in shrunk_dict["necessary_parameters"])
                or "none"
            )
            shrunk_html = (
                f"<div class='shrunk-box'>"
                f"<h4>Simplified Counterexample (Heuristic Shrinker)</h4>"
                f"<p><strong>Necessary Parameters:</strong> {nec_params}</p>"
                f"<p><em>{shrunk_dict['note']} ({shrunk_dict['evaluations']} evaluations)</em></p>"
                f"</div>"
            )

        ce_sections.append(
            f"<div class='card'>"
            f"<h3>Counterexample #{idx} (Run {ce.get('run', idx)} &mdash; {ce.get('source', '')})</h3>"
            f"<p><strong>Seed:</strong> <code>{ce['seed']}</code></p>"
            f"<div class='grid-2'>"
            f"<div><table><thead><tr><th>Parameter</th><th>Value</th></tr></thead><tbody>{sc_cells}</tbody></table></div>"
            f"<div>{shrunk_html}</div>"
            f"</div>"
            f"{plot_html}"
            f"</div>"
        )
    ce_html = (
        "\n".join(ce_sections)
        if ce_sections
        else "<p class='clean-note'>No counterexamples detected. No violation of REQ-AEB-01 or REQ-AEB-02 found within this budget.</p>"
    )
    repro_command_block = (
        f"otagate gate --base {repro_base} --head {repro_head} --seed {seed}"
        if verdict == "GO" or not counterexamples
        else "\n".join(
            f"otagate replay evidence/{evidence_dir_name} --counterexample {idx}"
            for idx in range(1, len(counterexamples) + 1)
        )
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OTA-Gate Evidence Report &mdash; {repro_head}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.5; color: #1f2937; background: #f9fafb; margin: 0; padding: 24px; }}
  .container {{ max-width: 1040px; margin: 0 auto; background: #ffffff; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); padding: 32px; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #e5e7eb; padding-bottom: 20px; margin-bottom: 24px; }}
  .verdict-badge {{ font-size: 24px; font-weight: 800; padding: 8px 24px; border-radius: 6px; color: {verdict_color}; background: {verdict_bg}; border: 2px solid {verdict_color}; }}
  h1, h2, h3, h4 {{ color: #111827; margin-top: 0; }}
  h2 {{ border-bottom: 1px solid #e5e7eb; padding-bottom: 8px; margin-top: 32px; font-size: 20px; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 24px; background: #f3f4f6; padding: 16px; border-radius: 6px; }}
  .meta-item {{ font-size: 13px; }}
  .meta-label {{ color: #6b7280; font-weight: 600; text-transform: uppercase; font-size: 11px; margin-bottom: 4px; }}
  .meta-val {{ font-size: 15px; font-weight: 600; color: #111827; font-family: monospace; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0 20px 0; font-size: 14px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 12px; text-align: left; }}
  th {{ background: #f9fafb; font-weight: 600; color: #374151; }}
  .diff-pre {{ background: #1e1e1e; color: #d4d4d4; padding: 16px; border-radius: 6px; overflow-x: auto; max-height: 380px; font-family: Consolas, monospace; font-size: 12px; }}
  .diff-add {{ color: #4ade80; display: block; }}
  .diff-del {{ color: #f87171; display: block; }}
  .diff-hunk {{ color: #60a5fa; display: block; }}
  .card {{ border: 1px solid #e5e7eb; border-radius: 6px; padding: 20px; margin-bottom: 24px; background: #ffffff; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
  .shrunk-box {{ background: #fef3c7; border: 1px solid #fde68a; border-radius: 6px; padding: 16px; font-size: 13px; }}
  .shrunk-box h4 {{ color: #92400e; margin-bottom: 8px; }}
  .plot-container {{ margin-top: 16px; text-align: center; overflow-x: auto; }}
  .plot-container svg {{ max-width: 100%; height: auto; }}
  .assumptions {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px; padding: 16px; font-size: 13px; color: #1e40af; margin-top: 24px; }}
  .clean-note {{ color: #15803d; font-weight: 600; background: #dcfce7; padding: 12px; border-radius: 6px; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div>
      <h1>OTA-Gate Safety Gate Report</h1>
      <div style="color: #6b7280; font-size: 14px;">Evidence ID: <code>{evidence_dir_name}</code></div>
    </div>
    <div class="verdict-badge">{verdict}</div>
  </div>

  <div class="meta-grid">
    <div class="meta-item"><div class="meta-label">Base Ref</div><div class="meta-val">{repro_base} ({repro_base_sha[:8]})</div></div>
    <div class="meta-item"><div class="meta-label">Candidate Head Ref</div><div class="meta-val">{repro_head} ({repro_head_sha[:8]})</div></div>
    <div class="meta-item"><div class="meta-label">Risk Score / Tier</div><div class="meta-val">{risk_score:.1f} (Tier {tier})</div></div>
    <div class="meta-item"><div class="meta-label">Scenario Budget</div><div class="meta-val">{budget} runs</div></div>
  </div>

  <h2>1. Source Diff &amp; Architectural Impact</h2>
  <p>Changed Files: <strong>{len(diff_files)}</strong> | Touched Blocks: <strong>{", ".join(impact_data.get("blocks", [])) or "None (Non-functional)"}</strong></p>
  <div class="diff-pre">{diff_block}</div>

  <h3>Safety Impact Risk Breakdown</h3>
  <table>
    <thead><tr><th>Requirement</th><th>Criticality</th><th>Graph Distance</th><th>Via Block</th><th>Contribution</th></tr></thead>
    <tbody>{risk_table_body}</tbody>
  </table>

  <h2>2. Counterexamples &amp; Dynamic Traces</h2>
  {ce_html}

  <h2>3. Test Domain &amp; Safety Coverage</h2>
  <table>
    <tbody>
      <tr><td>Total Scenario Runs Executed</td><td><strong>{coverage.runs}</strong> of {budget} budget</td></tr>
      <tr><td>Baseline Near-Miss Replays</td><td><strong>{coverage.near_miss_replays}</strong></td></tr>
      <tr><td>False-Activation Probes</td><td><strong>{coverage.false_activation_probes}</strong></td></tr>
      <tr><td>Fresh Diverse Exploration Samples</td><td><strong>{coverage.fresh_samples}</strong></td></tr>
      <tr><td>Candidate Behaviour Discrepancies</td><td><strong>{coverage.behaviour_differed_from_baseline}</strong></td></tr>
      <tr><td>REQ-AEB-01 Applicable Trials (|lat| &lt; 1.8m)</td><td><strong>{coverage.req01_checked}</strong></td></tr>
      <tr><td>REQ-AEB-02 Applicable Trials (Coasting Safe)</td><td><strong>{coverage.req02_checked}</strong></td></tr>
      <tr><td>Operating Domain Cells Visited</td><td><strong>{coverage.operating_domain_cells}</strong></td></tr>
      <tr><td>MC/DC Code Coverage</td><td><em>{coverage.mc_dc}</em></td></tr>
    </tbody>
  </table>

  <h2>4. Reproduction Commands</h2>
  <pre style="background: #f3f4f6; padding: 12px; border-radius: 6px; font-size: 13px;"><code>{repro_command_block}</code></pre>

  <div class="assumptions">
    <strong>Model Assumptions &amp; Verification Scope:</strong>
    <ul>
      <li>Longitudinal kinematic point-mass simulation with fixed actuator transport delay (configured constant, not calibrated against a real vehicle) and jerk rate limit.</li>
      <li>Sensor model incorporates Gaussian noise and stochastic dropout probability over straight-path ODD.</li>
      <li>Differential oracle checks collision avoidance (REQ-AEB-01) and false activation resistance (REQ-AEB-02).</li>
      <li>A <code>GO</code> verdict signifies that no behavioral regression was found within the allocated scenario budget. It does not constitute formal proof of the absence of defects.</li>
    </ul>
  </div>
</div>
</body>
</html>
"""
