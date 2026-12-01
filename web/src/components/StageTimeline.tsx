import type { StageName, StageStatus } from "../state/gateReducer";

const STAGE_ORDER: Array<{ key: StageName; label: string; detail: string }> = [
  { key: "diff", label: "Diff", detail: "Extract git patch and map AST lines to controller blocks" },
  { key: "impact", label: "Impact", detail: "Traverse safety impact graph to reachable requirements" },
  { key: "risk", label: "Risk", detail: "Compute criticality-weighted score, tier, and budget" },
  { key: "select", label: "Select", detail: "Build near-miss replay, probe, and fresh scenario pools" },
  { key: "simulate", label: "Simulate", detail: "Execute baseline, candidate, and coasting trials" },
  { key: "oracle", label: "Oracle", detail: "Evaluate REQ-AEB-01 and REQ-AEB-02 differential rules" },
  { key: "verdict", label: "Verdict", detail: "Assemble GO / NO-GO decision and replayable evidence pack" },
];

interface StageTimelineProps {
  stages: Record<StageName, StageStatus>;
  activeStage: StageName | null;
}

export function StageTimeline({ stages, activeStage }: StageTimelineProps) {
  const currentStageObj = STAGE_ORDER.find((s) => s.key === activeStage);

  return (
    <section className="card" aria-label="Gate pipeline stages">
      <div className="card-header">
        <h2 className="card-title">Pipeline Stages</h2>
        <span className="badge badge-neutral">
          {currentStageObj ? `Active: ${currentStageObj.label}` : "Ready"}
        </span>
      </div>
      <div className="timeline" role="list">
        {STAGE_ORDER.map((st, idx) => {
          const status = stages[st.key];
          const cls =
            status === "active"
              ? "stage-pill active"
              : status === "done"
                ? "stage-pill done"
                : "stage-pill";
          const icon = status === "done" ? "✓" : status === "active" ? "●" : `${idx + 1}`;
          const statusWord =
            status === "done" ? "Done" : status === "active" ? "Running" : "Pending";

          return (
            <div
              key={st.key}
              role="listitem"
              className={cls}
              aria-current={status === "active" ? "true" : undefined}
              title={st.detail}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>
                  <span aria-hidden="true">{icon} </span>
                  {st.label}
                </strong>
                <span>{statusWord}</span>
              </div>
            </div>
          );
        })}
      </div>
      {currentStageObj && (
        <p style={{ margin: "10px 0 0", color: "var(--text-muted)" }}>
          {currentStageObj.label}: {currentStageObj.detail}
        </p>
      )}
    </section>
  );
}
