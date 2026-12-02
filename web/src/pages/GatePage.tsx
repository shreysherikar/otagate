import { useMemo, useState } from "react";

import type { ImpactGraphResponse, ReleaseInfo } from "../api/types";
import { CounterexampleReplay } from "../components/CounterexampleReplay";
import { CoveragePanel } from "../components/CoveragePanel";
import { DiffPanel } from "../components/DiffPanel";
import { EvidencePanel } from "../components/EvidencePanel";
import { ImpactGraphSvg } from "../components/ImpactGraphSvg";
import { LiveCounters } from "../components/LiveCounters";
import { RiskCard } from "../components/RiskCard";
import { RunGrid } from "../components/RunGrid";
import { StageTimeline } from "../components/StageTimeline";
import { VerdictBanner } from "../components/VerdictBanner";
import type { GateViewState } from "../state/gateReducer";

interface GatePageProps {
  releases: ReleaseInfo[];
  releasesLoading: boolean;
  impactGraph: ImpactGraphResponse | null;
  gateState: GateViewState;
  queuedCount: number;
  paceMs: number;
  onChangePaceMs: (ms: number) => void;
  reducedMotion: boolean;
  isDarkTheme: boolean;
  onRunGate: (headRef: string, seed: number, fresh?: boolean) => void;
  onSkipToEnd: () => void;
  onNavigateStatus: () => void;
}

const GROUP_ORDER = [
  "Hand-made faults",
  "Auto-generated faults",
  "No functional change",
  "Other releases",
];

