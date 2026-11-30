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
