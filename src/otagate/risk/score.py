"""Risk score and test tier calculation from safety impact graph."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from otagate.risk.graph import ImpactGraph


@dataclass(frozen=True)
class RiskTerm:
    """Contribution of a single reachable requirement to the risk score."""

    requirement: str
    criticality: int
    distance: int
    via_block: str
    contribution: float


@dataclass(frozen=True)
class TierConfig:
    """Test budget tier thresholds and settings."""

    tiers: dict[int, dict]
    unmapped_tier: int

    @classmethod
    def from_yaml(cls, config_path: Path | str) -> "TierConfig":
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return cls(
            tiers={int(k): v for k, v in data.get("tiers", {}).items()},
            unmapped_tier=int(data.get("unmapped_tier", 2)),
        )


@dataclass(frozen=True)
class RiskResult:
    """Overall outcome of safety risk assessment."""

    score: float
    terms: list[RiskTerm]
    tier: int
    budget: int
    unmapped: bool
    is_non_functional: bool
    warning: str | None = None


def risk(
    blocks: set[str],
    graph: ImpactGraph,
    tier_config: TierConfig,
    unmapped: bool = False,
    is_non_functional: bool = False,
    warning: str | None = None,
) -> RiskResult:
    """Compute risk score, reachable terms, test tier, and scenario budget.

    Parameters
    ----------
    blocks : set[str]
        Architectural blocks touched by the diff.
    graph : ImpactGraph
        Safety impact graph connecting blocks to safety requirements.
    tier_config : TierConfig
        Tier threshold and budget configuration.
    unmapped : bool
        Whether changes occurred that could not be mapped to any known block.
    is_non_functional : bool
        Whether changes were strictly non-functional (comments, docs, HMI strings).
    warning : str | None
        Optional diagnostic warning.
    """
    # Fail-safe rule: unmapped change forces highest tier
    if unmapped:
        tier = tier_config.unmapped_tier
        budget = int(tier_config.tiers[tier]["budget"])
        warn = warning or "Unmapped change in safety file: escalated to highest tier"
        return RiskResult(
            score=9.0,  # highest tier placeholder score
            terms=[],
            tier=tier,
            budget=budget,
            unmapped=True,
            is_non_functional=False,
            warning=warn,
        )

    if not blocks or is_non_functional:
        tier_0 = tier_config.tiers[0]
        return RiskResult(
            score=0.0,
            terms=[],
            tier=0,
            budget=int(tier_0["budget"]),
            unmapped=False,
            is_non_functional=True,
            warning=warning,
        )

    reachable = graph.reachable_requirements(blocks)
    terms: list[RiskTerm] = []
    total_score = 0.0

    for req_id, (dist, closest_block) in sorted(reachable.items()):
        req_info = graph.requirements[req_id]
        crit = req_info.criticality
        contrib = crit / dist
        total_score += contrib
        terms.append(
            RiskTerm(
                requirement=req_info.name,
                criticality=crit,
                distance=dist,
                via_block=closest_block,
                contribution=contrib,
            )
        )

    # Determine tier based on total_score
    assigned_tier: int = 0
    assigned_budget: int = int(tier_config.tiers[0]["budget"])

    # Score < 3.0 -> Tier 0
    # 3.0 <= Score < 7.0 -> Tier 1
    # Score >= 7.0 -> Tier 2
    if total_score >= 7.0:
        assigned_tier = 2
    elif total_score >= 3.0:
        assigned_tier = 1
    else:
        assigned_tier = 0

    assigned_budget = int(tier_config.tiers[assigned_tier]["budget"])

    return RiskResult(
        score=total_score,
        terms=terms,
        tier=assigned_tier,
        budget=assigned_budget,
        unmapped=False,
        is_non_functional=False,
        warning=warning,
    )
