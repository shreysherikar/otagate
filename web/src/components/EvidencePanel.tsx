import { useEffect, useState } from "react";

import { fetchEvidenceFiles, verifyGateRun } from "../api/client";
import type { EvidenceMetadataResponse, ReplayVerifyResponse } from "../api/types";

interface EvidencePanelProps {
  runId: string;
  evidenceId: string | null;
  verdict: "GO" | "NO-GO";
  baseRef?: string | null;
  headRef?: string | null;
  seed?: number | null;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function EvidencePanel({
  runId,
  evidenceId,
  verdict,
  baseRef,
  headRef,
  seed,
}: EvidencePanelProps) {
  const [meta, setMeta] = useState<EvidenceMetadataResponse | null>(null);
  const [verifyState, setVerifyState] = useState<ReplayVerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);

  const effectiveId = evidenceId ?? runId;

  useEffect(() => {
    let active = true;
    setVerifyState(null);
    setVerifyError(null);
    fetchEvidenceFiles(effectiveId)
      .then((res) => {
        if (active) setMeta(res);
      })
      .catch(() => {
        if (active) setMeta(null);
      });
    return () => {
      active = false;
    };
  }, [effectiveId]);

  const handleVerify = async () => {
    setVerifying(true);
    setVerifyError(null);
    try {
      const res = await verifyGateRun(runId, 1);
      setVerifyState(res);
    } catch (err) {
      setVerifyError(err instanceof Error ? err.message : "Replay verification failed");
    } finally {
      setVerifying(false);
    }
  };

  const gateFallbackCmd = `otagate gate --base ${
    baseRef ?? String(meta?.provenance?.base_ref ?? "baseline")
  } --head ${headRef ?? String(meta?.provenance?.head_ref ?? "")} --seed ${
    seed ?? (typeof meta?.provenance?.seed === "number" ? meta.provenance.seed : 1)
  }`;

  const serverCmds = (
    verdict === "GO"
      ? (meta?.reproduce_commands ?? []).filter((cmd) => cmd.startsWith("otagate gate "))
      : (meta?.reproduce_commands ?? [])
  ).map((cmd) =>
    cmd.startsWith("otagate replay ")
      ? cmd.replace(/^otagate replay \S+/, `otagate replay evidence/${effectiveId}`)
      : cmd,
  );

  const reproText =
    serverCmds.length > 0
      ? serverCmds.join("\n")
      : verdict === "GO"
        ? gateFallbackCmd
        : `otagate replay evidence/${effectiveId} --counterexample 1`;

  const handleCopyCmd = async () => {
    try {
      await navigator.clipboard.writeText(reproText);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      setCopiedCmd(false);
    }
  };

  return (
    <section className="card" aria-label="Evidence pack and replay verification">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 className="card-title">Evidence Pack</h2>
          <span className="badge badge-neutral mono">{meta?.evidence_id ?? effectiveId}</span>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <a
            className="btn btn-sm"
            href={`/api/evidence/${encodeURIComponent(effectiveId)}/report`}
            target="_blank"
            rel="noreferrer"
          >
            Open HTML report
          </a>
          <a
            className="btn btn-primary btn-sm"
            href={`/api/evidence/${encodeURIComponent(effectiveId)}/download`}
            download
            data-testid="download-evidence-btn"
          >
            Download evidence pack (.zip)
          </a>
          <button
            type="button"
            className="btn btn-sm"
            onClick={handleVerify}
            disabled={verifying}
            data-testid="reverify-btn"
          >
            {verifying ? "Verifying..." : "Re-verify"}
          </button>
        </div>
      </div>

      {verifyState && (
        <div
          className={`alert ${verifyState.success ? "" : "alert-red"}`}
          data-testid="verify-status"
          style={{
            marginBottom: 12,
            background: verifyState.success ? "var(--green-soft)" : undefined,
            borderColor: verifyState.success ? "var(--green)" : undefined,
            color: verifyState.success ? "var(--green-text)" : undefined,
          }}
        >
          <span>
            <strong>Verification result: {verifyState.status}</strong>{" "}
            {(verifyState.differences ?? []).length > 0 &&
              `(${(verifyState.differences ?? []).join("; ")})`}
          </span>
        </div>
      )}

      {verifyError && (
        <div className="alert alert-red" style={{ marginBottom: 12 }}>
          <span>Replay verification error: {verifyError}</span>
        </div>
      )}

      <div style={{ marginBottom: 14 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: 6,
          }}
        >
          <strong>Reproduce locally</strong>
          <button type="button" className="btn btn-sm" onClick={handleCopyCmd}>
            {copiedCmd ? "Copied command" : "Copy command"}
          </button>
        </div>
        <pre
          className="mono"
          tabIndex={0}
          aria-label="Local reproduce commands"
          style={{
            background: "var(--code-bg)",
            color: "var(--code-fg)",
            padding: "10px 12px",
            borderRadius: 6,
            margin: 0,
            overflowX: "auto",
          }}
        >
          {reproText}
        </pre>
      </div>

      {meta && meta.files.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>File</th>
              <th>Size</th>
            </tr>
          </thead>
          <tbody>
            {meta.files.map((f) => (
              <tr key={f.path}>
                <td className="mono">{f.path}</td>
                <td className="mono">{formatBytes(f.size_bytes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
