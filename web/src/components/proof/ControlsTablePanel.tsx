import type { ExperimentSummaryRow } from "../../api/types";

interface ControlsTablePanelProps {
  rows: ExperimentSummaryRow[];
}

const SETS: Array<{ id: string; label: string }> = [
  { id: "hand_all", label: "12 hand-made" },
  { id: "hand_rare", label: "4 rare hand-made" },
  { id: "auto_all", label: "26 held-out" },
  { id: "auto_rare", label: "7 rare held-out" },
];

const METHODS: Array<{ id: string; label: string }> = [
  { id: "ours", label: "ours (OTA-Gate)" },
  { id: "ours_wrongdiff", label: "ours_wrongdiff (wrong-diff control)" },
  { id: "boundary", label: "boundary (near-miss only)" },
  { id: "random", label: "random" },
  { id: "search", label: "search (GP surrogate)" },
  { id: "suite", label: "suite (R152 catalogue)" },
];

export function ControlsTablePanel({ rows }: ControlsTablePanelProps) {
  const byKey = new Map<string, ExperimentSummaryRow>();
  for (const r of rows) {
    if (r.N === 100) {
      byKey.set(`${r.set}:${r.method}`, r);
    }
  }

  return (
    <section className="card" aria-label="Controls benchmark comparison at budget N=100">
      <div className="card-header">
        <h2 className="card-title">Controls Table (N = 100 runs per fault)</h2>
        <span className="badge badge-neutral">40 repeats · 95% bootstrap intervals</span>
      </div>

      <table className="data-table" data-testid="controls-table">
        <thead>
          <tr>
            <th>Strategy</th>
            {SETS.map((s) => (
              <th key={s.id}>{s.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {METHODS.map((m) => (
            <tr key={m.id}>
              <td className="mono">{m.label}</td>
              {SETS.map((s) => {
                const cell = byKey.get(`${s.id}:${m.id}`);
                if (!cell) {
                  return (
                    <td key={s.id} className="mono">
                      —
                    </td>
                  );
                }
                const pct = (cell.rate * 100).toFixed(1);
                const loPct = (cell.lo * 100).toFixed(1);
                const hiPct = (cell.hi * 100).toFixed(1);
                const badgeCls =
                  cell.rate >= 0.9
                    ? "badge badge-green"
                    : cell.rate >= 0.5
                      ? "badge badge-amber"
                      : "badge badge-red";
                return (
                  <td key={s.id} data-cell={`${s.id}-${m.id}`}>
                    <span className={`${badgeCls} mono`}>{pct}%</span>{" "}
                    <span className="mono" style={{ color: "var(--text-muted)" }}>
                      [{loPct}%, {hiPct}%]
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>

      <div className="alert" style={{ marginTop: 12, background: "var(--surface-alt)", borderColor: "var(--border)" }}>
        <span>
          <strong>What the controls tell us:</strong> Wrong-diff control matches ours: the diff sets
          the budget, not the scenario choice. Search matches random. Suite misses faults outside its
          listed conditions.
        </span>
      </div>
    </section>
  );
}
