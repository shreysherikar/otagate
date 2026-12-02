import type {
  CoverageDict,
  DiffEvent,
  GateEvent,
  GateStartedEvent,
  ImpactEvent,
  RiskEvent,
  RunEvent,
  VerdictEvent,
} from "../api/types";

export type StageName =
  | "diff"
  | "impact"
  | "risk"
  | "select"
  | "simulate"
  | "oracle"
  | "verdict";

export type StageStatus = "pending" | "active" | "done";

export interface LiveCountersState {
  runs: number;
  near_miss_replays: number;
  false_activation_probes: number;
  fresh_samples: number;
  behaviour_differed_from_baseline: number;
  req01_checked: number;
  req02_checked: number;
  cellsVisitedCount: number;
  operating_domain_cells: string;
  mc_dc: string;
}

export interface GateViewState {
  runId: string | null;
  cached: boolean;
  status: "idle" | "connecting" | "streaming" | "replaying" | "completed" | "error";
  error: string | null;
  reconnecting: boolean;
  backendCompleted: boolean;
  backendElapsedMs: number | null;
  playbackElapsedMs: number | null;
  started: GateStartedEvent | null;
  stages: Record<StageName, StageStatus>;
  activeStage: StageName | null;
  diff: DiffEvent | null;
  impact: ImpactEvent | null;
  risk: RiskEvent | null;
  runs: RunEvent[];
  firstFailureRun: RunEvent | null;
  coverage: LiveCountersState;
  verdict: VerdictEvent | null;
  visitedCells: Record<string, true>;
}

const INITIAL_STAGES: Record<StageName, StageStatus> = {
  diff: "pending",
  impact: "pending",
  risk: "pending",
  select: "pending",
  simulate: "pending",
  oracle: "pending",
  verdict: "pending",
};

const INITIAL_COVERAGE: LiveCountersState = {
  runs: 0,
  near_miss_replays: 0,
  false_activation_probes: 0,
  fresh_samples: 0,
  behaviour_differed_from_baseline: 0,
  req01_checked: 0,
  req02_checked: 0,
  cellsVisitedCount: 0,
  operating_domain_cells: "0 of 576",
  mc_dc: "not measured",
};

export const INITIAL_GATE_STATE: GateViewState = {
  runId: null,
  cached: false,
  status: "idle",
  error: null,
  reconnecting: false,
  backendCompleted: false,
  backendElapsedMs: null,
  playbackElapsedMs: null,
  started: null,
  stages: { ...INITIAL_STAGES },
  activeStage: null,
  diff: null,
  impact: null,
  risk: null,
  runs: [],
  firstFailureRun: null,
  coverage: { ...INITIAL_COVERAGE },
  verdict: null,
  visitedCells: {},
};

export type GateAction =
  | { type: "RESET_FOR_RUN"; runId: string; cached: boolean }
  | { type: "APPLY_EVENT"; event: GateEvent }
  | { type: "APPLY_EVENTS_BATCH"; events: GateEvent[] }
  | { type: "SET_BACKEND_META"; completed: boolean; elapsedMs: number | null }
  | { type: "SET_PLAYBACK_ELAPSED"; elapsedMs: number }
  | { type: "SET_RECONNECTING"; reconnecting: boolean }
  | { type: "SET_REPLAYING"; isReplaying: boolean }
  | { type: "SET_ERROR"; message: string };

function cellKey(sc: Record<string, number>): string {
  const bin = (val: number, lo: number, hi: number, n: number): number => {
    const idx = Math.floor(((val - lo) / (hi - lo)) * n);
    return Math.min(Math.max(idx, 0), n - 1);
  };
  const b0 = bin(sc.v0 ?? 15, 15, 60, 4);
  const b1 = bin(sc.gap0 ?? 15, 15, 80, 4);
  const b2 = bin(sc.vl_frac ?? 0, 0, 1.1, 4);
  const b4 = bin(sc.mu ?? 0.4, 0.4, 1.0, 3);
  const b5 = bin(sc.lat ?? 0, 0, 3.2, 3);
  return `${b0}:${b1}:${b2}:${b4}:${b5}`;
}

