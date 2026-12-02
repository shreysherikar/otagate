import { useEffect, useMemo, useRef, useState } from "react";

import { fetchEvidenceShrunk, fetchTrace } from "../api/client";
import type { ShrunkPayload, TraceResponse } from "../api/types";
import { formatGapDisplay } from "../utils/format";

interface CounterexampleReplayProps {
  evidenceId: string;
  reducedMotion: boolean;
  isDarkTheme: boolean;
}

function interpolateSeries(times: number[], values: number[], t: number): number {
  if (times.length === 0 || values.length === 0) return 0;
  if (t <= times[0]) return values[0];
  const last = times.length - 1;
  if (t >= times[last]) return values[last];

  // Uniform dt = 0.02 allows O(1) bracket lookup with safety bounds
  const dt = times.length > 1 ? times[1] - times[0] : 0.02;
  let lo = Math.max(0, Math.min(last - 1, Math.floor((t - times[0]) / dt)));
  while (lo < last - 1 && times[lo + 1] < t) lo++;
  while (lo > 0 && times[lo] > t) lo--;
  const t0 = times[lo];
  const t1 = times[lo + 1];
  const frac = t1 > t0 ? (t - t0) / (t1 - t0) : 0;
  return values[lo] + frac * (values[lo + 1] - values[lo]);
}

function findTriggerTime(trace: TraceResponse): number | null {
  for (let i = 0; i < trace.decel_applied.length; i++) {
    if (trace.decel_applied[i] > 0.05 || trace.brake_on[i] > 0) {
      return trace.t[i];
    }
  }
  return null;
}

interface MiniChartProps {
  title: string;
  unit: string;
  baseTimes: number[];
  candTimes: number[];
  baseVals: number[];
  candVals: number[];
  duration: number;
  currentTime: number;
  triggerBase: number | null;
  triggerCand: number | null;
  zeroLine?: boolean;
}

