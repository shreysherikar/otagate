import type { RiskEvent } from "../api/types";

interface RiskCardProps {
  risk: RiskEvent | null;
}

export function RiskCard({ risk }: RiskCardProps) {
  if (!risk) {
    return (
      <section className="card" aria-label="Risk score and budget">
        <div className="card-header">
          <h2 className="card-title">Risk Assessment</h2>
        </div>
        <p style={{ color: "var(--text-muted)", margin: 0 }}>
          Risk score and test tier will populate after impact analysis.
        </p>
      </section>
    );
  }

  const tierClass =
    risk.tier >= 2 ? "badge badge-red" : risk.tier === 1 ? "badge badge-amber" : "badge badge-green";

  const formulaText =
    risk.terms.length > 0
      ? `${risk.terms.map((t) => `${t.criticality}/${t.distance}`).join(" + ")} = ${risk.score.toFixed(1)}`
      : `${risk.score.toFixed(1)} (no safety-critical block modified)`;

  return (
    <section className="card" aria-label="Risk score and budget">
      <div className="card-header">
        <h2 className="card-title">Risk Assessment</h2>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className={tierClass}>Tier {risk.tier}</span>
          <span className="badge badge-neutral">Budget: {risk.budget} runs</span>
        </div>
      </div>

      <div style={{ marginBottom: 12 }}>
        <div style={{ color: "var(--text-muted)", marginBottom: 4 }}>Score formula:</div>
        <div className="mono" data-testid="risk-formula" style={{ fontSize: 18, fontWeight: 700 }}>
          {formulaText}
        </div>
      </div>

      {risk.terms.length > 0 && (
        <table className="data-table" style={{ marginBottom: 12 }}>
          <thead>
            <tr>
              <th>Requirement</th>
              <th>Block</th>
              <th>Criticality</th>
              <th>Distance</th>
              <th>Contribution</th>
            </tr>
          </thead>
          <tbody>
            {risk.terms.map((t) => (
              <tr key={`${t.requirement}-${t.via_block}`}>
                <td>{t.requirement}</td>
                <td className="mono">{t.via_block}</td>
                <td>{t.criticality}</td>
                <td>{t.distance}</td>
                <td className="mono">{t.contribution.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <p style={{ margin: 0, color: "var(--amber-text)", background: "var(--amber-soft)", padding: "8px 10px", borderRadius: 6 }}>
        Assumption: Weights and thresholds are placeholders for a real hazard analysis.
      </p>
    </section>
  );
}
