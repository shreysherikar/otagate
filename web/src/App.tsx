import { useCallback, useEffect, useState } from "react";

import { fetchHealth, fetchImpactGraph, fetchReleases } from "./api/client";
import type { HealthResponse, ImpactGraphResponse, ReleaseInfo } from "./api/types";
import { ProvenanceFooter } from "./components/ProvenanceFooter";
import { GatePage } from "./pages/GatePage";
import { PipelinePage } from "./pages/PipelinePage";
import { ProofPage } from "./pages/ProofPage";
import { StatusPage } from "./pages/StatusPage";
import { useGateRun } from "./state/useGateRun";

type RouteKey = "gate" | "proof" | "pipeline" | "status";

function routeFromPathname(pathname: string): RouteKey {
  if (pathname.startsWith("/proof")) return "proof";
  if (pathname.startsWith("/pipeline")) return "pipeline";
  if (pathname.startsWith("/status")) return "status";
  return "gate";
}

function getSystemDark(): boolean {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

function getReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

export function App() {
  const [route, setRoute] = useState<RouteKey>(() => routeFromPathname(window.location.pathname));
  const [isDarkTheme, setIsDarkTheme] = useState<boolean>(() => {
    const saved = window.localStorage.getItem("otagate-theme");
    if (saved === "dark") return true;
    if (saved === "light") return false;
    return getSystemDark();
  });
  const [reducedMotion, setReducedMotion] = useState<boolean>(getReducedMotion);
  const [paceMs, setPaceMs] = useState<number>(25);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [releases, setReleases] = useState<ReleaseInfo[]>([]);
  const [releasesLoading, setReleasesLoading] = useState<boolean>(true);
  const [impactGraph, setImpactGraph] = useState<ImpactGraphResponse | null>(null);

  const { state: gateState, queuedCount, runGate, skipToEnd } = useGateRun(
    paceMs,
    reducedMotion,
  );

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", isDarkTheme ? "dark" : "light");
  }, [isDarkTheme]);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const listener = () => setReducedMotion(mq.matches);
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, []);

  useEffect(() => {
    const onPopState = () => setRoute(routeFromPathname(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const loadBootstrap = useCallback(() => {
    setBackendError(null);
    setReleasesLoading(true);

    fetchHealth()
      .then((h) => {
        setHealth(h);
        return Promise.all([fetchReleases(), fetchImpactGraph()]);
      })
      .then(([rels, graph]) => {
        setReleases(rels);
        setImpactGraph(graph);
        setReleasesLoading(false);
      })
      .catch((err) => {
        setReleasesLoading(false);
        setBackendError(err instanceof Error ? err.message : "Backend API unreachable");
      });
  }, []);

  useEffect(() => {
    loadBootstrap();
  }, [loadBootstrap]);

  const navigate = (next: RouteKey) => {
    setRoute(next);
    const targetPath = next === "gate" ? "/" : `/${next}`;
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, "", targetPath);
    }
  };

  const toggleTheme = () => {
    setIsDarkTheme((prev) => {
      const next = !prev;
      window.localStorage.setItem("otagate-theme", next ? "dark" : "light");
      return next;
    });
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="top-nav">
        <div className="brand-group">
          <span className="brand-mark">OTA-Gate</span>
          <h1 className="brand-title">Diff-Driven Safety Gate</h1>
          <span className="sim-tag">Simulated: kinematic AEB model (not CARLA)</span>
        </div>

        <nav className="nav-links" aria-label="Primary navigation">
          <button
            type="button"
            className="nav-btn"
            aria-current={route === "gate" ? "page" : undefined}
            onClick={() => navigate("gate")}
          >
            Gate
          </button>
          <button
            type="button"
            className="nav-btn"
            aria-current={route === "proof" ? "page" : undefined}
            onClick={() => navigate("proof")}
          >
            Proof
          </button>
          <button
            type="button"
            className="nav-btn"
            aria-current={route === "pipeline" ? "page" : undefined}
            onClick={() => navigate("pipeline")}
          >
            Pipeline
          </button>
          <button
            type="button"
            className="nav-btn"
            aria-current={route === "status" ? "page" : undefined}
            onClick={() => navigate("status")}
          >
            Status and limits
          </button>
          <button
            type="button"
            className="theme-toggle"
            data-testid="theme-toggle"
            onClick={toggleTheme}
            aria-label={`Switch to ${isDarkTheme ? "light" : "dark"} theme`}
          >
            {isDarkTheme ? "☀ Light theme" : "☾ Dark theme"}
          </button>
        </nav>
      </header>

      <main id="main-content" tabIndex={-1} className="main-content">
        {backendError ? (
          <section className="card" role="alert">
            <h2 className="card-title" style={{ color: "var(--red-text)", marginBottom: 8 }}>
              Backend Service Unreachable
            </h2>
            <p>
              Unable to reach the OTA-Gate API ({backendError}). Verify the backend environment and
              restart the local service:
            </p>
            <pre
              className="mono"
              style={{
                background: "var(--code-bg)",
                color: "var(--code-fg)",
                padding: 12,
                borderRadius: 6,
              }}
            >
              {`otagate doctor\notagate serve`}
            </pre>
            <button type="button" className="btn btn-primary" onClick={loadBootstrap}>
              Retry connection
            </button>
          </section>
        ) : (
          <>
            {route === "gate" && (
              <GatePage
                releases={releases}
                releasesLoading={releasesLoading}
                impactGraph={impactGraph}
                gateState={gateState}
                queuedCount={queuedCount}
                paceMs={paceMs}
                onChangePaceMs={setPaceMs}
                reducedMotion={reducedMotion}
                isDarkTheme={isDarkTheme}
                onRunGate={runGate}
                onSkipToEnd={skipToEnd}
                onNavigateStatus={() => navigate("status")}
              />
            )}
            {route === "proof" && <ProofPage reducedMotion={reducedMotion} />}
            {route === "pipeline" && <PipelinePage />}
            {route === "status" && <StatusPage />}
          </>
        )}
      </main>

      <ProvenanceFooter
        otagateVersion={health?.versions.otagate ?? "0.1.0"}
        baselineSha={health?.baseline_sha ?? null}
        corpusHash={health?.corpus_hash ?? null}
        gateState={gateState}
      />
    </div>
  );
}
