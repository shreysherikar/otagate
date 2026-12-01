import { useMemo, useState } from "react";

import type { ExperimentSummaryRow } from "../../api/types";

interface DetectionBudgetChartProps {
  rows: ExperimentSummaryRow[];
}

const BUDGETS = [10, 25, 50, 100, 150];
const CHART_METHODS: Array<{
  id: string;
  label: string;
  color: string;
  dash?: string;
}> = [
  { id: "ours", label: "OTA-Gate (ours)", color: "var(--blue)" },
  { id: "ours_1500", label: "OTA-Gate (1,500 corpus)", color: "var(--blue-text)", dash: "6 3" },
  { id: "random", label: "Random", color: "var(--text-muted)", dash: "2 3" },
  { id: "search", label: "Surrogate search", color: "var(--amber)", dash: "8 3 2 3" },
  { id: "suite", label: "Fixed catalogue", color: "var(--red)", dash: "4 4" },
];

export function DetectionBudgetChart({ rows }: DetectionBudgetChartProps) {
  const [faultGroup, setFaultGroup] = useState<"auto" | "hand">("auto");
  const [rareOnly, setRareOnly] = useState(false);

  const activeSet = `${faultGroup}_${rareOnly ? "rare" : "all"}`;
  const activeTitle =
    activeSet === "auto_all"
      ? "26 held-out faults"
      : activeSet === "auto_rare"
        ? "7 rare held-out faults"
        : activeSet === "hand_all"
          ? "12 hand-made faults"
          : "4 rare hand-made faults";

  const rateLookup = useMemo(() => {
    const map = new Map<string, number>();
    for (const r of rows) {
      if (r.set === activeSet) {
        map.set(`${r.method}:${r.N}`, r.rate);
      }
    }
    return map;
  }, [rows, activeSet]);

  const w = 680;
  const h = 250;
  const padL = 52;
  const padR = 24;
  const padT = 20;
  const padB = 34;

  const toX = (n: number) => {
    const minN = 10;
    const maxN = 150;
    return padL + ((n - minN) / (maxN - minN)) * (w - padL - padR);
  };
  const toY = (rate: number) => h - padB - rate * (h - padT - padB);

  return (
    <section className="card" aria-label="Detection rate versus budget chart">
      <div className="card-header">
        <div>
          <h2 className="card-title">Detection vs Budget — {activeTitle}</h2>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              type="button"
              className={`btn btn-sm ${faultGroup === "auto" ? "btn-primary" : ""}`}
              data-testid="toggle-auto-faults"
              onClick={() => setFaultGroup("auto")}
            >
              26 held-out faults
            </button>
            <button
              type="button"
              className={`btn btn-sm ${faultGroup === "hand" ? "btn-primary" : ""}`}
              data-testid="toggle-hand-faults"
              onClick={() => setFaultGroup("hand")}
            >
              12 hand-made faults
            </button>
          </div>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <input
              type="checkbox"
              data-testid="toggle-rare-only"
              checked={rareOnly}
              onChange={(e) => setRareOnly(e.target.checked)}
            />
            Rare only
          </label>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${w} ${h}`}
        width="100%"
        role="img"
        aria-label={`Detection rate versus run budget for ${activeTitle}`}
        style={{
          background: "var(--surface-alt)",
          border: "1px solid var(--border)",
          borderRadius: 6,
          maxHeight: 280,
        }}
      >
        {[0, 0.25, 0.5, 0.75, 1.0].map((tick) => {
          const y = toY(tick);
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={w - padR} y2={y} stroke="var(--border)" strokeDasharray="2 3" />
              <text x={padL - 8} y={y + 4} fontSize="11" textAnchor="end" fill="var(--text-muted)">
                {Math.round(tick * 100)}%
              </text>
            </g>
          );
        })}

        {BUDGETS.map((n) => {
          const x = toX(n);
          return (
            <g key={n}>
              <line x1={x} y1={padT} x2={x} y2={h - padB} stroke="var(--border)" strokeDasharray="2 3" />
              <text x={x} y={h - 10} fontSize="11" textAnchor="middle" fill="var(--text-muted)">
                N={n}
              </text>
            </g>
          );
        })}

        {CHART_METHODS.map((m) => {
          const pts = BUDGETS.map((n) => {
            const val = rateLookup.get(`${m.id}:${n}`);
            return val !== undefined ? { n, val } : null;
          }).filter((p): p is { n: number; val: number } => p !== null);

          if (pts.length === 0) return null;
          const polyline = pts.map((p) => `${toX(p.n).toFixed(1)},${toY(p.val).toFixed(1)}`).join(" ");
          return (
            <g key={m.id}>
              <polyline
                fill="none"
                stroke={m.color}
                strokeWidth={m.id === "ours" ? 3 : 2}
                strokeDasharray={m.dash}
                points={polyline}
              />
              {pts.map((p) => (
                <circle key={`${m.id}-${p.n}`} cx={toX(p.n)} cy={toY(p.val)} r={3.5} fill={m.color}>
                  <title>
                    {m.label} @ N={p.n}: {(p.val * 100).toFixed(1)}%
                  </title>
                </circle>
              ))}
            </g>
          );
        })}
      </svg>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 10 }}>
        {CHART_METHODS.map((m) => (
          <span key={m.id} className="badge badge-neutral" style={{ gap: 6 }}>
            <span
              style={{
                width: 14,
                height: 3,
                background: m.color,
                display: "inline-block",
              }}
            />
            {m.label}
          </span>
        ))}
      </div>
    </section>
  );
}