function MiniTimeChart({
  title,
  unit,
  baseTimes,
  candTimes,
  baseVals,
  candVals,
  duration,
  currentTime,
  triggerBase,
  triggerCand,
  zeroLine,
}: MiniChartProps) {
  const w = 360;
  const h = 150;
  const padL = 42;
  const padR = 12;
  const padT = 22;
  const padB = 24;

  const tMax = Math.max(
    duration,
    baseTimes[baseTimes.length - 1] ?? 0,
    candTimes[candTimes.length - 1] ?? 0,
    0.1,
  );
  let yMin = Math.min(...baseVals, ...candVals);
  let yMax = Math.max(...baseVals, ...candVals);
  if (zeroLine) {
    yMin = Math.min(yMin, 0);
    yMax = Math.max(yMax, 1);
  }
  if (Math.abs(yMax - yMin) < 1e-6) {
    yMax = yMin + 1;
  }

  const toX = (t: number) => padL + ((Math.min(t, tMax) / tMax) * (w - padL - padR));
  const toY = (v: number) => h - padB - (((v - yMin) / (yMax - yMin)) * (h - padT - padB));

  const buildPath = (seriesTimes: number[], vals: number[]) => {
    const count = Math.min(seriesTimes.length, vals.length);
    if (count === 0) return "";
    const stride = Math.max(1, Math.floor(count / 200));
    const pts: string[] = [];
    for (let i = 0; i < count; i += stride) {
      pts.push(`${toX(seriesTimes[i]).toFixed(1)},${toY(vals[i]).toFixed(1)}`);
    }
    const last = count - 1;
    pts.push(`${toX(seriesTimes[last]).toFixed(1)},${toY(vals[last]).toFixed(1)}`);
    return pts.join(" ");
  };

  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      width="100%"
      role="img"
      aria-label={`${title} (${unit}) chart comparing baseline and candidate`}
      style={{
        background: "var(--surface-alt)",
        border: "1px solid var(--border)",
        borderRadius: 6,
      }}
    >
      <text x={padL} y="15" fontSize="12" fontWeight="700" fill="var(--text)">
        {title} ({unit})
      </text>
      <text x={padL - 4} y={padT + 4} fontSize="11" textAnchor="end" fill="var(--text-muted)">
        {yMax.toFixed(1)}
      </text>
      <text x={padL - 4} y={h - padB} fontSize="11" textAnchor="end" fill="var(--text-muted)">
        {yMin.toFixed(1)}
      </text>
      <text x={padL} y={h - 6} fontSize="11" textAnchor="start" fill="var(--text-muted)">
        0.00s
      </text>
      <text x={w - padR} y={h - 6} fontSize="11" textAnchor="end" fill="var(--text-muted)">
        {tMax.toFixed(2)}s
      </text>

      {zeroLine && (
        <line
          x1={padL}
          y1={toY(0)}
          x2={w - padR}
          y2={toY(0)}
          stroke="var(--red)"
          strokeDasharray="3 3"
          strokeWidth="1"
        />
      )}

      {triggerBase !== null && (
        <line
          x1={toX(triggerBase)}
          y1={padT}
          x2={toX(triggerBase)}
          y2={h - padB}
          stroke="var(--blue)"
          strokeDasharray="2 3"
          strokeOpacity="0.65"
          strokeWidth="1.2"
        />
      )}
      {triggerCand !== null && (
        <line
          x1={toX(triggerCand)}
          y1={padT}
          x2={toX(triggerCand)}
          y2={h - padB}
          stroke="var(--red)"
          strokeDasharray="2 3"
          strokeOpacity="0.65"
          strokeWidth="1.2"
        />
      )}

      <polyline
        fill="none"
        stroke="var(--blue)"
        strokeWidth="2"
        points={buildPath(baseTimes, baseVals)}
      />
      <polyline
        fill="none"
        stroke="var(--red)"
        strokeWidth="2"
        strokeDasharray="5 3"
        points={buildPath(candTimes, candVals)}
      />

      <line
        x1={toX(currentTime)}
        y1={padT}
        x2={toX(currentTime)}
        y2={h - padB}
        stroke="var(--text)"
        strokeWidth="1.5"
      />
    </svg>
  );
}

