import { useState } from "react";

import type { DiffEvent } from "../api/types";

interface DiffPanelProps {
  diff: DiffEvent | null;
  unmappedWarning?: boolean;
}

export function DiffPanel({ diff, unmappedWarning = false }: DiffPanelProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [copied, setCopied] = useState(false);

  if (!diff) {
    return (
      <section className="card" aria-label="Diff analysis">
        <div className="card-header">
          <h2 className="card-title">Code Diff</h2>
        </div>
        <p style={{ color: "var(--text-muted)", margin: 0 }}>
          Awaiting diff analysis between baseline and candidate revisions.
        </p>
      </section>
    );
  }

  const allBlocksEmpty = diff.files.every((f) => (f.blocks_touched ?? []).length === 0);
  const safetyFirmwareTouched = diff.files.some(
    (f) => f.path.startsWith("firmware/") && !f.path.startsWith("firmware/hmi/"),
  );
  const showUnmappedNote =
    unmappedWarning || (safetyFirmwareTouched && allBlocksEmpty && diff.patch.trim().length > 0);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(diff.patch);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="card" aria-label="Diff analysis">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 className="card-title">Code Diff</h2>
          {diff.files.map((f) => (
            <span key={f.path} className="badge badge-neutral mono">
              {f.path} (+{f.added} / -{f.removed})
            </span>
          ))}
          {diff.files.flatMap((f) => f.blocks_touched ?? []).map((blk) => (
            <span key={blk} className="badge badge-blue">
              Block: {blk}
            </span>
          ))}
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn btn-sm" onClick={handleCopy}>
            {copied ? "Copied diff" : "Copy diff"}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            aria-expanded={!collapsed}
            onClick={() => setCollapsed((c) => !c)}
          >
            {collapsed ? "Expand" : "Collapse"}
          </button>
        </div>
      </div>

      {showUnmappedNote && (
        <div className="alert alert-amber" role="status" style={{ marginBottom: 12 }}>
          <span>
            Warning: changes in safety controller did not map to an isolated functional block
            (comment-only or fail-safe unmapped inspection applied).
          </span>
        </div>
      )}

      {diff.truncated && (
        <div
          className="alert alert-amber"
          role="status"
          data-testid="diff-truncated-banner"
          style={{ marginBottom: 12 }}
        >
          <span>
            Patch truncated at 200 KB in UI display (full diff is preserved in the evidence pack).
          </span>
        </div>
      )}

      {!collapsed && (
        <div className="diff-box mono" tabIndex={0} role="region" aria-label="Unified patch text">
          {diff.patch.trim().length === 0 ? (
            <span>No text changes detected between refs.</span>
          ) : (
            diff.patch.split("\n").map((line, idx) => {
              let cls = "diff-line";
              if (line.startsWith("+") && !line.startsWith("+++")) {
                cls += " diff-add";
              } else if (line.startsWith("-") && !line.startsWith("---")) {
                cls += " diff-del";
              } else if (line.startsWith("@@")) {
                cls += " diff-hunk";
              }
              return (
                <span key={idx} className={cls}>
                  {line}
                </span>
              );
            })
          )}
        </div>
      )}
    </section>
  );
}
