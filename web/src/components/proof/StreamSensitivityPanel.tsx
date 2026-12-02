import { useState } from "react";

import type { CoverageComparisonResponse } from "../../api/types";

interface StreamData {
  n_iterations: number;
  n_releases_per_stream: number;
  n_clean: number;
  n_faulty: number;
  policies: Record<
    string,
    {
      mean_total_runs: number;
      caught_rate: number;
    }
  >;
}

interface SensitivityEntry {
  all_faults_mean: number;
  all_faults_min: number;
  all_faults_max: number;
  rare_faults_mean: number;
  rare_faults_min: number;
  rare_faults_max: number;
}

interface SensitivityData {
  sizes: number[];
  n_corpora: number;
  n_seeds_per_fault: number;
  summary: Record<string, Record<string, SensitivityEntry>>;
}

interface StreamSensitivityPanelProps {
  stream: StreamData | null;
  sensitivity: SensitivityData | null;
  coverage: CoverageComparisonResponse | null;
  coverageError: string | null;
}

export function StreamSensitivityPanel({
  stream,
  sensitivity,
  coverage,
  coverageError,
}: StreamSensitivityPanelProps) {
  const [sensBudget, setSensBudget] = useState<"100" | "50">("100");

  const policyEntries = stream ? Object.entries(stream.policies) : [];
  const maxRuns = Math.max(...policyEntries.map(([, v]) => v.mean_total_runs), 1);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Release stream */}
      {stream && (
        <section className="card" aria-label="Release stream budget efficiency">
          <div className="card-header">
            <h2 className="card-title">Release Stream: Tiered vs Fixed Budgets</h2>
            <span className="badge badge-neutral">
              {stream.n_iterations} simulated release streams (project's own injected faults) × (
              {stream.n_clean} clean + {stream.n_faulty} faulty)
            </span>
          </div>

          <table className="data-table">
            <thead>
              <tr>
                <th>Policy</th>
                <th>Mean Total Runs / 100 Releases</th>
                <th>Faults Caught</th>
              </tr>
            </thead>
            <tbody>
              {policyEntries.map(([name, val]) => {
                const widthPct = Math.max(4, Math.round((val.mean_total_runs / maxRuns) * 100));
                return (
                  <tr key={name}>
                    <td className="mono">{name}</td>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <div className="progress-track" style={{ flex: 1, minWidth: 120 }} aria-hidden="true">
                          <div
                            className="progress-fill"
                            style={{
                              width: `${widthPct}%`,
                              background: name === "tiered" ? "var(--blue)" : "var(--text-muted)",
                            }}
                          />
                        </div>
                        <span className="mono">{val.mean_total_runs.toLocaleString()}</span>
                      </div>
                    </td>
                    <td>
                      <span
                        className={`mono badge ${
                          val.caught_rate >= 0.97 ? "badge-green" : "badge-amber"
                        }`}
                      >
                        {(val.caught_rate * 100).toFixed(2)}%
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {/* Corpus size sensitivity */}
      {sensitivity && (
        <section className="card" aria-label="Corpus size sensitivity">
          <div className="card-header">
            <h2 className="card-title">
              Corpus Size Sensitivity ({sensitivity.n_corpora} corpora × {sensitivity.n_seeds_per_fault}{" "}
              seeds)
            </h2>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                type="button"
                className={`btn btn-sm ${sensBudget === "100" ? "btn-primary" : ""}`}
                onClick={() => setSensBudget("100")}
              >
                Budget N=100
              </button>
              <button
                type="button"
                className={`btn btn-sm ${sensBudget === "50" ? "btn-primary" : ""}`}
                onClick={() => setSensBudget("50")}
              >
                Budget N=50
              </button>
            </div>
          </div>

          <table className="data-table">
            <thead>
              <tr>
                <th>Corpus Size</th>
                <th>All Faults Mean (Min–Max)</th>
                <th>Rare Faults Mean (Min–Max)</th>
              </tr>
            </thead>
            <tbody>
              {sensitivity.sizes.map((sz) => {
                const entry = sensitivity.summary[String(sz)]?.[sensBudget];
                if (!entry) return null;
                return (
                  <tr key={sz}>
                    <td className="mono">{sz}</td>
                    <td className="mono">
                      {(entry.all_faults_mean * 100).toFixed(1)}% (
                      {(entry.all_faults_min * 100).toFixed(1)}%–
                      {(entry.all_faults_max * 100).toFixed(1)}%)
                    </td>
                    <td className="mono">
                      {(entry.rare_faults_mean * 100).toFixed(1)}% (
                      {(entry.rare_faults_min * 100).toFixed(1)}%–
                      {(entry.rare_faults_max * 100).toFixed(1)}%)
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <p
            data-testid="corpus-size-note"
            style={{ margin: "10px 0 0", color: "var(--text-muted)" }}
          >
            Larger corpora give no further gain beyond about 1,500 scenarios; differences are
            within the observed ranges.
          </p>
        </section>
      )}

      {/* Coverage honesty */}
      <section className="card" aria-label="Coverage honesty comparison">
        <div className="card-header">
          <h2 className="card-title">Coverage Honesty: Near-Miss Concentration vs False-Activation Probes</h2>
          <span className="badge badge-neutral">MC/DC: not measured</span>
        </div>

        {coverageError && <div className="alert alert-amber">{coverageError}</div>}
        {!coverage && !coverageError && (
          <div role="status" aria-live="polite" data-testid="coverage-loading">
            <p style={{ margin: "0 0 8px", color: "var(--text-muted)" }}>
              Computing scenario coverage across 2 methods × 6 controller blocks × 20 seeds × 100 scenarios (~4 s on first request)...
            </p>
            <div className="skeleton" role="status" aria-label="Loading coverage comparison" />
          </div>
        )}

        {coverage && (
          <>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Random Sampling</th>
                  <th>OTA-Gate (ours)</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Operating-domain cell coverage (of 576)</td>
                  <td className="mono">
                    {((coverage.methods.random?.operating_domain_cell_coverage ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="mono">
                    {((coverage.methods.ours?.operating_domain_cell_coverage ?? 0) * 100).toFixed(1)}%
                  </td>
                </tr>
                <tr>
                  <td>Near-collision scenario share</td>
                  <td className="mono">
                    {((coverage.methods.random?.near_collision_scenarios ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="mono">
                    {((coverage.methods.ours?.near_collision_scenarios ?? 0) * 100).toFixed(1)}%
                  </td>
                </tr>
                <tr>
                  <td>Changed-code reach rate</td>
                  <td className="mono">
                    {((coverage.methods.random?.reach_changed_code ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="mono">
                    {((coverage.methods.ours?.reach_changed_code ?? 0) * 100).toFixed(1)}%
                  </td>
                </tr>
                <tr>
                  <td>False-activation (REQ-AEB-02) checks</td>
                  <td className="mono">
                    {((coverage.methods.random?.false_activation_checks ?? 0) * 100).toFixed(1)}%
                  </td>
                  <td className="mono">
                    {((coverage.methods.ours?.false_activation_checks ?? 0) * 100).toFixed(1)}%
                  </td>
                </tr>
              </tbody>
            </table>

            <p style={{ margin: "10px 0 0", color: "var(--text-muted)" }}>
              OTA-Gate concentrates runs in the collision boundary (~71% near-misses), checking the
              false-activation rule (REQ-AEB-02) in about 24% of runs compared with about 50% for
              uniform random sampling.
            </p>
          </>
        )}
      </section>
    </div>
  );
}
