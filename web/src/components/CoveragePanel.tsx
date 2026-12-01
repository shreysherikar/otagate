import type { LiveCountersState } from "../state/gateReducer";

interface CoveragePanelProps {
  coverage: LiveCountersState;
}

export function CoveragePanel({ coverage }: CoveragePanelProps) {
  const total = Math.max(1, coverage.runs);
  const rows = [
    {
      label: "Near-miss replays",
      count: coverage.near_miss_replays,
      pct: Math.round((coverage.near_miss_replays / total) * 100),
      text: `${coverage.near_miss_replays} / ${coverage.runs}`,
    },
    {
      label: "False-activation probes",
      count: coverage.false_activation_probes,
      pct: Math.round((coverage.false_activation_probes / total) * 100),
      text: `${coverage.false_activation_probes} / ${coverage.runs}`,
    },
    {
      label: "Fresh samples",
      count: coverage.fresh_samples,
      pct: Math.round((coverage.fresh_samples / total) * 100),
      text: `${coverage.fresh_samples} / ${coverage.runs}`,
    },
    {
      label: "REQ-AEB-01 applicable (|lat| < 1.8 m)",
      count: coverage.req01_checked,
      pct: Math.round((coverage.req01_checked / total) * 100),
      text: `${coverage.req01_checked} / ${coverage.runs}`,
    },
    {
      label: "REQ-AEB-02 applicable (coasting clear)",
      count: coverage.req02_checked,
      pct: Math.round((coverage.req02_checked / total) * 100),
      text: `${coverage.req02_checked} / ${coverage.runs}`,
    },
    {
      label: "Operating domain cells visited",
      count: coverage.cellsVisitedCount,
      pct: Math.round((coverage.cellsVisitedCount / 576) * 100),
      text: coverage.operating_domain_cells,
    },
  ];

  return (
    <section className="card" aria-label="Operating domain and requirement coverage">
      <div className="card-header">
        <h2 className="card-title">Coverage Summary</h2>
        <span className="badge badge-neutral">MC/DC: {coverage.mc_dc}</span>
      </div>
      <table className="data-table">
        <thead>
          <tr>
            <th>Metric</th>
            <th style={{ width: "36%" }}>Distribution</th>
            <th>Count</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <td>{row.label}</td>
              <td>
                <div className="progress-track" aria-hidden="true">
                  <div
                    className="progress-fill"
                    style={{ width: `${Math.min(100, Math.max(0, row.pct))}%` }}
                  />
                </div>
              </td>
              <td className="mono">
                {row.text} ({row.pct}%)
              </td>
            </tr>
          ))}
          <tr>
            <td>MC/DC structural coverage</td>
            <td>
              <span style={{ color: "var(--text-muted)" }}>Not measured in this prototype</span>
            </td>
            <td className="mono">{coverage.mc_dc}</td>
          </tr>
        </tbody>
      </table>
    </section>
  );
}
