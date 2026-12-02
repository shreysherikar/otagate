export function PipelinePage() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">Continuous Integration Gate Workflow</h2>
          <span className="badge badge-neutral">CLI + Exit Code Enforcement</span>
        </div>
        <p>
          OTA-Gate operates as an automated pull-request checkpoint between a trusted{" "}
          <code className="mono">baseline</code> revision and a candidate firmware update. It inspects
          the AST diff of <code className="mono">firmware/aeb/controller.py</code>, traverses the
          declarative impact graph to size the simulation budget, executes near-miss replays,
          false-activation probes, and fresh samples, and writes a self-contained evidence pack.
        </p>

        <pre
          className="mono"
          tabIndex={0}
          aria-label="CLI pipeline commands"
          style={{
            background: "var(--code-bg)",
            color: "var(--code-fg)",
            padding: 14,
            borderRadius: 6,
            overflowX: "auto",
          }}
        >
          {`otagate doctor
otagate corpus verify
otagate gate --base baseline --head release/r11-lowgrip-trigger-floor --format github --evidence-dir evidence
otagate replay evidence/<evidence-id>`}
        </pre>
      </section>

      <section className="card">
        <h3 className="card-title" style={{ marginBottom: 10 }}>
          CLI &amp; CI Exit Codes
        </h3>
        <table className="data-table">
          <thead>
            <tr>
              <th>Exit Code</th>
              <th>Outcome</th>
              <th>Meaning</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="mono">0</td>
              <td>
                <span className="badge badge-green">GO</span>
              </td>
              <td>No regression found within the allocated test budget.</td>
            </tr>
            <tr>
              <td className="mono">1</td>
              <td>
                <span className="badge badge-red">NO-GO</span>
              </td>
              <td>Counterexample violating REQ-AEB-01 or REQ-AEB-02 found; merge blocked.</td>
            </tr>
            <tr>
              <td className="mono">2</td>
              <td>
                <span className="badge badge-amber">Tool error</span>
              </td>
              <td>Invalid git ref, missing corpus file, or Numba engine build failure.</td>
            </tr>
            <tr>
              <td className="mono">3</td>
              <td>
                <span className="badge badge-amber">Configuration error</span>
              </td>
              <td>Invalid YAML configuration or corpus baseline hash mismatch.</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  );
}
