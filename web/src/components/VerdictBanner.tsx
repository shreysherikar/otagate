import type { RunEvent, VerdictEvent } from "../api/types";

interface VerdictBannerProps {
  verdict: VerdictEvent;
  firstFailure: RunEvent | null;
  onNavigateStatus: () => void;
}

export function VerdictBanner({
  verdict,
  firstFailure,
  onNavigateStatus,
}: VerdictBannerProps) {
  if (verdict.verdict === "NO-GO") {
    let headline = `Regression detected at run ${verdict.first_failure_run ?? verdict.runs}`;
    if (firstFailure) {
      const candImpactKmh = (firstFailure.candidate.impact * 3.6).toFixed(1);
      const baseGapM = firstFailure.baseline.min_gap.toFixed(2);
      if (firstFailure.candidate.collided && !firstFailure.baseline.collided) {
        headline = `Candidate collides at ${candImpactKmh} km/h where baseline stopped ${baseGapM} m short`;
      } else if (firstFailure.req02) {
        headline = `Candidate triggered false braking (${firstFailure.candidate.peak_decel.toFixed(2)} m/s²) where coasting was clear`;
      } else if (firstFailure.candidate.collided) {
        headline = `Candidate impact speed escalated to ${candImpactKmh} km/h at run ${firstFailure.index}`;
      }
    }

    return (
      <section
        className="verdict-banner nogo"
        role="region"
        aria-label="Gate verdict"
        data-testid="verdict-banner"
      >
        <div>
          <div className="badge badge-red" style={{ marginBottom: 8 }}>
            <span aria-hidden="true">✕</span> Verdict: NO-GO
          </div>
          <h2 className="verdict-headline">{headline}</h2>
          <p className="verdict-sub">
            Failed on run {verdict.first_failure_run ?? verdict.runs} of {verdict.runs} executed trials
            {firstFailure ? ` (${firstFailure.source}, seed ${firstFailure.seed})` : ""}.
          </p>
        </div>
        <div>
          <span className="badge badge-neutral">Simulated: kinematic AEB model (not CARLA)</span>
        </div>
      </section>
    );
  }

  return (
    <section
      className="verdict-banner go"
      role="region"
      aria-label="Gate verdict"
      data-testid="verdict-banner"
    >
      <div>
        <div className="badge badge-green" style={{ marginBottom: 8 }}>
          <span aria-hidden="true">✓</span> Verdict: GO
        </div>
        <h2 className="verdict-headline">
          No regression found within this budget ({verdict.runs} runs)
        </h2>
        <p className="verdict-sub">
          Zero requirement violations observed within tested operating budget.{" "}
          <a
            href="/status"
            className="btn btn-sm"
            onClick={(e) => {
              e.preventDefault();
              onNavigateStatus();
            }}
            style={{ marginLeft: 4 }}
          >
            Read model limitations
          </a>
        </p>
      </div>
      <div>
        <span className="badge badge-neutral">Simulated: kinematic AEB model (not CARLA)</span>
      </div>
    </section>
  );
}
