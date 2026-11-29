"""Declarative safety impact graph model and traversal."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class RequirementInfo:
    id: str
    name: str
    description: str
    criticality: int
    hazard: str


@dataclass(frozen=True)
class HazardInfo:
    id: str
    name: str
    severity: str


class ImpactGraph:
    """Directed graph representing influence flow from blocks to safety requirements and hazards."""

    def __init__(self, config_path: Path | str):
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        self.requirements: dict[str, RequirementInfo] = {}
        for req_id, rdata in data.get("requirements", {}).items():
            self.requirements[req_id] = RequirementInfo(
                id=req_id,
                name=rdata["name"],
                description=rdata.get("description", ""),
                criticality=int(rdata["criticality"]),
                hazard=rdata.get("hazard", ""),
            )

        self.hazards: dict[str, HazardInfo] = {}
        for haz_id, hdata in data.get("hazards", {}).items():
            self.hazards[haz_id] = HazardInfo(
                id=haz_id,
                name=hdata["name"],
                severity=hdata.get("severity", ""),
            )

        # Adjacency list: from_node -> list of to_nodes
        self.adj: dict[str, list[str]] = {}
        for edge in data.get("edges", []):
            u, v = edge["from"], edge["to"]
            self.adj.setdefault(u, []).append(v)

    def shortest_distance(self, start_node: str, target_node: str) -> int | None:
        """Compute shortest path distance (number of edges) via BFS.

        Returns None if target_node is unreachable from start_node.
        """
        if start_node == target_node:
            return 0

        visited = {start_node}
        queue: deque[tuple[str, int]] = deque([(start_node, 0)])

        while queue:
            curr, dist = queue.popleft()
            for neighbor in self.adj.get(curr, []):
                if neighbor == target_node:
                    return dist + 1
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, dist + 1))

        return None

    def reachable_requirements(self, blocks: set[str]) -> dict[str, tuple[int, str]]:
        """Find all requirements reachable from any block in the given set.

        Returns
        -------
        dict[req_id, (min_distance, via_block)]
        """
        result: dict[str, tuple[int, str]] = {}

        for req_id in self.requirements:
            min_dist: int | None = None
            closest_block: str | None = None

            for b in blocks:
                dist = self.shortest_distance(b, req_id)
                if dist is not None and (min_dist is None or dist < min_dist):
                    min_dist = dist
                    closest_block = b

            if min_dist is not None and closest_block is not None:
                result[req_id] = (min_dist, closest_block)

        return result
