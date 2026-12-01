import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { fetchRaceFaults, runRaceBatch, startRace } from "../../api/client";
import type {
  ExperimentSummaryRow,
  FaultRateStats,
  NonRareAggregate,
  RaceBatchResponse,
  RaceFaultInfo,
  RaceSummaryEvent,
  RaceTickEvent,
} from "../../api/types";

interface LiveRacePanelProps {
  reducedMotion: boolean;
  summaryRows: ExperimentSummaryRow[];
  nonRareSummary: NonRareAggregate[];
  faultStats: Record<string, FaultRateStats>;
}

interface QueuedRound {
  index: number;
  ticks: RaceTickEvent[];
}

function sourceFill(source: string): string {
  switch (source) {
    case "near_miss":
      return "var(--blue)";
    case "false_activation":
      return "var(--amber)";
    case "fresh":
      return "var(--green)";
    default:
      return "var(--text-muted)";
  }
}

interface LaneStripProps {
  title: string;
  methodKey: "random" | "ours";
  ticks: RaceTickEvent[];
  budget: number;
  firstHit: number | null | undefined;
  running: boolean;
  totalCompleted: number;
  resultTestId: string;
}

function LaneStrip({
  title,
  methodKey,
  ticks,
  budget,
  firstHit,
  running,
  totalCompleted,
  resultTestId,
}: LaneStripProps) {
  const svgW = 1000;
  const svgH = 28;
  const cellW = svgW / Math.max(budget, 1);

  const statusText =
    firstHit !== null && firstHit !== undefined
      ? `Caught at run #${firstHit}`
      : running
        ? `Running (${totalCompleted} / ${budget})...`
        : totalCompleted > 0
          ? `Not detected (${totalCompleted} / ${budget})`
          : `Ready (budget ${budget})`;

  const statusBadge =
    firstHit !== null && firstHit !== undefined
      ? "badge badge-green"
      : totalCompleted >= budget && !running
        ? "badge badge-red"
        : "badge badge-neutral";

  return (
    <div
      style={{
        border: "1px solid var(--border)",
        borderRadius: 6,
        padding: 12,
        background: "var(--surface-alt)",
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 10,
          marginBottom: 8,
          flexWrap: "wrap",
        }}
      >
        <div>
          <strong>{title}</strong>{" "}
          <span className="mono" style={{ color: "var(--text-muted)" }}>
            ({methodKey})
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span style={{ color: "var(--text-muted)" }}>Runs until first detection:</span>
          <span className={`${statusBadge} mono`} data-testid={resultTestId}>
            {statusText}
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${svgW} ${svgH}`}
        width="100%"
        height={svgH}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${title} lockstep strip: ${ticks.length} runs rendered`}
        style={{
          display: "block",
          background: "var(--surface)",
          border: "1px solid var(--border)",
          borderRadius: 4,
        }}
      >
        {ticks.map((t) => {
          const x = (t.index - 1) * cellW;
          const fill = t.caught ? "var(--red)" : sourceFill(t.source);
          return (
            <rect
              key={`${methodKey}-${t.index}`}
              x={x}
              y={t.caught ? 2 : 6}
              width={Math.max(cellW - 0.3, 1.5)}
              height={t.caught ? svgH - 4 : svgH - 12}
              fill={fill}
              rx={0.5}
            />
          );
        })}
      </svg>
      <div
        className="mono"
        data-testid={`lane-scale-${methodKey}`}
        style={{
          display: "flex",
          justifyContent: "space-between",
          marginTop: 4,
          fontSize: 12,
          color: "var(--text-muted)",
        }}
      >
        <span>0</span>
        <span>100</span>
        <span>200</span>
        <span>300</span>
        <span>400</span>
        <span>{budget} (budget)</span>
      </div>
    </div>
  );
}

