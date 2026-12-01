import type { GateViewState } from "../state/gateReducer";

interface ProvenanceFooterProps {
  otagateVersion: string;
  baselineSha: string | null;
  corpusHash: string | null;
  gateState: GateViewState;
}

export function ProvenanceFooter({
  otagateVersion,
  baselineSha,
  corpusHash,
  gateState,
}: ProvenanceFooterProps) {
  const baseSha = gateState.started?.base_sha ?? baselineSha ?? "unknown";
  const headSha = gateState.started?.head_sha ?? "-";
  const seed = gateState.started?.seed ?? 1;

  return (
    <footer className="provenance-footer" aria-label="Simulation provenance">
      <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
        <span className="mono">otagate v{otagateVersion}</span>
        <span className="mono">base: {baseSha.slice(0, 8)}</span>
        <span className="mono">head: {headSha === "-" ? "-" : headSha.slice(0, 8)}</span>
        <span className="mono">
          corpus: {corpusHash ? `${corpusHash.slice(0, 10)}...` : "unavailable"}
        </span>
        <span className="mono">seed: {seed}</span>
      </div>
      <div>
        <strong>Simulated: kinematic AEB model (not CARLA)</strong>
      </div>
    </footer>
  );
}
