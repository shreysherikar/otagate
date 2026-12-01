import { useEffect, useState } from "react";

import { fetchExperimentsSummary } from "../api/client";
import type { ExperimentSummaryResponse } from "../api/types";

export function ProofPage() {
  const [data, setData] = useState<ExperimentSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchExperimentsSummary()
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load experiment results");
      });
    return () => {
      active = false;
    };
  }, []);

  const rowsAt100 =
    data?.summary_rows.filter((r) => r.N === 100 && ["ours", "ours_wrongdiff", "boundary", "random", "search", "suite"].includes(r.method)) ??
    [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">Empirical Benchmark Results</h2>
          <span className="badge badge-neutral">Loaded from results/ artifacts</span>
        </div>
        <p style={{ margin: "0 0 12px" }}>
          All figures below are read directly from precomputed experiment outputs on disk (
          <code className="mono">results/summary.csv</code>,{" "}
          <code className="mono">results/stream.json</code>). Interactive live lockstep strategy
          racing is scheduled under Planned capabilities.
        </p>

        {error && <div className="alert alert-red">{error}</div>}
        {!data && !error && <div className="skeleton" />}

        {rowsAt100.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Fault Set</th>
                <th>Budget N</th>
                <th>Strategy</th>
                <th>Detection Rate</th>
                <th>95% Bootstrap Interval</th>
              </tr>
            </thead>
            <tbody>
              {rowsAt100.map((r) => (
                <tr key={`${r.set}-${r.N}-${r.method}`}>
                  <td className="mono">{r.set}</td>
                  <td>{r.N}</td>
                  <td className="mono">{r.method}</td>
                  <td>
                    <span
                      className={
                        r.rate >= 0.9
                          ? "badge badge-green"
                          : r.rate >= 0.5
                            ? "badge badge-amber"
                            : "badge badge-red"
                      }
                    >
                      {(r.rate * 100).toFixed(1)}%
                    </span>
                  </td>
                  <td className="mono">
                    [{(r.lo * 100).toFixed(1)}%, {(r.hi * 100).toFixed(1)}%]
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {data && (data.files ?? []).length > 0 && (
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>
            Result Artifact Provenance
          </h3>
          <table className="data-table">
            <thead>
              <tr>
                <th>File</th>
                <th>SHA-256</th>
                <th>Generated At</th>
              </tr>
            </thead>
            <tbody>
              {(data.files ?? []).map((f) => (
                <tr key={f.path}>
                  <td className="mono">{f.path}</td>
                  <td className="mono">{f.sha256.slice(0, 16)}...</td>
                  <td className="mono">{f.modified_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