function BatchStripPlot({ batch }: { batch: RaceBatchResponse }) {
  const w = 780;
  const h = 155;
  const padL = 175;
  const padR = 95;
  const padT = 22;
  const padB = 28;
  const plotW = w - padL - padR;
  const missX = w - padR + 48;

  const toX = (val: number | null) =>
    val === null ? missX : padL + (Math.min(val, batch.budget) / batch.budget) * plotW;

  const lanes: Array<{ key: string; label: string; y: number; color: string }> = [
    { key: "random", label: "Random sampling", y: padT + 28, color: "var(--amber)" },
    { key: "ours", label: "OTA-Gate near-miss", y: padT + 80, color: "var(--blue)" },
  ];

  return (
    <div style={{ marginTop: 14 }}>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        width="100%"
        role="img"
        aria-label={`Strip plot of runs until detection across ${batch.n_seeds} seeds`}
        data-testid="batch-strip-plot"
        style={{
          background: "var(--surface-alt)",
          border: "1px solid var(--border)",
          borderRadius: 6,
        }}
      >
        {/* Axis ticks */}
        {[0, 100, 200, 300, 400, 500]
          .filter((v) => v <= batch.budget)
          .map((tickVal) => {
            const tx = padL + (tickVal / batch.budget) * plotW;
            return (
              <g key={tickVal}>
                <line
                  x1={tx}
                  y1={padT}
                  x2={tx}
                  y2={h - padB}
                  stroke="var(--border)"
                  strokeDasharray="2 3"
                />
                <text x={tx} y={h - 8} fontSize="11" textAnchor="middle" fill="var(--text-muted)">
                  {tickVal}
                </text>
              </g>
            );
          })}

        <line x1={missX - 24} y1={padT} x2={missX - 24} y2={h - padB} stroke="var(--border)" />
        <text x={missX} y={padT - 6} fontSize="11" textAnchor="middle" fill="var(--text-muted)">
          Not caught
        </text>
        <text
          x={padL + plotW / 2}
          y={h - 8}
          fontSize="11"
          textAnchor="middle"
          fill="var(--text-muted)"
        />

        {lanes.map((lane) => {
          const med = batch.median_runs[lane.key];
          return (
            <g key={lane.key}>
              <text
                x={12}
                y={lane.y + 4}
                fontSize="12"
                fontWeight="700"
                fill="var(--text)"
              >
                {lane.label}
              </text>
              <line x1={padL} y1={lane.y} x2={padL + plotW} y2={lane.y} stroke="var(--border)" />
              {med !== null && med !== undefined && (
                <line
                  x1={toX(med)}
                  y1={lane.y - 16}
                  x2={toX(med)}
                  y2={lane.y + 16}
                  stroke={lane.color}
                  strokeWidth="2.5"
                />
              )}
              {batch.results.map((r, idx) => {
                const hit = r.first[lane.key] ?? null;
                const jitter = ((idx % 7) - 3) * 3.2;
                const cx = toX(hit) + (hit === null ? ((idx % 5) - 2) * 3 : 0);
                return (
                  <circle
                    key={`${lane.key}-${r.seed}`}
                    cx={cx}
                    cy={lane.y + jitter}
                    r={3.5}
                    fill={hit === null ? "var(--red)" : lane.color}
                    fillOpacity={0.82}
                  >
                    <title>
                      seed {r.seed}: {hit === null ? `missed within ${batch.budget}` : `run ${hit}`}
                    </title>
                  </circle>
                );
              })}
            </g>
          );
        })}
      </svg>

      <div
        style={{
          display: "flex",
          gap: 16,
          flexWrap: "wrap",
          marginTop: 8,
          color: "var(--text-muted)",
        }}
      >
        <span>
          <strong>Random sampling:</strong>{" "}
          {((batch.caught_rate.random ?? 0) * 100).toFixed(1)}% caught (median{" "}
          {batch.median_runs.random !== null && batch.median_runs.random !== undefined
            ? `${batch.median_runs.random} runs`
            : "n/a"}
          )
        </span>
        <span>
          <strong>OTA-Gate near-miss replay:</strong>{" "}
          {((batch.caught_rate.ours ?? 0) * 100).toFixed(1)}% caught (median{" "}
          {batch.median_runs.ours !== null && batch.median_runs.ours !== undefined
            ? `${batch.median_runs.ours} runs`
            : "n/a"}
          )
        </span>
        <span>Computed in {(batch.elapsed_ms / 1000).toFixed(2)} s across {batch.n_seeds} seeds</span>
      </div>

      {batch.head_to_head && (
        <p
          data-testid="batch-head-to-head"
          style={{ margin: "6px 0 0", color: "var(--text-muted)" }}
        >
          Head-to-head ({batch.n_seeds} seeds, budget {batch.budget}): ours detected earlier on{" "}
          {batch.head_to_head.earlier_counts.ours ?? 0} seeds, random earlier on{" "}
          {batch.head_to_head.earlier_counts.random ?? 0} seeds, {batch.head_to_head.ties} tie(s);
          never detected: ours {batch.head_to_head.missed_counts.ours ?? 0}/{batch.n_seeds}, random{" "}
          {batch.head_to_head.missed_counts.random ?? 0}/{batch.n_seeds}. The advantage is
          reliability within budget, not speed on every seed.
        </p>
      )}
    </div>
  );
}

