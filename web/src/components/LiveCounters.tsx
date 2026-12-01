import type { LiveCountersState } from "../state/gateReducer";

interface LiveCountersProps {
  coverage: LiveCountersState;
  budget: number | null;
}

export function LiveCounters({ coverage, budget }: LiveCountersProps) {
  const budgetStr = budget !== null ? ` / ${budget}` : "";

  const items: Array<{ label: string; value: string | number; testId?: string }> = [
    { label: "Runs executed", value: `${coverage.runs}${budgetStr}`, testId: "counter-runs" },
    { label: "Near-miss replays", value: coverage.near_miss_replays },
    { label: "False-activation probes", value: coverage.false_activation_probes },
    { label: "Fresh samples", value: coverage.fresh_samples },
    { label: "Behaviour differed", value: coverage.behaviour_differed_from_baseline },
    { label: "REQ-AEB-01 checks", value: coverage.req01_checked },
    { label: "REQ-AEB-02 checks", value: coverage.req02_checked },
    { label: "Operating domain cells", value: coverage.operating_domain_cells },
  ];

  return (
    <section className="card" aria-label="Live execution counters">
      <div className="card-header">
        <h2 className="card-title">Live Trial Counters</h2>
        <span className="badge badge-neutral">MC/DC: {coverage.mc_dc}</span>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
          gap: 10,
        }}
      >
        {items.map((it) => (
          <div
            key={it.label}
            style={{
              background: "var(--surface-alt)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "8px 10px",
            }}
          >
            <div style={{ color: "var(--text-muted)", fontSize: 14 }}>{it.label}</div>
            <div
              data-testid={it.testId}
              style={{ fontSize: 18, fontWeight: 700, marginTop: 2 }}
            >
              {it.value}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
