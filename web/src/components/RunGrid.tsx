import { useEffect, useMemo, useRef, useState } from "react";

import type { RunEvent } from "../api/types";
import { formatGapDisplay } from "../utils/format";

interface RunGridProps {
  runs: RunEvent[];
  budget: number;
  isDarkTheme: boolean;
}

const COLS = 25;
const CELL_SIZE = 18;
const CELL_GAP = 4;
const PADDING = 8;

function renderMinGapCell(gapMeters: number) {
  const formatted = formatGapDisplay(gapMeters, 3);
  if (formatted.overlapTooltip) {
    return (
      <td className="mono">
        <span
          title={formatted.overlapTooltip}
          tabIndex={0}
          style={{ textDecoration: "underline dotted", cursor: "help" }}
        >
          {formatted.text}
        </span>
      </td>
    );
  }
  return <td className="mono">{formatted.text}</td>;
}

export function RunGrid({ runs, budget, isDarkTheme }: RunGridProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [selectedRunIdx, setSelectedRunIdx] = useState<number | null>(null);

  const totalCells = Math.max(budget, runs.length, 20);
  const rows = Math.ceil(totalCells / COLS);
  const canvasWidth = PADDING * 2 + COLS * (CELL_SIZE + CELL_GAP) - CELL_GAP;
  const canvasHeight = PADDING * 2 + rows * (CELL_SIZE + CELL_GAP) - CELL_GAP;

  const failingRun = useMemo(() => runs.find((r) => r.violated) ?? null, [runs]);

  const activeRun = useMemo(() => {
    if (selectedRunIdx !== null) {
      return runs[selectedRunIdx] ?? null;
    }
    return failingRun;
  }, [runs, selectedRunIdx, failingRun]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.clearRect(0, 0, canvasWidth, canvasHeight);

    const emptyFill = isDarkTheme ? "#1b2842" : "#e2e8f0";
    const emptyStroke = isDarkTheme ? "#334155" : "#cbd5e1";
    const nearMissFill = isDarkTheme ? "#4f6bff" : "#2437d6";
    const probeFill = isDarkTheme ? "#f2b729" : "#c98a00";
    const freshFill = isDarkTheme ? "#45c958" : "#2e9b3e";
    const failFill = isDarkTheme ? "#f06464" : "#c83a3a";
    const ringColor = isDarkTheme ? "#fecaca" : "#14213d";

    for (let i = 0; i < totalCells; i++) {
      const col = i % COLS;
      const row = Math.floor(i / COLS);
      const x = PADDING + col * (CELL_SIZE + CELL_GAP);
      const y = PADDING + row * (CELL_SIZE + CELL_GAP);
      const runEvt = runs[i];

      if (!runEvt) {
        ctx.fillStyle = emptyFill;
        ctx.strokeStyle = emptyStroke;
        ctx.lineWidth = 1;
        ctx.fillRect(x, y, CELL_SIZE, CELL_SIZE);
        ctx.strokeRect(x + 0.5, y + 0.5, CELL_SIZE - 1, CELL_SIZE - 1);
        continue;
      }

      if (runEvt.violated) {
        ctx.fillStyle = failFill;
        ctx.fillRect(x, y, CELL_SIZE, CELL_SIZE);
        ctx.strokeStyle = ringColor;
        ctx.lineWidth = 2.5;
        ctx.strokeRect(x - 1, y - 1, CELL_SIZE + 2, CELL_SIZE + 2);
        // Non-colour marker for failing run
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 12px Inter, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("!", x + CELL_SIZE / 2, y + CELL_SIZE / 2 + 0.5);
      } else {
        if (runEvt.source === "near_miss") {
          ctx.fillStyle = nearMissFill;
        } else if (runEvt.source === "false_activation_probe") {
          ctx.fillStyle = probeFill;
        } else {
          ctx.fillStyle = freshFill;
        }
        ctx.fillRect(x, y, CELL_SIZE, CELL_SIZE);
      }

      if (selectedRunIdx === i) {
        ctx.strokeStyle = isDarkTheme ? "#ffffff" : "#14213d";
        ctx.lineWidth = 2;
        ctx.strokeRect(x + 1, y + 1, CELL_SIZE - 2, CELL_SIZE - 2);
      }
    }
  }, [runs, totalCells, canvasWidth, canvasHeight, isDarkTheme, selectedRunIdx]);

  useEffect(() => {
    if (!failingRun || !scrollRef.current) return;
    const idx = failingRun.index - 1;
    const row = Math.floor(idx / COLS);
    const targetY = Math.max(0, PADDING + row * (CELL_SIZE + CELL_GAP) - 40);
    scrollRef.current.scrollTop = targetY;
  }, [failingRun]);

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const px = (e.clientX - rect.left) * scaleX;
    const py = (e.clientY - rect.top) * scaleY;

    const col = Math.floor((px - PADDING) / (CELL_SIZE + CELL_GAP));
    const row = Math.floor((py - PADDING) / (CELL_SIZE + CELL_GAP));
    if (col < 0 || col >= COLS || row < 0) return;
    const idx = row * COLS + col;
    if (idx >= 0 && idx < runs.length) {
      setSelectedRunIdx(idx);
    }
  };

  return (
    <section className="card" aria-label="Scenario run grid">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 className="card-title">Scenario Run Grid</h2>
          <span className="badge badge-neutral">
            {runs.length} / {totalCells} slots
          </span>
          {failingRun && (
            <button
              type="button"
              data-testid="failing-run-cell"
              className="badge badge-red"
              style={{ cursor: "pointer" }}
              onClick={() => setSelectedRunIdx(failingRun.index - 1)}
            >
              ✕ Failed at run #{failingRun.index} ({failingRun.source})
            </button>
          )}
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <span className="badge badge-blue">■ Near-miss</span>
          <span className="badge badge-amber">■ False-activation probe</span>
          <span className="badge badge-green">■ Fresh</span>
          <span className="badge badge-red">! Violation</span>
        </div>
      </div>

      <div className="grid-2" style={{ alignItems: "start" }}>
        <div
          ref={scrollRef}
          tabIndex={0}
          role="region"
          aria-label="Scenario run grid canvas"
          style={{
            maxHeight: 280,
            overflowY: "auto",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: 6,
            background: "var(--surface-alt)",
          }}
        >
          <canvas
            ref={canvasRef}
            data-testid="run-grid-canvas"
            width={canvasWidth}
            height={canvasHeight}
            onClick={handleCanvasClick}
            style={{ width: "100%", height: "auto", cursor: "pointer", display: "block" }}
            aria-label={`Grid of ${totalCells} budgeted scenario slots; ${runs.length} completed`}
          />
          <p style={{ margin: "6px 0 0", color: "var(--text-muted)" }}>
            Click any filled cell to inspect its scenario parameters and differential outcomes.
          </p>
        </div>

        <div
          style={{
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: 12,
            background: "var(--surface-alt)",
          }}
        >
          {activeRun ? (
            <div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginBottom: 8,
                  flexWrap: "wrap",
                  gap: 6,
                }}
              >
                <strong>
                  Run #{activeRun.index} ({activeRun.source.replace(/_/g, " ")})
                </strong>
                <span className={activeRun.violated ? "badge badge-red" : "badge badge-green"}>
                  {activeRun.violated ? "VIOLATED" : "PASS"} · seed {activeRun.seed}
                </span>
              </div>

              <div
                className="mono"
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                  gap: 4,
                  marginBottom: 10,
                }}
              >
                {Object.entries(activeRun.scenario).map(([k, v]) => (
                  <div key={k}>
                    {k}: <strong>{Number(v).toFixed(3)}</strong>
                  </div>
                ))}
              </div>

              <table className="data-table">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Min Gap</th>
                    <th>Collided</th>
                    <th>Impact</th>
                    <th>Peak Decel</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Baseline</td>
                    {renderMinGapCell(activeRun.baseline.min_gap)}
                    <td>{activeRun.baseline.collided ? "Yes" : "No"}</td>
                    <td className="mono">{activeRun.baseline.impact.toFixed(2)} m/s</td>
                    <td className="mono">{activeRun.baseline.peak_decel.toFixed(2)}</td>
                  </tr>
                  <tr>
                    <td>Candidate</td>
                    {renderMinGapCell(activeRun.candidate.min_gap)}
                    <td>{activeRun.candidate.collided ? "Yes" : "No"}</td>
                    <td className="mono">{activeRun.candidate.impact.toFixed(2)} m/s</td>
                    <td className="mono">{activeRun.candidate.peak_decel.toFixed(2)}</td>
                  </tr>
                  <tr>
                    <td>Coast (no AEB)</td>
                    {renderMinGapCell(activeRun.coast.min_gap)}
                    <td>{activeRun.coast.collided ? "Yes" : "No"}</td>
                    <td className="mono">{activeRun.coast.impact.toFixed(2)} m/s</td>
                    <td className="mono">{activeRun.coast.peak_decel.toFixed(2)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          ) : (
            <p style={{ margin: 0, color: "var(--text-muted)" }}>
              No trials executed yet. Run the gate to populate trial cells and inspect scenario
              outcomes.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
