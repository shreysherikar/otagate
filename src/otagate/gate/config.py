"""Gate configuration resolving configuration files and cache paths."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GateConfig:
    """Paths and settings for the Gate engine."""

    blocks_yaml: Path
    impact_graph_yaml: Path
    tiers_yaml: Path
    oracle_yaml: Path
    cache_dir: Path
    evidence_dir: Path

    @classmethod
    def load_default(cls, repo_root: Path | str | None = None) -> "GateConfig":
        """Resolve standard configuration file locations relative to repository root."""
        if repo_root is None:
            root = Path(__file__).resolve().parent.parent.parent.parent
        else:
            root = Path(repo_root)

        return cls(
            blocks_yaml=root / "config" / "blocks.yaml",
            impact_graph_yaml=root / "config" / "impact_graph.yaml",
            tiers_yaml=root / "config" / "tiers.yaml",
            oracle_yaml=root / "config" / "oracle.yaml",
            cache_dir=root / ".otagate_cache" / "engines",
            evidence_dir=root / "evidence",
        )
