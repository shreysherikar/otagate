import type { components } from "./openapi";

export type HealthResponse = components["schemas"]["HealthResponse"];
export type ReleaseInfo = components["schemas"]["ReleaseInfo"];
export type GateRunRequest = components["schemas"]["GateRunRequest"];
export type GateRunCreateResponse = components["schemas"]["GateRunCreateResponse"];
export type GateRunSummary = components["schemas"]["GateRunSummary"];
export type ReplayVerifyResponse = components["schemas"]["ReplayVerifyResponse"];
export type TraceResponse = components["schemas"]["TraceResponse"];
export type ImpactGraphResponse = components["schemas"]["ImpactGraphResponse"];
export type ImpactGraphNode = components["schemas"]["ImpactGraphNode"];
export type ImpactGraphEdge = components["schemas"]["ImpactGraphEdge"];
export type EvidenceMetadataResponse = components["schemas"]["EvidenceMetadataResponse"];
export type ShrunkScenarioResponse = components["schemas"]["ShrunkScenarioResponse"];
export type ExperimentSummaryResponse = components["schemas"]["ExperimentSummaryResponse"];
export type ExperimentSummaryRow = components["schemas"]["ExperimentSummaryRow"];
export type NonRareAggregate = components["schemas"]["NonRareAggregate"];
export type FaultRateStats = components["schemas"]["FaultRateStats"];
export type StatusResponse = components["schemas"]["StatusResponse"];

export type RaceFaultInfo = components["schemas"]["RaceFaultInfo"];
export type RaceStartRequest = components["schemas"]["RaceStartRequest"];
export type RaceStartResponse = components["schemas"]["RaceStartResponse"];
export type RaceTickEvent = components["schemas"]["RaceTickEvent"];
export type RaceSummaryEvent = components["schemas"]["RaceSummaryEvent"];
export type RaceEvent = RaceTickEvent | RaceSummaryEvent;
export type RaceBatchRequest = components["schemas"]["RaceBatchRequest"];
export type RaceBatchResponse = components["schemas"]["RaceBatchResponse"];
export type RaceHeadToHead = components["schemas"]["RaceHeadToHead"];
export type CoverageComparisonResponse = components["schemas"]["CoverageComparisonResponse"];

export type GateStartedEvent = components["schemas"]["GateStartedEvent"];
export type StageEvent = components["schemas"]["StageEvent"];
export type DiffEvent = components["schemas"]["DiffEvent"];
export type ImpactEvent = components["schemas"]["ImpactEvent"];
export type RiskEvent = components["schemas"]["RiskEvent"];
export type RunEvent = components["schemas"]["RunEvent"];
export type CoverageEvent = components["schemas"]["CoverageEvent"];
export type VerdictEvent = components["schemas"]["VerdictEvent"];
export type CoverageDict = components["schemas"]["CoverageDict"];

export type GateEvent =
  | GateStartedEvent
  | StageEvent
  | DiffEvent
  | ImpactEvent
  | RiskEvent
  | RunEvent
  | CoverageEvent
  | VerdictEvent;

export interface ShrunkPayload {
  scenario: Record<string, number>;
  original_scenario: Record<string, number>;
  seed: number;
  necessary_parameters: string[];
  evaluations: number;
  note: string;
}
