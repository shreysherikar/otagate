import type {
  CoverageComparisonResponse,
  EvidenceMetadataResponse,
  ExperimentSummaryResponse,
  GateRunCreateResponse,
  GateRunRequest,
  GateRunSummary,
  HealthResponse,
  ImpactGraphResponse,
  RaceBatchRequest,
  RaceBatchResponse,
  RaceFaultInfo,
  RaceStartRequest,
  RaceStartResponse,
  ReleaseInfo,
  ReplayVerifyResponse,
  ShrunkScenarioResponse,
  StatusResponse,
  TraceResponse,
} from "./types";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let msg = `${resp.status} ${resp.statusText}`;
    try {
      const errBody = (await resp.json()) as { detail?: string };
      if (errBody.detail) {
        msg = errBody.detail;
      }
    } catch {
      // Fallback to status line
    }
    throw new ApiError(resp.status, msg);
  }
  return (await resp.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return fetchJson<HealthResponse>("/api/health");
}

export function fetchReleases(): Promise<ReleaseInfo[]> {
  return fetchJson<ReleaseInfo[]>("/api/releases");
}

export function fetchImpactGraph(): Promise<ImpactGraphResponse> {
  return fetchJson<ImpactGraphResponse>("/api/impact-graph");
}

export function startGateRun(
  body: GateRunRequest,
  fresh = false,
): Promise<GateRunCreateResponse> {
  const qs = fresh ? "?fresh=true" : "";
  return fetchJson<GateRunCreateResponse>(`/api/gate/runs${qs}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fetchGateRunSummary(runId: string): Promise<GateRunSummary> {
  return fetchJson<GateRunSummary>(`/api/gate/runs/${encodeURIComponent(runId)}`);
}

export function verifyGateRun(runId: string, counterexample = 1): Promise<ReplayVerifyResponse> {
  return fetchJson<ReplayVerifyResponse>(
    `/api/gate/runs/${encodeURIComponent(runId)}/verify?counterexample=${counterexample}`,
    { method: "POST" },
  );
}

export function fetchTrace(
  evidenceId: string,
  role: "baseline" | "candidate" | "coast",
  n = 1,
  full = false,
): Promise<TraceResponse> {
  const fullVal = full ? 1 : 0;
  return fetchJson<TraceResponse>(
    `/api/evidence/${encodeURIComponent(evidenceId)}/trace?n=${n}&role=${role}&full=${fullVal}`,
  );
}

export function fetchEvidenceFiles(evidenceId: string): Promise<EvidenceMetadataResponse> {
  return fetchJson<EvidenceMetadataResponse>(
    `/api/evidence/${encodeURIComponent(evidenceId)}/files`,
  );
}

export function fetchEvidenceShrunk(
  evidenceId: string,
  n = 1,
): Promise<ShrunkScenarioResponse> {
  return fetchJson<ShrunkScenarioResponse>(
    `/api/evidence/${encodeURIComponent(evidenceId)}/shrunk?n=${n}`,
  );
}

export function fetchExperimentsSummary(): Promise<ExperimentSummaryResponse> {
  return fetchJson<ExperimentSummaryResponse>("/api/experiments/summary");
}

export function fetchRaceFaults(): Promise<RaceFaultInfo[]> {
  return fetchJson<RaceFaultInfo[]>("/api/experiments/faults");
}

export function startRace(body: RaceStartRequest): Promise<RaceStartResponse> {
  return fetchJson<RaceStartResponse>("/api/experiments/race", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function runRaceBatch(body: RaceBatchRequest): Promise<RaceBatchResponse> {
  return fetchJson<RaceBatchResponse>("/api/experiments/race/batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fetchCoverageComparison(): Promise<CoverageComparisonResponse> {
  return fetchJson<CoverageComparisonResponse>("/api/experiments/coverage");
}

export function fetchStatus(): Promise<StatusResponse> {
  return fetchJson<StatusResponse>("/api/status");
}

export async function fetchLimitationsHtml(): Promise<string> {
  const resp = await fetch("/api/limitations");
  if (!resp.ok) {
    throw new ApiError(resp.status, `${resp.status} ${resp.statusText}`);
  }
  return await resp.text();
}
