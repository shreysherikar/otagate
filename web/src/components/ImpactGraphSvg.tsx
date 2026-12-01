import { useState } from "react";

import type { ImpactEvent, ImpactGraphResponse } from "../api/types";

interface ImpactGraphSvgProps {
  graph: ImpactGraphResponse | null;
  impact: ImpactEvent | null;
}

interface PositionedNode {
  id: string;
  label: string;
  kind: "block" | "signal" | "requirement" | "hazard";
  x: number;
  y: number;
  criticality?: number | null;
  description?: string | null;
  severity?: string | null;
}

export function ImpactGraphSvg({ graph, impact }: ImpactGraphSvgProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  if (!graph) {
    return (
      <section className="card" aria-label="Safety impact graph">
        <div className="card-header">
          <h2 className="card-title">Safety Impact Graph</h2>
        </div>
        <div className="skeleton" />
      </section>
    );
  }

  const blocks = graph.nodes.filter((n) => n.kind === "block");
  const signals = graph.nodes.filter((n) => n.kind === "signal");
  const reqs = graph.nodes.filter((n) => n.kind === "requirement");
  const hazards = graph.nodes.filter((n) => n.kind === "hazard");

  const width = 840;
  const height = 340;
  const positioned = new Map<string, PositionedNode>();

  const nodeWidth = (kind: PositionedNode["kind"]) =>
    kind === "hazard" ? 196 : kind === "requirement" ? 140 : 132;

  const placeColumn = (
    items: typeof graph.nodes,
    x: number,
    topPad: number,
    bottomPad: number,
  ) => {
    const span = height - topPad - bottomPad;
    items.forEach((item, idx) => {
      const y = items.length === 1 ? height / 2 : topPad + (idx * span) / (items.length - 1);
      positioned.set(item.id, {
        id: item.id,
        label: item.label,
        kind: item.kind,
        x,
        y,
        criticality: item.criticality,
        description: item.description,
        severity: item.severity,
      });
    });
  };

  placeColumn(blocks, 90, 36, 36);
  placeColumn(signals, 285, 110, 110);
  placeColumn(reqs, 490, 100, 100);
  placeColumn(hazards, 710, 100, 100);

  const changedBlocks = new Set(impact?.blocks ?? []);
  const reachableReqMap = new Map(
    (impact?.reachable_requirements ?? []).map((r) => [r.id, r]),
  );

  // Determine all highlighted nodes & edges by BFS forward from changedBlocks
  const highlightedNodes = new Set<string>(changedBlocks);
  const highlightedEdges = new Set<string>();
  const bfsQueue = [...changedBlocks];
  while (bfsQueue.length > 0) {
    const curr = bfsQueue.shift()!;
    for (const edge of graph.edges) {
      if (edge.source === curr) {
        highlightedEdges.add(`${edge.source}->${edge.target}`);
        if (!highlightedNodes.has(edge.target)) {
          highlightedNodes.add(edge.target);
          bfsQueue.push(edge.target);
        }
      }
    }
  }

  const hasImpactSelection = changedBlocks.size > 0;
  const hoveredNode = hoveredId ? positioned.get(hoveredId) : null;

  return (
    <section className="card" aria-label="Safety impact graph">
      <div className="card-header">
        <h2 className="card-title">Safety Impact Graph</h2>
        <span className="badge badge-neutral">
          {hasImpactSelection
            ? `${changedBlocks.size} block(s) -> ${reachableReqMap.size} requirement(s)`
            : "Blocks -> Signals -> Requirements -> Hazards"}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        width="100%"
        role="group"
        aria-label="Directed safety impact graph connecting controller blocks to requirements and hazards"
        style={{ display: "block", maxHeight: 340, background: "var(--surface-alt)", borderRadius: 6 }}
      >
        <defs>
          <marker
            id="arrow-dim"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--border)" />
          </marker>
          <marker
            id="arrow-active"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--blue)" />
          </marker>
        </defs>

        {/* Column Headings */}
        <text x="90" y="18" textAnchor="middle" fill="var(--text-muted)" fontSize="12" fontWeight="700">
          BLOCKS
        </text>
        <text x="285" y="18" textAnchor="middle" fill="var(--text-muted)" fontSize="12" fontWeight="700">
          SIGNALS
        </text>
        <text x="490" y="18" textAnchor="middle" fill="var(--text-muted)" fontSize="12" fontWeight="700">
          REQUIREMENTS
        </text>
        <text x="710" y="18" textAnchor="middle" fill="var(--text-muted)" fontSize="12" fontWeight="700">
          HAZARDS
        </text>

        {/* Edges */}
        {graph.edges.map((edge) => {
          const src = positioned.get(edge.source);
          const dst = positioned.get(edge.target);
          if (!src || !dst) return null;
          const active = highlightedEdges.has(`${edge.source}->${edge.target}`);
          const opacity = !hasImpactSelection ? 0.85 : active ? 1 : 0.2;
          const x1 = src.x + nodeWidth(src.kind) / 2 + 2;
          const y1 = src.y;
          const x2 = dst.x - nodeWidth(dst.kind) / 2 - 2;
          const y2 = dst.y;
          return (
            <line
              key={`${edge.source}->${edge.target}`}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke={active ? "var(--blue)" : "var(--border)"}
              strokeWidth={active ? 2.5 : 1.4}
              strokeOpacity={opacity}
              markerEnd={active ? "url(#arrow-active)" : "url(#arrow-dim)"}
            />
          );
        })}

        {/* Nodes */}
        {Array.from(positioned.values()).map((node) => {
          const isChanged = changedBlocks.has(node.id);
          const isReachable = highlightedNodes.has(node.id);
          const reqInfo = reachableReqMap.get(node.id);
          const dimmed = hasImpactSelection && !isReachable;

          const fill = isChanged
            ? "var(--red-soft)"
            : isReachable
              ? "var(--blue-soft)"
              : "var(--surface)";
          const stroke = isChanged
            ? "var(--red)"
            : isReachable
              ? "var(--blue)"
              : "var(--border)";
          const textFill = isChanged
            ? "var(--red-text)"
            : isReachable
              ? "var(--blue-text)"
              : "var(--text)";

          const w = nodeWidth(node.kind);
          const cx = w / 2;

          return (
            <g
              key={node.id}
              transform={`translate(${node.x - cx}, ${node.y - 18})`}
              style={{ cursor: "pointer", opacity: dimmed ? 0.45 : 1 }}
              tabIndex={0}
              role="button"
              aria-label={`${node.label}${reqInfo ? ` dist ${reqInfo.distance}, crit ${reqInfo.criticality}` : ""} (${node.kind})`}
              onMouseEnter={() => setHoveredId(node.id)}
              onMouseLeave={() => setHoveredId(null)}
              onFocus={() => setHoveredId(node.id)}
              onBlur={() => setHoveredId(null)}
            >
              <rect
                width={w}
                height={36}
                rx={6}
                fill={fill}
                stroke={stroke}
                strokeWidth={isChanged || isReachable ? 2.2 : 1.2}
              />
              <text x={cx} textAnchor="middle">
                <tspan x={cx} y={reqInfo ? 15 : 22} fill={textFill} fontSize="12" fontWeight="700">
                  {node.label}
                </tspan>
                {reqInfo && (
                  <>
                    {" "}
                    <tspan x={cx} y={29} fill="var(--text-muted)" fontSize="11" fontWeight="600">
                      dist {reqInfo.distance}, crit {reqInfo.criticality}
                    </tspan>
                  </>
                )}
              </text>
            </g>
          );
        })}
      </svg>

      <div
        style={{
          marginTop: 8,
          minHeight: 22,
          color: "var(--text-muted)",
          display: "flex",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <span>
          {hoveredNode
            ? `${hoveredNode.label}: ${hoveredNode.description ?? hoveredNode.kind}${
                hoveredNode.criticality !== null && hoveredNode.criticality !== undefined
                  ? ` (criticality ${hoveredNode.criticality})`
                  : ""
              }`
            : "Hover or focus any node to inspect criticality and description."}
        </span>
      </div>
    </section>
  );
}
