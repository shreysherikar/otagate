import { useEffect, useState } from "react";

import { fetchLimitationsHtml, fetchStatus } from "../api/client";
import type { StatusResponse } from "../api/types";

const HONEST_IMPLEMENTED = [
  "Longitudinal kinematic AEB plant and sensor noise simulator (25 Hz updates, actuator delay and jerk limit)",
  "Git ref diff extraction and Python AST block mapping with fail-safe escalation for unmapped safety edits",
  "Declarative YAML safety impact graph and criticality-weighted risk tier budgeting",
  "6,000-scenario baseline corpus with near-miss replay, false-activation probe, and reach-filtered sampling",
  "Differential safety oracle evaluating REQ-AEB-01 (collision mitigation) and REQ-AEB-02 (no false activation)",
  "Self-contained HTML evidence pack, heuristic counterexample shrinker, and offline SHA-based replay verification",
  "Typer CLI, FastAPI REST/SSE service, and offline React single-page interface",
  "Live lockstep strategy race, 40-seed detection distribution, and saved benchmark/control visualizations",
];

const HONEST_PLANNED = [
  "CARLA simulator adapter backend (not built; kinematic model only)",
  "Real production ECU C/AUTOSAR integration (Python/Numba demonstrator firmware only)",
  "Structural MC/DC coverage instrumentation (currently reported as not measured)",
  "Second ADAS/AD vehicle feature beyond AEB",
  "Empirical defect-history calibration for impact graph risk weights and tier thresholds",
];

const HONEST_LIMITATIONS = [
  "Simulated: kinematic AEB model (not CARLA). Lateral geometry is represented as a scalar offset parameter.",
  "A GO verdict means 'no regression found within this budget', never proof of the absence of defects.",
  "Impact graph risk weights and tier thresholds are placeholders for a hazard analysis (assumption).",
  "Differential oracle detects behavioural regressions relative to baseline and cannot detect defects shared identically by both revisions.",
  "The diff determines the test tier budget, not which scenarios fail; scenario selection relies on baseline near-miss replays, probes, and fresh draws.",
  "Security constraint: the gate compiles and executes repository controller code; only verified local repository refs are permitted.",
];

function extractBodyFragment(rawHtml: string): string {
  try {
    const parsed = new DOMParser().parseFromString(rawHtml, "text/html");
    return parsed.body?.innerHTML || rawHtml;
  } catch {
    return rawHtml;
  }
}

export function StatusPage() {
  const [statusData, setStatusData] = useState<StatusResponse | null>(null);
  const [limitsHtml, setLimitsHtml] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchStatus()
      .then((res) => {
        if (active) setStatusData(res);
      })
      .catch(() => {
        if (active) setStatusData(null);
      });
    fetchLimitationsHtml()
      .then((html) => {
        if (active) setLimitsHtml(extractBodyFragment(html));
      })
      .catch(() => {
        if (active) setLimitsHtml(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const implemented = statusData?.implemented ?? HONEST_IMPLEMENTED;
  const planned = statusData?.planned ?? HONEST_PLANNED;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="grid-2">
        <section className="card" aria-label="Implemented capabilities">
          <div className="card-header">
            <h2 className="card-title">Implemented</h2>
            <span className="badge badge-green">Available in prototype</span>
          </div>
          <ul>
            {implemented.map((item) => (
              <li key={item} style={{ marginBottom: 6 }}>
                {item}
              </li>
            ))}
          </ul>
        </section>

        <section className="card" aria-label="Planned capabilities">
          <div className="card-header">
            <h2 className="card-title">Planned (Not Implemented)</h2>
            <span className="badge badge-amber">Out of current scope</span>
          </div>
          <ul>
            {planned.map((item) => (
              <li key={item} style={{ marginBottom: 6 }}>
                {item}
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="card" aria-label="Model limitations and assumptions">
        <div className="card-header">
          <h2 className="card-title">Limitations &amp; Assumptions</h2>
          <span className="badge badge-neutral">Simulated: kinematic AEB model (not CARLA)</span>
        </div>
        {limitsHtml ? (
          <div dangerouslySetInnerHTML={{ __html: limitsHtml }} />
        ) : (
          <ul>
            {HONEST_LIMITATIONS.map((lim) => (
              <li key={lim} style={{ marginBottom: 6 }}>
                {lim}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