export function LiveRacePanel({
  reducedMotion,
  summaryRows,
  nonRareSummary,
  faultStats,
}: LiveRacePanelProps) {
  const [faults, setFaults] = useState<RaceFaultInfo[]>([]);
  const [faultId, setFaultId] = useState<number>(11);
  const [seed, setSeed] = useState<number>(3000);
  const [paceMs, setPaceMs] = useState<number>(12);

  const [randomTicks, setRandomTicks] = useState<RaceTickEvent[]>([]);
  const [oursTicks, setOursTicks] = useState<RaceTickEvent[]>([]);
  const [summary, setSummary] = useState<RaceSummaryEvent | null>(null);
  const [racing, setRacing] = useState(false);
  const [raceError, setRaceError] = useState<string | null>(null);
  const [queuedRounds, setQueuedRounds] = useState(0);

  const [batchResult, setBatchResult] = useState<RaceBatchResponse | null>(null);
  const [batchLoading, setBatchLoading] = useState(false);
  const [batchError, setBatchError] = useState<string | null>(null);

  const esRef = useRef<EventSource | null>(null);
  const timerRef = useRef<number | null>(null);
  const roundQueueRef = useRef<QueuedRound[]>([]);
  const pendingByIdxRef = useRef<Map<number, RaceTickEvent[]>>(new Map());
  const pendingSummaryRef = useRef<RaceSummaryEvent | null>(null);
  const streamDoneRef = useRef(false);
  const activeRaceRef = useRef<string | null>(null);
  const paceRef = useRef(paceMs);
  const reducedRef = useRef(reducedMotion);

  paceRef.current = paceMs;
  reducedRef.current = reducedMotion;

  useEffect(() => {
    let active = true;
    fetchRaceFaults()
      .then((list) => {
        if (active) setFaults(list);
      })
      .catch(() => {
        if (active) setFaults([]);
      });
    return () => {
      active = false;
    };
  }, []);

  const cleanup = useCallback(() => {
    if (esRef.current !== null) {
      esRef.current.close();
      esRef.current = null;
    }
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const applyRoundTicks = useCallback((ticks: RaceTickEvent[]) => {
    const rAdds = ticks.filter((t) => t.method === "random");
    const oAdds = ticks.filter((t) => t.method === "ours");
    if (rAdds.length > 0) setRandomTicks((prev) => [...prev, ...rAdds]);
    if (oAdds.length > 0) setOursTicks((prev) => [...prev, ...oAdds]);
  }, []);

  const drainAll = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    const allTicks: RaceTickEvent[] = [];
    for (const r of roundQueueRef.current.splice(0, roundQueueRef.current.length)) {
      allTicks.push(...r.ticks);
    }
    for (const extra of pendingByIdxRef.current.values()) {
      allTicks.push(...extra);
    }
    pendingByIdxRef.current.clear();
    if (allTicks.length > 0) applyRoundTicks(allTicks);
    setQueuedRounds(0);
    if (streamDoneRef.current && pendingSummaryRef.current) {
      setSummary(pendingSummaryRef.current);
      setRacing(false);
    }
  }, [applyRoundTicks]);

  const scheduleTick = useCallback(() => {
    if (timerRef.current !== null) return;
    const tick = () => {
      timerRef.current = null;
      if (reducedRef.current || paceRef.current <= 0) {
        drainAll();
        return;
      }
      const next = roundQueueRef.current.shift();
      if (next) {
        applyRoundTicks(next.ticks);
      }
      setQueuedRounds(roundQueueRef.current.length);
      if (roundQueueRef.current.length > 0) {
        timerRef.current = window.setTimeout(tick, Math.max(8, paceRef.current));
      } else if (streamDoneRef.current && pendingSummaryRef.current) {
        setSummary(pendingSummaryRef.current);
        setRacing(false);
      }
    };
    timerRef.current = window.setTimeout(tick, Math.max(8, paceRef.current));
  }, [applyRoundTicks, drainAll]);

  const launchRace = useCallback(
    async (targetFault: number, targetSeed: number) => {
      cleanup();
      roundQueueRef.current = [];
      pendingByIdxRef.current = new Map();
      pendingSummaryRef.current = null;
      streamDoneRef.current = false;
      setQueuedRounds(0);
      setRandomTicks([]);
      setOursTicks([]);
      setSummary(null);
      setRaceError(null);
      setRacing(true);

      let raceId: string;
      try {
        const res = await startRace({
          fault_id: targetFault,
          methods: ["random", "ours"],
          budget: 500,
          seeds: [targetSeed, targetSeed],
        });
        raceId = res.race_id;
      } catch (err) {
        setRaceError(err instanceof Error ? err.message : "Failed to start race");
        setRacing(false);
        return;
      }

      activeRaceRef.current = raceId;
      const es = new EventSource(`/api/experiments/race/${encodeURIComponent(raceId)}/events`);
      esRef.current = es;

      es.onmessage = (msgEvt: MessageEvent<string>) => {
        if (activeRaceRef.current !== raceId) return;
        let evt: RaceTickEvent | RaceSummaryEvent;
        try {
          evt = JSON.parse(msgEvt.data) as RaceTickEvent | RaceSummaryEvent;
        } catch {
          return;
        }

        if (evt.type === "race_tick") {
          const list = pendingByIdxRef.current.get(evt.index) ?? [];
          list.push(evt);
          pendingByIdxRef.current.set(evt.index, list);

          // Push completed round when pair arrives or on next index
          const keys = Array.from(pendingByIdxRef.current.keys()).sort((a, b) => a - b);
          while (keys.length > 1) {
            const k = keys.shift()!;
            const group = pendingByIdxRef.current.get(k)!;
            pendingByIdxRef.current.delete(k);
            roundQueueRef.current.push({ index: k, ticks: group });
          }
          if (reducedRef.current || paceRef.current <= 0) {
            drainAll();
          } else if (roundQueueRef.current.length > 0) {
            setQueuedRounds(roundQueueRef.current.length);
            scheduleTick();
          }
        } else {
          es.close();
          if (esRef.current === es) esRef.current = null;
          streamDoneRef.current = true;
          pendingSummaryRef.current = evt;
          const remaining = Array.from(pendingByIdxRef.current.entries()).sort(
            (a, b) => a[0] - b[0],
          );
          for (const [k, group] of remaining) {
            roundQueueRef.current.push({ index: k, ticks: group });
          }
          pendingByIdxRef.current.clear();

          if (reducedRef.current || paceRef.current <= 0 || roundQueueRef.current.length === 0) {
            drainAll();
          } else {
            setQueuedRounds(roundQueueRef.current.length);
            scheduleTick();
          }
        }
      };

      es.addEventListener("error", () => {
        if (activeRaceRef.current !== raceId) return;
        if (es.readyState === EventSource.CLOSED && !streamDoneRef.current) {
          setRaceError("Race SSE connection closed before completion.");
          setRacing(false);
        }
      });
    },
    [cleanup, drainAll, scheduleTick],
  );

  const handleBatch = async () => {
    setBatchLoading(true);
    setBatchError(null);
    try {
      const res = await runRaceBatch({
        fault_id: faultId,
        methods: ["random", "ours"],
        budget: 500,
        n_seeds: 40,
        seed_start: 3000,
      });
      setBatchResult(res);
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : "Batch execution failed");
    } finally {
      setBatchLoading(false);
    }
  };

  const rareFaults = useMemo(() => faults.filter((f) => f.rare), [faults]);
  const otherFaults = useMemo(() => faults.filter((f) => !f.rare), [faults]);
  const selectedFault = useMemo(
    () => faults.find((f) => f.fault_id === faultId) ?? null,
    [faults, faultId],
  );

  const summaryStats = useMemo(() => {
    const findPct = (setId: string, method: string): string | null => {
      const row = summaryRows.find((r) => r.set === setId && r.N === 100 && r.method === method);
      return row ? `${(row.rate * 100).toFixed(1)}%` : null;
    };
    const findCommon = (setId: string, method: string): { pct: string; count: number } | null => {
      const item = nonRareSummary.find((x) => x.set_id === setId && x.budget === 100);
      if (!item || item.rates[method] === undefined) return null;
      return { pct: `${(item.rates[method] * 100).toFixed(1)}%`, count: item.fault_count };
    };
    return {
      handOurs: findPct("hand_all", "ours"),
      handRand: findPct("hand_all", "random"),
      handWrong: findPct("hand_all", "ours_wrongdiff"),
      handSearch: findPct("hand_all", "search"),
      autoOurs: findPct("auto_all", "ours"),
      autoRand: findPct("auto_all", "random"),
      autoWrong: findPct("auto_all", "ours_wrongdiff"),
      autoSearch: findPct("auto_all", "search"),
      hcRand: findCommon("hand_common", "random"),
      hcOurs: findCommon("hand_common", "ours"),
      hcWrong: findCommon("hand_common", "ours_wrongdiff"),
      hcSearch: findCommon("hand_common", "search"),
      acRand: findCommon("auto_common", "random"),
      acOurs: findCommon("auto_common", "ours"),
      acWrong: findCommon("auto_common", "ours_wrongdiff"),
      acSearch: findCommon("auto_common", "search"),
    };
  }, [summaryRows, nonRareSummary]);

  const activeStat = faultStats[String(faultId)] ?? null;
  const randomHit =
    summary?.first.random ?? randomTicks.find((t) => t.caught)?.index ?? null;
  const oursHit = summary?.first.ours ?? oursTicks.find((t) => t.caught)?.index ?? null;

  const faultBadgeText = (() => {
    const rateSuffix = activeStat
      ? ` · N=100: ours ${(activeStat.n100_ours * 100).toFixed(1)}% vs random ${(
          activeStat.n100_random * 100
        ).toFixed(1)}% · N=500: ours ${(activeStat.n500_ours * 100).toFixed(1)}% vs random ${(
          activeStat.n500_random * 100
        ).toFixed(1)}%`
      : "";
    if (faultId === 11) {
      return `r11: 1 of 4 rare hand-made faults${rateSuffix}`;
    }
    if (selectedFault?.rare) {
      return selectedFault.kind === "hand"
        ? `1 of 4 rare hand-made faults${rateSuffix}`
        : `1 of 7 rare held-out faults${rateSuffix}`;
    }
    if (activeStat) {
      return `Non-rare fault${rateSuffix}`;
    }
    return null;
  })();

  return (
    <section className="card" aria-label="Live strategy race">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 className="card-title">Live Strategy Race: Random vs OTA-Gate Near-Miss Replay</h2>
          {faultBadgeText && (
            <span
              className={`badge ${faultId === 11 || selectedFault?.rare ? "badge-amber" : "badge-neutral"}`}
              data-testid="race-fault-rarity"
            >
              {faultBadgeText}
            </span>
          )}
        </div>
        <span className="badge badge-neutral">Simulated: kinematic AEB model (not CARLA)</span>
      </div>

      <div className="form-row" style={{ marginBottom: 14 }}>
        <div className="field" style={{ flex: "1 1 320px" }}>
          <label htmlFor="race-fault-select">Target Fault Release</label>
          <select
            id="race-fault-select"
            data-testid="race-fault-select"
            value={faultId}
            onChange={(e) => {
              setFaultId(Number.parseInt(e.target.value, 10));
              setBatchResult(null);
            }}
          >
            {faults.length === 0 ? (
              <option value={11}>r11: low-grip high-speed trigger floor (rare)</option>
            ) : (
              <>
                <optgroup label="Rare faults (catch rate < 1% or rare hand-made)">
                  {rareFaults.map((f) => (
                    <option key={f.fault_id} value={f.fault_id}>
                      {f.label} ({f.block})
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Other benchmark faults">
                  {otherFaults.map((f) => (
                    <option key={f.fault_id} value={f.fault_id}>
                      {f.label} ({f.block})
                    </option>
                  ))}
                </optgroup>
              </>
            )}
          </select>
        </div>

        <div className="field" style={{ width: 140 }}>
          <label htmlFor="race-seed">Seed (3000–3039)</label>
          <input
            id="race-seed"
            type="number"
            min={3000}
            max={3039}
            value={seed}
            onChange={(e) => {
              const parsed = Number.parseInt(e.target.value || "3000", 10);
              setSeed(Math.min(3039, Math.max(3000, parsed)));
            }}
          />
        </div>

        <div className="field" style={{ width: 150 }}>
          <label htmlFor="race-pace">Pace ({paceMs} ms)</label>
          <input
            id="race-pace"
            type="range"
            min={0}
            max={40}
            value={paceMs}
            onChange={(e) => setPaceMs(Number.parseInt(e.target.value, 10))}
          />
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            className="btn btn-primary"
            data-testid="start-race-btn"
            disabled={racing}
            onClick={() => launchRace(faultId, seed)}
          >
            {racing ? "Racing..." : "Start race"}
          </button>
          <button
            type="button"
            className="btn"
            data-testid="new-seed-race-btn"
            disabled={racing}
            onClick={() => {
              const nextSeed = seed >= 3039 || seed < 3000 ? 3000 : seed + 1;
              setSeed(nextSeed);
              launchRace(faultId, nextSeed);
            }}
          >
            Run again with new seed
          </button>
          {queuedRounds > 0 && (
            <button type="button" className="btn btn-sm" onClick={drainAll}>
              Skip pacing ({queuedRounds})
            </button>
          )}
          <button
            type="button"
            className="btn"
            data-testid="run-batch-btn"
            disabled={batchLoading}
            onClick={handleBatch}
          >
            {batchLoading ? "Running 40 seeds..." : "Run 40-seed batch"}
          </button>
        </div>
      </div>

      {raceError && <div className="alert alert-red" style={{ marginBottom: 10 }}>{raceError}</div>}

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <LaneStrip
          title="Random sampling"
          methodKey="random"
          ticks={randomTicks}
          budget={500}
          firstHit={randomHit}
          running={racing}
          totalCompleted={randomTicks.length}
          resultTestId="race-random-result"
        />
        <LaneStrip
          title="OTA-Gate near-miss replay"
          methodKey="ours"
          ticks={oursTicks}
          budget={500}
          firstHit={oursHit}
          running={racing}
          totalCompleted={oursTicks.length}
          resultTestId="race-ours-result"
        />
      </div>

      <p style={{ margin: "10px 0 0", color: "var(--text-muted)" }}>
        One race is an example. The distribution below is the evidence.
      </p>
      {summaryStats.hcRand &&
        summaryStats.hcOurs &&
        summaryStats.acRand &&
        summaryStats.acOurs &&
        summaryStats.handOurs &&
        summaryStats.autoOurs && (
          <table
            className="data-table"
            data-testid="race-context-table"
            style={{ marginTop: 10 }}
          >
            <thead>
              <tr>
                <th>Fault set</th>
                <th>Faults</th>
                <th>N</th>
                <th>Random</th>
                <th>Ours</th>
                <th>Wrong-diff control</th>
                <th>Surrogate search</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Hand-made (non-rare)</td>
                <td className="mono">{summaryStats.hcOurs.count}</td>
                <td className="mono">100</td>
                <td className="mono">{summaryStats.hcRand.pct}</td>
                <td className="mono">{summaryStats.hcOurs.pct}</td>
                <td className="mono">{summaryStats.hcWrong?.pct}</td>
                <td className="mono">{summaryStats.hcSearch?.pct}</td>
              </tr>
              <tr>
                <td>Held-out (non-rare)</td>
                <td className="mono">{summaryStats.acOurs.count}</td>
                <td className="mono">100</td>
                <td className="mono">{summaryStats.acRand.pct}</td>
                <td className="mono">{summaryStats.acOurs.pct}</td>
                <td className="mono">{summaryStats.acWrong?.pct}</td>
                <td className="mono">{summaryStats.acSearch?.pct}</td>
              </tr>
              <tr>
                <td>All hand-made</td>
                <td className="mono">12</td>
                <td className="mono">100</td>
                <td className="mono">{summaryStats.handRand}</td>
                <td className="mono">{summaryStats.handOurs}</td>
                <td className="mono">{summaryStats.handWrong}</td>
                <td className="mono">{summaryStats.handSearch}</td>
              </tr>
              <tr>
                <td>All held-out</td>
                <td className="mono">26</td>
                <td className="mono">100</td>
                <td className="mono">{summaryStats.autoRand}</td>
                <td className="mono">{summaryStats.autoOurs}</td>
                <td className="mono">{summaryStats.autoWrong}</td>
                <td className="mono">{summaryStats.autoSearch}</td>
              </tr>
            </tbody>
          </table>
        )}

      {batchError && <div className="alert alert-red" style={{ marginTop: 10 }}>{batchError}</div>}
      {batchResult && <BatchStripPlot batch={batchResult} />}
    </section>
  );
}
