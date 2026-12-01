"""Pydantic schemas for gate events, payloads, and API interfaces."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class BaseEvent(BaseModel):
    """Base event model with timestamp and run identifier."""

    type: str
    ts: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    gate_run_id: str


class GateStartedEvent(BaseEvent):
    """Event emitted when a gate run begins."""

    type: Literal["gate_started"] = "gate_started"
    base: str
    head: str
    base_sha: str
    head_sha: str
    seed: int
    budget_override: int | None = None


class StageEvent(BaseEvent):
    """Event emitted at stage boundaries."""

    type: Literal["stage"] = "stage"
    name: Literal["diff", "impact", "risk", "select", "simulate", "oracle", "verdict"]
    status: Literal["started", "done"]


class DiffFile(BaseModel):
    """Metadata for a changed file in a release diff."""

    path: str
    added: int
    removed: int
    blocks_touched: list[str] = Field(default_factory=list)


class DiffEvent(BaseEvent):
    """Event emitted with diff analysis results."""

    type: Literal["diff"] = "diff"
    files: list[DiffFile]
    patch: str
    truncated: bool = False


class ReachableRequirement(BaseModel):
    """Requirement reachable from touched architectural blocks."""

    id: str
    distance: int
    criticality: int


class ImpactEvent(BaseEvent):
    """Event emitted with architectural impact analysis."""

    type: Literal["impact"] = "impact"
    blocks: list[str]
    reachable_requirements: list[ReachableRequirement]
    graph_subset: dict[str, Any] = Field(default_factory=dict)


class RiskTermItem(BaseModel):
    """Single term in the risk score formula summation."""

    requirement: str
    criticality: int
    distance: int
    via_block: str
    contribution: float


class RiskEvent(BaseEvent):
    """Event emitted with computed risk metrics and scenario budget."""

    type: Literal["risk"] = "risk"
    score: float
    terms: list[RiskTermItem]
    tier: int
    budget: int


class RunResultDict(BaseModel):
    """Serialized summary of a single simulation role execution."""

    min_gap: float
    collided: bool
    impact: float
    peak_decel: float
    m_trig: float = 0.0
    m_gate: float = 0.0
    m_lat: float = 0.0


class RunEvent(BaseEvent):
    """Event emitted for each executed scenario run."""

    type: Literal["run"] = "run"
    index: int
    source: Literal["near_miss", "false_activation_probe", "fresh"]
    scenario: dict[str, float]
    seed: int
    baseline: RunResultDict
    candidate: RunResultDict
    coast: RunResultDict
    req01: bool
    req02: bool
    violated: bool


class CoverageDict(BaseModel):
    """Comprehensive test domain and safety coverage metrics."""

    runs: int
    near_miss_replays: int
    false_activation_probes: int
    fresh_samples: int
    behaviour_differed_from_baseline: int
    req01_checked: int
    req02_checked: int
    operating_domain_cells: str
    mc_dc: str = "not measured"


class CoverageEvent(BaseEvent):
    """Event emitted with current or final coverage metrics."""

    type: Literal["coverage"] = "coverage"
    coverage: CoverageDict


class VerdictEvent(BaseEvent):
    """Final decision event emitted at pipeline termination."""

    type: Literal["verdict"] = "verdict"
    verdict: Literal["GO", "NO-GO"]
    runs: int
    first_failure_run: int | None = None
    evidence_dir: str


GateEvent = Annotated[
    GateStartedEvent
    | StageEvent
    | DiffEvent
    | ImpactEvent
    | RiskEvent
    | RunEvent
    | CoverageEvent
    | VerdictEvent,
    Field(discriminator="type"),
]


SIMULATOR_DISCLAIMER = "Simulated: kinematic AEB model (not CARLA)"


class HealthResponse(BaseModel):
    """API health and environment version summary."""

    status: str
    simulator_label: str = SIMULATOR_DISCLAIMER
    versions: dict[str, str]
    corpus_available: bool
    corpus_hash: str | None = None
    baseline_sha: str | None = None
    repo_root: str


class ReleaseInfo(BaseModel):
    """Metadata and static diff risk assessment for a repository release ref."""

    ref: str
    sha: str
    subject: str
    blocks: list[str]
    score: float
    tier: int
    budget: int
    group: str


class GateRunRequest(BaseModel):
    """Request payload to start a gate evaluation run."""

    base: str = "baseline"
    head: str
    seed: int = 1
    budget: int | None = Field(default=None, ge=1, le=10000)
    pace_ms: int = Field(default=0, ge=0, le=2000)
    full: bool = False


class GateRunCreateResponse(BaseModel):
    """Response returned when a gate run is created or retrieved from cache."""

    gate_run_id: str
    status: str
    cached: bool = False


class GateRunSummary(BaseModel):
    """Summary of an active or completed gate run."""

    gate_run_id: str
    status: Literal["running", "completed", "failed"]
    base: str
    head: str
    base_sha: str
    head_sha: str
    seed: int
    verdict: Literal["GO", "NO-GO"] | None = None
    tier: int | None = None
    budget: int | None = None
    risk_score: float | None = None
    runs: int = 0
    first_failure_run: int | None = None
    blocks: list[str] = Field(default_factory=list)
    coverage: CoverageDict | None = None
    evidence_dir: str | None = None
    evidence_id: str | None = None
    elapsed_ms: float | None = None
    simulator_label: str = SIMULATOR_DISCLAIMER
    error: str | None = None


class ReplayVerifyResponse(BaseModel):
    """Response payload for deterministic counterexample replay verification."""

    success: bool
    status: str
    counterexample_index: int
    differences: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class TraceResponse(BaseModel):
    """Trajectory trace arrays for counterexample replay visualization."""

    role: Literal["baseline", "candidate", "coast"]
    counterexample_index: int
    length: int
    full_length: int
    downsampled: bool
    simulator_label: str = SIMULATOR_DISCLAIMER
    t: list[float]
    ego_x: list[float]
    lead_x: list[float]
    ego_v: list[float]
    lead_v: list[float]
    gap: list[float]
    decel_cmd: list[float]
    decel_applied: list[float]
    brake_on: list[int]
    a_req: list[float]
    track_ok: list[int]
    min_gap: float | None = None
    collided: bool | None = None
    impact: float | None = None
    peak_decel: float | None = None


class ImpactGraphNode(BaseModel):
    """Node entry for the declarative safety impact graph."""

    id: str
    kind: Literal["block", "signal", "requirement", "hazard"]
    label: str
    description: str | None = None
    criticality: int | None = None
    severity: str | None = None


class ImpactGraphEdge(BaseModel):
    """Directed edge connecting nodes in the safety impact graph."""

    source: str
    target: str


class ImpactGraphResponse(BaseModel):
    """Full declarative safety impact graph payload."""

    nodes: list[ImpactGraphNode]
    edges: list[ImpactGraphEdge]
    criticalities: dict[str, int]
    assumptions_note: str = "Weights and thresholds are placeholders for a real hazard analysis."


class ExperimentSummaryRow(BaseModel):
    """Single aggregated row read from results/summary.csv."""

    set: str
    N: int
    method: str
    rate: float
    lo: float
    hi: float


class ArtifactFileMeta(BaseModel):
    """Provenance metadata for a precomputed experiment artifact."""

    path: str
    sha256: str
    modified_at: str


class NonRareAggregate(BaseModel):
    """Aggregate N=100 detection rates computed across non-rare fault subsets."""

    set_id: str
    label: str
    fault_count: int
    budget: int
    rates: dict[str, float]


class FaultRateStats(BaseModel):
    """Empirical per-fault detection rates read from results/results.json."""

    fault_id: int
    rare: bool
    n100_ours: float
    n100_random: float
    n500_ours: float
    n500_random: float


class ExperimentSummaryResponse(BaseModel):
    """Aggregated experimental evaluation results loaded from disk."""

    summary_rows: list[ExperimentSummaryRow]
    non_rare_summary: list[NonRareAggregate] = Field(default_factory=list)
    fault_stats: dict[str, FaultRateStats] = Field(default_factory=dict)
    stream: dict[str, Any] | None = None
    sensitivity: dict[str, Any] | None = None
    files: list[ArtifactFileMeta] = Field(default_factory=list)
    simulator_label: str = SIMULATOR_DISCLAIMER


class StatusResponse(BaseModel):
    """Honesty inventory of implemented versus planned capabilities."""

    implemented: list[str]
    planned: list[str]
    source_file: str


class EvidenceFileItem(BaseModel):
    """Metadata for a single file inside an evidence pack directory."""

    path: str
    size_bytes: int


class EvidenceMetadataResponse(BaseModel):
    """File listing, provenance, and reproduction commands for an evidence pack."""

    evidence_id: str
    files: list[EvidenceFileItem]
    provenance: dict[str, Any]
    reproduce_md: str
    reproduce_commands: list[str]


class ShrunkScenarioResponse(BaseModel):
    """Heuristic shrunk counterexample payload if generated for a counterexample."""

    exists: bool
    counterexample_index: int
    data: dict[str, Any] | None = None


class RaceFaultInfo(BaseModel):
    """Selectable fault metadata for lockstep strategy racing."""

    fault_id: int
    label: str
    ref: str
    block: str
    rare: bool
    kind: Literal["hand", "auto"]
    screen_rate: float | None = None


class RaceStartRequest(BaseModel):
    """Payload to start a lockstep race between two scenario strategies."""

    fault_id: int = 11
    methods: tuple[str, str] = ("random", "ours")
    budget: int = Field(default=500, ge=1, le=2000)
    seeds: tuple[int, int] = (3000, 3000)


class RaceStartResponse(BaseModel):
    """Identifier and status of a newly started strategy race."""

    race_id: str
    status: str


class RaceTickEvent(BaseModel):
    """Single lockstep trial outcome emitted by a strategy lane."""

    type: Literal["race_tick"] = "race_tick"
    index: int
    method: str
    caught: bool
    source: str
    req01: bool
    req02: bool


class RaceSummaryEvent(BaseModel):
    """Final completion summary of a lockstep race."""

    type: Literal["race_summary"] = "race_summary"
    fault_id: int
    methods: list[str]
    budget: int
    seeds: list[int]
    first: dict[str, int | None]
    runs_used: dict[str, int]


RaceEvent = Annotated[
    RaceTickEvent | RaceSummaryEvent,
    Field(discriminator="type"),
]


class RaceBatchRequest(BaseModel):
    """Request payload for repeated multi-seed race execution."""

    fault_id: int = 11
    methods: tuple[str, str] = ("random", "ours")
    budget: int = Field(default=500, ge=1, le=2000)
    n_seeds: int = Field(default=40, ge=1, le=60)
    seed_start: int = 3000


class RaceBatchSeedResult(BaseModel):
    """Per-seed first-detection counts from a batch race."""

    seed: int
    first: dict[str, int | None]


class RaceHeadToHead(BaseModel):
    """Seed-by-seed head-to-head detection comparison across a multi-seed batch."""

    earlier_counts: dict[str, int]
    ties: int
    missed_counts: dict[str, int]


class RaceBatchResponse(BaseModel):
    """Distribution of detection counts across multiple seeds."""

    fault_id: int
    methods: list[str]
    budget: int
    n_seeds: int
    elapsed_ms: float
    results: list[RaceBatchSeedResult]
    caught_rate: dict[str, float]
    median_runs: dict[str, float | None]
    head_to_head: RaceHeadToHead | None = None
    simulator_label: str = SIMULATOR_DISCLAIMER


class CoverageComparisonResponse(BaseModel):
    """Measured scenario distribution comparison between random sampling and ours."""

    methods: dict[str, dict[str, float]]
    simulator_label: str = SIMULATOR_DISCLAIMER