export function GatePage({
  releases,
  releasesLoading,
  impactGraph,
  gateState,
  queuedCount,
  paceMs,
  onChangePaceMs,
  reducedMotion,
  isDarkTheme,
  onRunGate,
  onSkipToEnd,
  onNavigateStatus,
}: GatePageProps) {
  const defaultHead = useMemo(() => {
    const r11 = releases.find((r) => r.ref.startsWith("release/r11"));
    return r11?.ref ?? releases[0]?.ref ?? "release/r11-lowgrip-trigger-floor";
  }, [releases]);

  const [selectedHead, setSelectedHead] = useState<string>("");
  const [seed, setSeed] = useState<number>(1);
  const effectiveHead = selectedHead || defaultHead;

  const groupedReleases = useMemo(() => {
    const groups = new Map<string, ReleaseInfo[]>();
    for (const grp of GROUP_ORDER) groups.set(grp, []);
    for (const rel of releases) {
      const list = groups.get(rel.group) ?? [];
      list.push(rel);
      groups.set(rel.group, list);
    }
    return GROUP_ORDER.map((name) => ({
      name,
      items: groups.get(name) ?? [],
    })).filter((g) => g.items.length > 0);
  }, [releases]);

  const selectedMeta = releases.find((r) => r.ref === effectiveHead);

  const evidenceIdFromVerdict = useMemo(() => {
    if (!gateState.verdict?.evidence_dir) return gateState.runId;
    const parts = gateState.verdict.evidence_dir.replace(/\\/g, "/").split("/");
    return parts[parts.length - 1] || gateState.runId;
  }, [gateState.verdict, gateState.runId]);

  const serverComputeSec =
    gateState.backendElapsedMs !== null
      ? (gateState.backendElapsedMs / 1000).toFixed(2)
      : null;
  const playbackSec =
    gateState.playbackElapsedMs !== null
      ? (gateState.playbackElapsedMs / 1000).toFixed(2)
      : null;

  return (
    <>
      {/* Release picker card */}
      <section className="card" aria-label="Release configuration">
        <div className="card-header">
          <h2 className="card-title">Run Safety Gate</h2>
          <span className="badge badge-neutral">Baseline: baseline (fixed)</span>
        </div>

        {releasesLoading ? (
          <div className="skeleton" role="status" aria-label="Loading repository releases" />
        ) : (
          <form
            className="form-row"
            onSubmit={(e) => {
              e.preventDefault();
              onRunGate(effectiveHead, seed, false);
            }}
          >
            <div className="field" style={{ flex: "1 1 360px" }}>
              <label htmlFor="candidate-release">Candidate release</label>
              <select
                id="candidate-release"
                data-testid="release-select"
                value={effectiveHead}
                onChange={(e) => setSelectedHead(e.target.value)}
              >
                {groupedReleases.map((grp) => (
                  <optgroup key={grp.name} label={grp.name}>
                    {grp.items.map((r) => {
                      const blkText = r.blocks.length > 0 ? r.blocks.join(", ") : "none";
                      return (
                        <option key={r.ref} value={r.ref}>
                          {r.ref.replace("release/", "")} — {r.subject} ({blkText}, score{" "}
                          {r.score.toFixed(1)})
                        </option>
                      );
                    })}
                  </optgroup>
                ))}
              </select>
            </div>

            <div className="field" style={{ width: 110 }}>
              <label htmlFor="gate-seed">RNG seed</label>
              <input
                id="gate-seed"
                type="number"
                min={1}
                max={999999}
                value={seed}
                onChange={(e) => setSeed(Math.max(1, Number.parseInt(e.target.value || "1", 10)))}
              />
            </div>

            <div className="field" style={{ minWidth: 230 }}>
              <label htmlFor="pace-slider">
                Playback pace: <strong>{paceMs} ms</strong>/run
              </label>
              <input
                id="pace-slider"
                type="range"
                min={0}
                max={200}
                step={5}
                value={paceMs}
                onChange={(e) => onChangePaceMs(Number.parseInt(e.target.value, 10))}
              />
              <span style={{ color: "var(--text-muted)", fontSize: 14 }}>
                Visual playback pacing only, does not change results.
              </span>
            </div>

            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <button
                type="submit"
                className="btn btn-primary"
                data-testid="run-gate-btn"
                disabled={releases.length === 0}
              >
                Run gate
              </button>
              {queuedCount > 0 && (
                <button
                  type="button"
                  className="btn"
                  data-testid="skip-playback-btn"
                  onClick={onSkipToEnd}
                >
                  Skip to end ({queuedCount} queued)
                </button>
              )}
            </div>
          </form>
        )}

        {selectedMeta && (
          <div style={{ marginTop: 10, color: "var(--text-muted)" }}>
            Selected: <code className="mono">{selectedMeta.ref}</code> ({selectedMeta.sha}) ·{" "}
            {selectedMeta.subject} · changed blocks:{" "}
            <strong>
              {selectedMeta.blocks.length > 0 ? selectedMeta.blocks.join(", ") : "none"}
            </strong>{" "}
            · static risk score <strong>{selectedMeta.score.toFixed(1)}</strong> (Tier{" "}
            {selectedMeta.tier})
          </div>
        )}
      </section>

      {/* Reconnection / Error / Playback Status Banners */}
      {gateState.reconnecting && (
        <div className="alert alert-amber" role="status">
          <span>
            SSE stream disconnected cleanly — reconnecting using Last-Event-ID without cancelling
            backend execution.
          </span>
        </div>
      )}

      {(queuedCount > 0 || gateState.backendCompleted) && (
        <div
          className="alert"
          style={{ background: "var(--surface)", borderColor: "var(--border)" }}
          role="status"
          data-testid="playback-status"
        >
          <span>
            {queuedCount > 0 ? (
              gateState.cached ? (
                <>
                  <span className="badge badge-amber" data-testid="cached-run-badge">
                    Cached result (computed earlier)
                  </span>{" "}
                  · <strong>Browser playback:</strong> in progress ({paceMs} ms/run,{" "}
                  {Math.round(1000 / Math.max(10, paceMs))} runs/s)
                </>
              ) : (
                <>
                  Replaying completed run ·{" "}
                  <strong>Server compute:</strong>{" "}
                  {serverComputeSec ? `${serverComputeSec} s` : "pending"} ·{" "}
                  <strong>Browser playback:</strong> in progress ({paceMs} ms/run,{" "}
                  {Math.round(1000 / Math.max(10, paceMs))} runs/s)
                </>
              )
            ) : gateState.cached ? (
              <>
                <span className="badge badge-amber" data-testid="cached-run-badge">
                  Cached result (computed earlier)
                </span>{" "}
                · <strong>Browser playback time:</strong>{" "}
                {playbackSec ? `${playbackSec} s` : "0.00 s"} ({gateState.runs.length} scenarios
                replayed from cache)
              </>
            ) : (
              <>
                <strong>Server compute time:</strong>{" "}
                {serverComputeSec ? `${serverComputeSec} s` : "n/a"} ·{" "}
                <strong>Browser playback time:</strong>{" "}
                {playbackSec ? `${playbackSec} s` : "0.00 s"} ({gateState.runs.length} scenarios
                simulated)
              </>
            )}
          </span>
          {queuedCount > 0 && (
            <button type="button" className="btn btn-sm" onClick={onSkipToEnd}>
              Skip to end
            </button>
          )}
        </div>
      )}

      {gateState.status === "error" && (
        <div className="alert alert-red" role="alert">
          <span>
            <strong>Gate run failed:</strong> {gateState.error}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onRunGate(effectiveHead, seed, true)}
          >
            Retry
          </button>
        </div>
      )}

      {/* Empty state before first run */}
      {gateState.status === "idle" && (
        <section className="card" aria-label="Empty gate state">
          <p style={{ margin: 0, fontSize: 16 }}>
            Choose a release and run the gate to stream diff analysis, safety impact traversal,
            differential simulations, and a deterministic evidence pack.
          </p>
        </section>
      )}

      {/* Stage Timeline */}
      {gateState.status !== "idle" && (
        <StageTimeline stages={gateState.stages} activeStage={gateState.activeStage} />
      )}

      {/* Verdict Banner */}
      {gateState.verdict && (
        <VerdictBanner
          verdict={gateState.verdict}
          firstFailure={gateState.firstFailureRun}
          onNavigateStatus={onNavigateStatus}
        />
      )}

      {/* Diff + Risk */}
      {gateState.status !== "idle" && (
        <div className="grid-2">
          <DiffPanel diff={gateState.diff} />
          <RiskCard risk={gateState.risk} />
        </div>
      )}

      {/* Impact Graph */}
      <ImpactGraphSvg graph={impactGraph} impact={gateState.impact} />

      {/* Live Counters + Run Grid */}
      {gateState.status !== "idle" && (
        <>
          <LiveCounters
            coverage={gateState.coverage}
            budget={gateState.risk?.budget ?? null}
          />
          <RunGrid
            runs={gateState.runs}
            budget={gateState.risk?.budget ?? 20}
            isDarkTheme={isDarkTheme}
          />
        </>
      )}

      {/* Counterexample Replay for NO-GO */}
      {gateState.verdict?.verdict === "NO-GO" && evidenceIdFromVerdict && (
        <CounterexampleReplay
          evidenceId={evidenceIdFromVerdict}
          reducedMotion={reducedMotion}
          isDarkTheme={isDarkTheme}
        />
      )}

      {/* Coverage + Evidence */}
      {gateState.status !== "idle" && (
        <div className="grid-2">
          <CoveragePanel coverage={gateState.coverage} />
          {gateState.verdict && gateState.runId && (
            <EvidencePanel
              runId={gateState.runId}
              evidenceId={evidenceIdFromVerdict}
              verdict={gateState.verdict.verdict}
              baseRef={gateState.started?.base ?? "baseline"}
              headRef={gateState.started?.head ?? effectiveHead}
              seed={gateState.started?.seed ?? seed}
            />
          )}
        </div>
      )}
    </>
  );
}
