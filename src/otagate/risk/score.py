"""Risk score and test tier calculation from safety impact graph."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from otagate.risk.graph import ImpactGraph


def _as_float(val: Any, field: str, tier_id: int) -> float:
    """Parse a finite numeric threshold while rejecting booleans and strings."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f"Tier {tier_id} field '{field}' must be numeric, got {val!r}")
    return float(val)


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
    """Test budget tier thresholds and settings loaded from config/tiers.yaml."""

    tiers: dict[int, dict[str, Any]]
    unmapped_tier: int

    def __post_init__(self) -> None:
        if not isinstance(self.tiers, dict) or not self.tiers:
            raise ValueError("tiers configuration must define a non-empty 'tiers' mapping")
        if 0 not in self.tiers:
            raise ValueError("tiers configuration must define Tier 0")
        if self.unmapped_tier not in self.tiers:
            raise ValueError(f"unmapped_tier {self.unmapped_tier} is not defined in tiers")

        parsed: list[tuple[int, float, float | None]] = []
        for tier_id, entry in self.tiers.items():
            if isinstance(tier_id, bool) or not isinstance(tier_id, int):
                raise TypeError(f"Tier key must be an integer, got {tier_id!r}")
            if not isinstance(entry, dict):
                raise TypeError(f"Tier {tier_id} configuration must be a mapping")
            budget = entry.get("budget")
            if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
                raise ValueError(f"Tier {tier_id} 'budget' must be a positive integer")
            if "min_score" not in entry or entry["min_score"] is None:
                raise ValueError(f"Tier {tier_id} must define numeric 'min_score'")
            min_s = _as_float(entry["min_score"], "min_score", tier_id)
            raw_max = entry.get("max_score")
            max_s = None if raw_max is None else _as_float(raw_max, "max_score", tier_id)
            if max_s is not None and max_s <= min_s:
                raise ValueError(
                    f"Tier {tier_id} 'max_score' ({max_s}) must exceed 'min_score' ({min_s})"
                )
            parsed.append((tier_id, min_s, max_s))

        parsed.sort(key=lambda item: (item[1], item[0]))
        for idx, (tier_id, min_s, max_s) in enumerate(parsed):
            is_last = idx == len(parsed) - 1
            if not is_last and max_s is None:
                raise ValueError(
                    f"Only the highest tier may omit upper bound; tier {tier_id} has max_score=null"
                )
            if not is_last and max_s is not None:
                next_tier, next_min, _ = parsed[idx + 1]
                if next_min < max_s - 1e-9:
                    raise ValueError(
                        f"Overlapping score thresholds between tier {tier_id} and {next_tier}"
                    )
                if next_min > max_s + 1e-9:
                    raise ValueError(
                        f"Gap in score thresholds between tier {tier_id} and {next_tier}"
                    )

    @classmethod
    def from_yaml(cls, config_path: Path | str) -> "TierConfig":
        with open(config_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise TypeError(f"Expected mapping in tier config: {config_path}")
        raw_tiers = data.get("tiers")
        if not isinstance(raw_tiers, dict) or not raw_tiers:
            raise ValueError(f"Missing or invalid 'tiers' mapping in {config_path}")
        if "unmapped_tier" not in data:
            raise ValueError(f"Missing 'unmapped_tier' in {config_path}")
        return cls(
            tiers={int(k): v for k, v in raw_tiers.items()},
            unmapped_tier=int(data["unmapped_tier"]),
        )

    def tier_for_score(self, score: float) -> int:
        """Resolve the configured tier ID for a non-negative risk score using half-open bounds."""
        ordered = sorted(
            self.tiers.items(),
            key=lambda item: (float(item[1]["min_score"]), item[0]),
        )
        for tier_id, entry in ordered:
            min_s = float(entry["min_score"])
            raw_max = entry.get("max_score")
            max_s = None if raw_max is None else float(raw_max)
            if score >= min_s and (max_s is None or score < max_s):
                return tier_id
        if score < float(ordered[0][1]["min_score"]):
            return ordered[0][0]
        return ordered[-1][0]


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

    # Determine tier dynamically from configured thresholds in tiers.yaml
    assigned_tier = tier_config.tier_for_score(total_score)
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