export function CounterexampleReplay({
  evidenceId,
  reducedMotion,
  isDarkTheme,
}: CounterexampleReplayProps) {
  const [traceBase, setTraceBase] = useState<TraceResponse | null>(null);
  const [traceCand, setTraceCand] = useState<TraceResponse | null>(null);
  const [shrunk, setShrunk] = useState<ShrunkPayload | null>(null);
  const [activeTab, setActiveTab] = useState<"replay" | "shrunk">("replay");
  const [error, setError] = useState<string | null>(null);

  const [currentTime, setCurrentTime] = useState(0);
  const [playing, setPlaying] = useState(!reducedMotion);
  const [speed, setSpeed] = useState<number>(1);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const animRef = useRef<number | null>(null);
  const lastFrameRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);
    setTraceBase(null);
    setTraceCand(null);
    setShrunk(null);
    setCurrentTime(0);

    Promise.all([
      fetchTrace(evidenceId, "baseline", 1, true),
      fetchTrace(evidenceId, "candidate", 1, true),
      fetchEvidenceShrunk(evidenceId, 1),
    ])
      .then(([tb, tc, sh]) => {
        if (!active) return;
        setTraceBase(tb);
        setTraceCand(tc);
        if (sh.exists && sh.data) {
          setShrunk(sh.data as unknown as ShrunkPayload);
        }
        if (reducedMotion) {
          const maxT = Math.max(
            tb.t[tb.t.length - 1] ?? 0,
            tc.t[tc.t.length - 1] ?? 0,
          );
          setCurrentTime(maxT);
          setPlaying(false);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed loading counterexample traces");
      });

    return () => {
      active = false;
    };
  }, [evidenceId, reducedMotion]);

  const duration = useMemo(() => {
    if (!traceBase || !traceCand) return 0;
    return Math.max(
      traceBase.t[traceBase.t.length - 1] ?? 0,
      traceCand.t[traceCand.t.length - 1] ?? 0,
    );
  }, [traceBase, traceCand]);

  const triggerBase = useMemo(() => (traceBase ? findTriggerTime(traceBase) : null), [traceBase]);
  const triggerCand = useMemo(() => (traceCand ? findTriggerTime(traceCand) : null), [traceCand]);

  // 60 fps animation loop interpolating between 0.02 s samples
  useEffect(() => {
    if (!playing || duration <= 0) {
      if (animRef.current !== null) cancelAnimationFrame(animRef.current);
      lastFrameRef.current = null;
      return;
    }

    const frame = (ts: number) => {
      if (lastFrameRef.current === null) {
        lastFrameRef.current = ts;
      }
      const dtSec = ((ts - lastFrameRef.current) / 1000) * speed;
      lastFrameRef.current = ts;

      setCurrentTime((prev) => {
        const next = prev + dtSec;
        if (next >= duration) {
          setPlaying(false);
          return duration;
        }
        return next;
      });

      animRef.current = requestAnimationFrame(frame);
    };

    animRef.current = requestAnimationFrame(frame);
    return () => {
      if (animRef.current !== null) cancelAnimationFrame(animRef.current);
    };
  }, [playing, duration, speed]);

  // Draw top-down 2-lane animation onto canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !traceBase || !traceCand) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // Road background
    ctx.fillStyle = isDarkTheme ? "#0f172a" : "#1e293b";
    ctx.fillRect(0, 0, w, h);

    // Lane divider
    ctx.strokeStyle = "#94a3b8";
    ctx.setLineDash([12, 10]);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    ctx.stroke();
    ctx.setLineDash([]);

    const maxExtent = Math.max(
      ...traceBase.lead_x,
      ...traceCand.lead_x,
      ...traceBase.ego_x,
      ...traceCand.ego_x,
      30,
    );
    const minExtent = Math.min(...traceBase.ego_x, ...traceCand.ego_x, 0);
    const worldSpan = Math.max(20, maxExtent - minExtent + 18);
    const worldToX = (xWorld: number) => 48 + ((xWorld - minExtent) / worldSpan) * (w - 110);

    const drawLane = (
      laneIdx: 0 | 1,
      label: string,
      trace: TraceResponse,
      accentColor: string,
    ) => {
      const yCenter = laneIdx === 0 ? h * 0.27 : h * 0.77;
      const egoX = interpolateSeries(trace.t, trace.ego_x, currentTime);
      const leadX = interpolateSeries(trace.t, trace.lead_x, currentTime);
      const egoV = interpolateSeries(trace.t, trace.ego_v, currentTime);
      const gap = interpolateSeries(trace.t, trace.gap, currentTime);
      const decel = interpolateSeries(trace.t, trace.decel_applied, currentTime);

      const pxLeadFront = worldToX(leadX);
      const pxEgoFront = worldToX(egoX);
      const carLen = 36;
      const carHeight = 20;

      // Lane label
      ctx.fillStyle = "#e2e8f0";
      ctx.font = "bold 13px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(label, 14, yCenter - 32);

      // Lead car
      ctx.fillStyle = "#cbd5e1";
      ctx.fillRect(pxLeadFront, yCenter - carHeight / 2, carLen, carHeight);
      ctx.fillStyle = "#0f172a";
      ctx.font = "bold 10px Inter, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("LEAD", pxLeadFront + carLen / 2, yCenter + 4);

      // Ego car
      ctx.fillStyle = accentColor;
      ctx.fillRect(pxEgoFront - carLen, yCenter - carHeight / 2, carLen, carHeight);
      ctx.fillStyle = "#ffffff";
      ctx.fillText("EGO", pxEgoFront - carLen / 2, yCenter + 4);

      // Brake lights when deceleration applied
      if (decel > 0.05) {
        ctx.fillStyle = "#ff3b30";
        ctx.fillRect(pxEgoFront - carLen - 4, yCenter - carHeight / 2 + 2, 4, 5);
        ctx.fillRect(pxEgoFront - carLen - 4, yCenter + carHeight / 2 - 7, 4, 5);
      }

      // Gap bracket between Ego front and Lead rear
      const bracketY = yCenter + 22;
      ctx.strokeStyle = gap <= 0 ? "#ef4444" : "#93c5fd";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(pxEgoFront, bracketY - 4);
      ctx.lineTo(pxEgoFront, bracketY);
      ctx.lineTo(Math.max(pxEgoFront, pxLeadFront), bracketY);
      ctx.lineTo(Math.max(pxEgoFront, pxLeadFront), bracketY - 4);
      ctx.stroke();

      ctx.fillStyle = gap <= 0 ? "#fca5a5" : "#e2e8f0";
      ctx.font = "12px JetBrains Mono, monospace";
      ctx.textAlign = "left";
      const gapFmt = formatGapDisplay(gap, 2);
      ctx.fillText(
        `gap: ${gapFmt.text} | v: ${(egoV * 3.6).toFixed(1)} km/h | decel: ${decel.toFixed(1)} m/s²`,
        14,
        bracketY + 14,
      );

      // Collision flash when gap <= 0 and collided
      if (trace.collided && gap <= 0.05) {
        ctx.fillStyle = "rgba(239, 68, 68, 0.35)";
        ctx.beginPath();
        ctx.arc(pxEgoFront, yCenter, 22, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#fecaca";
        ctx.font = "bold 12px Inter, sans-serif";
        ctx.textAlign = "center";
        const impactKmh = ((trace.impact ?? 0) * 3.6).toFixed(1);
        ctx.fillText(`COLLISION (${impactKmh} km/h)`, pxEgoFront, yCenter - 22);
      }
    };

    drawLane(0, "Baseline", traceBase, "#2437d6");
    drawLane(1, "Candidate", traceCand, "#c83a3a");
  }, [traceBase, traceCand, currentTime, isDarkTheme]);

  if (error) {
    return (
      <section className="card" aria-label="Counterexample replay">
        <div className="alert alert-red">{error}</div>
      </section>
    );
  }

  if (!traceBase || !traceCand) {
    return (
      <section className="card" aria-label="Counterexample replay">
        <h2 className="card-title">Counterexample Replay</h2>
        <div className="skeleton" style={{ marginTop: 12 }} />
      </section>
    );
  }

  return (
    <section className="card" aria-label="Counterexample replay">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 className="card-title">Counterexample Kinematics Replay</h2>
          <span className="badge badge-blue">Baseline: solid</span>
          <span className="badge badge-red">Candidate: dashed</span>
        </div>

        <div role="tablist" aria-label="Counterexample views" style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "replay"}
            className={`btn btn-sm ${activeTab === "replay" ? "btn-primary" : ""}`}
            onClick={() => setActiveTab("replay")}
          >
            Trajectory replay
          </button>
          {shrunk && (
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "shrunk"}
              className={`btn btn-sm ${activeTab === "shrunk" ? "btn-primary" : ""}`}
              onClick={() => setActiveTab("shrunk")}
            >
              Simplified scenario
            </button>
          )}
        </div>
      </div>

      {activeTab === "replay" ? (
        <>
          <canvas
            ref={canvasRef}
            data-testid="replay-canvas"
            width={880}
            height={230}
            style={{ width: "100%", height: "auto", borderRadius: 6, display: "block" }}
            aria-label="Top-down synchronized baseline and candidate vehicle replay lanes"
            title={(() => {
              const bGap = interpolateSeries(traceBase.t, traceBase.gap, currentTime);
              const cGap = interpolateSeries(traceCand.t, traceCand.gap, currentTime);
              const tips: string[] = [];
              const bf = formatGapDisplay(bGap, 3);
              const cf = formatGapDisplay(cGap, 3);
              if (bf.overlapTooltip) tips.push(`Baseline: ${bf.overlapTooltip}`);
              if (cf.overlapTooltip) tips.push(`Candidate: ${cf.overlapTooltip}`);
              return tips.length > 0 ? tips.join(" | ") : undefined;
            })()}
          />

          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 12,
              margin: "12px 0",
              flexWrap: "wrap",
            }}
          >
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                if (currentTime >= duration) setCurrentTime(0);
                setPlaying((p) => !p);
              }}
            >
              {playing ? "Pause" : "Play"}
            </button>

            <label htmlFor="replay-scrubber" className="sr-only">
              Replay time scrubber
            </label>
            <input
              id="replay-scrubber"
              data-testid="replay-scrubber"
              type="range"
              min={0}
              max={duration || 1}
              step={0.02}
              value={currentTime}
              onChange={(e) => {
                setPlaying(false);
                setCurrentTime(Number.parseFloat(e.target.value));
              }}
              style={{ flex: 1, minWidth: 180 }}
            />

            <span className="mono" data-testid="replay-time-readout">
              {currentTime.toFixed(2)}s / {duration.toFixed(2)}s
            </span>

            <label htmlFor="replay-speed">Speed:</label>
            <select
              id="replay-speed"
              value={speed}
              onChange={(e) => setSpeed(Number.parseFloat(e.target.value))}
            >
              <option value={0.25}>0.25x</option>
              <option value={0.5}>0.5x</option>
              <option value={1}>1x</option>
              <option value={2}>2x</option>
            </select>
          </div>

          <div className="grid-3">
            <MiniTimeChart
              title="Ego Speed"
              unit="km/h"
              baseTimes={traceBase.t}
              candTimes={traceCand.t}
              baseVals={traceBase.ego_v.map((v) => v * 3.6)}
              candVals={traceCand.ego_v.map((v) => v * 3.6)}
              duration={duration}
              currentTime={currentTime}
              triggerBase={triggerBase}
              triggerCand={triggerCand}
            />
            <MiniTimeChart
              title="Inter-Vehicle Gap"
              unit="m"
              baseTimes={traceBase.t}
              candTimes={traceCand.t}
              baseVals={traceBase.gap}
              candVals={traceCand.gap}
              duration={duration}
              currentTime={currentTime}
              triggerBase={triggerBase}
              triggerCand={triggerCand}
              zeroLine
            />
            <MiniTimeChart
              title="Applied Deceleration"
              unit="m/s²"
              baseTimes={traceBase.t}
              candTimes={traceCand.t}
              baseVals={traceBase.decel_applied}
              candVals={traceCand.decel_applied}
              duration={duration}
              currentTime={currentTime}
              triggerBase={triggerBase}
              triggerCand={triggerCand}
            />
          </div>
        </>
      ) : (
        shrunk && (
          <div>
            <div className="alert alert-amber" style={{ marginBottom: 12 }}>
              <span>
                <strong>Simplified scenario search:</strong> {shrunk.note} ({shrunk.evaluations}{" "}
                evaluations). Necessary parameters:{" "}
                {shrunk.necessary_parameters.map((p) => (
                  <code key={p} style={{ marginRight: 6 }}>
                    {p}
                  </code>
                ))}
              </span>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Parameter</th>
                  <th>Original Failing Value</th>
                  <th>Simplified Value</th>
                  <th>Necessary</th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(shrunk.original_scenario).map((k) => {
                  const nec = shrunk.necessary_parameters.includes(k);
                  return (
                    <tr key={k}>
                      <td className="mono">{k}</td>
                      <td className="mono">{shrunk.original_scenario[k]}</td>
                      <td className="mono">{shrunk.scenario[k]}</td>
                      <td>
                        <span className={nec ? "badge badge-amber" : "badge badge-neutral"}>
                          {nec ? "Necessary" : "Nominal / Relaxed"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )
      )}
    </section>
  );
}