function applySingleEvent(state: GateViewState, evt: GateEvent): GateViewState {
  switch (evt.type) {
    case "gate_started":
      return {
        ...state,
        status: "streaming",
        started: evt,
      };
    case "stage": {
      const nextStages = {
        ...state.stages,
        [evt.name]: evt.status === "started" ? "active" : "done",
      };
      return {
        ...state,
        stages: nextStages,
        activeStage: evt.status === "started" ? evt.name : state.activeStage,
      };
    }
    case "diff":
      return { ...state, diff: evt };
    case "impact":
      return { ...state, impact: evt };
    case "risk":
      return { ...state, risk: evt };
    case "run": {
      const runs = [...state.runs, evt];
      const key = cellKey(evt.scenario);
      const nextCells = state.visitedCells[key]
        ? state.visitedCells
        : { ...state.visitedCells, [key]: true as const };
      const cellsCount = Object.keys(nextCells).length;
      const behavDiff =
        Math.abs(evt.candidate.peak_decel - evt.baseline.peak_decel) > 1e-6 ||
        Math.abs(evt.candidate.min_gap - evt.baseline.min_gap) > 1e-6;
      const overlap = Math.abs(evt.scenario.lat ?? 99) < 1.8;
      const coastSafe = !evt.coast.collided && (evt.coast.min_gap > 5.0 || !overlap);

      const nextCov: LiveCountersState = {
        runs: state.coverage.runs + 1,
        near_miss_replays:
          state.coverage.near_miss_replays + (evt.source === "near_miss" ? 1 : 0),
        false_activation_probes:
          state.coverage.false_activation_probes +
          (evt.source === "false_activation_probe" ? 1 : 0),
        fresh_samples: state.coverage.fresh_samples + (evt.source === "fresh" ? 1 : 0),
        behaviour_differed_from_baseline:
          state.coverage.behaviour_differed_from_baseline + (behavDiff ? 1 : 0),
        req01_checked: state.coverage.req01_checked + (overlap ? 1 : 0),
        req02_checked: state.coverage.req02_checked + (coastSafe ? 1 : 0),
        cellsVisitedCount: cellsCount,
        operating_domain_cells: `${cellsCount} of 576`,
        mc_dc: "not measured",
      };

      const firstFail =
        state.firstFailureRun === null && evt.violated ? evt : state.firstFailureRun;

      return {
        ...state,
        runs,
        visitedCells: nextCells,
        coverage: nextCov,
        firstFailureRun: firstFail,
      };
    }
    case "coverage": {
      const c: CoverageDict = evt.coverage;
      const visitedNum = Number.parseInt(c.operating_domain_cells.split(" ")[0] ?? "0", 10);
      return {
        ...state,
        coverage: {
          ...c,
          cellsVisitedCount: Number.isNaN(visitedNum)
            ? state.coverage.cellsVisitedCount
            : visitedNum,
        },
      };
    }
    case "verdict":
      return {
        ...state,
        verdict: evt,
        status: "completed",
        activeStage: null,
        reconnecting: false,
      };
  }
}

export function gateReducer(state: GateViewState, action: GateAction): GateViewState {
  switch (action.type) {
    case "RESET_FOR_RUN":
      return {
        ...INITIAL_GATE_STATE,
        stages: { ...INITIAL_STAGES },
        coverage: { ...INITIAL_COVERAGE },
        runId: action.runId,
        cached: action.cached,
        status: "connecting",
      };
    case "APPLY_EVENT":
      return applySingleEvent(state, action.event);
    case "APPLY_EVENTS_BATCH": {
      let next = state;
      for (const evt of action.events) {
        next = applySingleEvent(next, evt);
      }
      return next;
    }
    case "SET_BACKEND_META":
      return {
        ...state,
        backendCompleted: action.completed,
        backendElapsedMs: action.elapsedMs ?? state.backendElapsedMs,
      };
    case "SET_PLAYBACK_ELAPSED":
      return {
        ...state,
        playbackElapsedMs: action.elapsedMs,
      };
    case "SET_RECONNECTING":
      return { ...state, reconnecting: action.reconnecting };
    case "SET_REPLAYING":
      return {
        ...state,
        status:
          state.verdict !== null
            ? "completed"
            : action.isReplaying
              ? "replaying"
              : state.status,
      };
    case "SET_ERROR":
      return {
        ...state,
        status: "error",
        error: action.message,
        reconnecting: false,
      };
  }
}
