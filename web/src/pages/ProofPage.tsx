import { useEffect, useState } from "react";

import { fetchCoverageComparison, fetchExperimentsSummary } from "../api/client";
import type { CoverageComparisonResponse, ExperimentSummaryResponse } from "../api/types";
import { ControlsTablePanel } from "../components/proof/ControlsTablePanel";
import { DetectionBudgetChart } from "../components/proof/DetectionBudgetChart";
import { LiveRacePanel } from "../components/proof/LiveRacePanel";
import { StreamSensitivityPanel } from "../components/proof/StreamSensitivityPanel";

interface ProofPageProps {
  reducedMotion: boolean;
}

export function ProofPage({ reducedMotion }: ProofPageProps) {
  const [data, setData] = useState<ExperimentSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [coverage, setCoverage] = useState<CoverageComparisonResponse | null>(null);
  const [coverageError, setCoverageError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchExperimentsSummary()
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load experiment results");
      });

    fetchCoverageComparison()
      .then((res) => {
        if (active) setCoverage(res);
      })
      .catch((err) => {
        if (active) setCoverageError(err instanceof Error ? err.message : "Failed to load coverage");
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <LiveRacePanel
        reducedMotion={reducedMotion}
        summaryRows={data?.summary_rows ?? []}
        nonRareSummary={data?.non_rare_summary ?? []}
        faultStats={data?.fault_stats ?? {}}
      />

      {error && <div className="alert alert-red">{error}</div>}
      {!data && !error && (
        <section className="card">
          <div className="skeleton" />
        </section>
      )}

      {data && (
        <>
          <DetectionBudgetChart rows={data.summary_rows} />
          <ControlsTablePanel rows={data.summary_rows} />
          <StreamSensitivityPanel
            stream={data.stream as never}
            sensitivity={data.sensitivity as never}
            coverage={coverage}
            coverageError={coverageError}
          />

          {(data.files ?? []).length > 0 && (
            <section className="card" aria-label="Experiment artifact provenance">
              <div className="card-header">
                <h2 className="card-title">Result Artifact Provenance</h2>
                <span className="badge badge-neutral">Loaded read-only from results/</span>
              </div>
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
                      <td className="mono" title={f.sha256}>
                        {f.sha256.slice(0, 16)}...
                      </td>
                      <td className="mono">{f.modified_at}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}
    </div>
  );
}
