import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { fetchGateRunSummary, startGateRun } from "../api/client";
import type { GateEvent } from "../api/types";
import { gateReducer, INITIAL_GATE_STATE } from "./gateReducer";

export function useGateRun(paceMs: number, reducedMotion: boolean) {
  const [state, dispatch] = useReducer(gateReducer, INITIAL_GATE_STATE);
  const [queuedCount, setQueuedCount] = useState(0);

  const esRef = useRef<EventSource | null>(null);
  const queueRef = useRef<GateEvent[]>([]);
  const seenIdsRef = useRef<Set<number>>(new Set());
  const timerRef = useRef<number | null>(null);
  const paceRef = useRef(paceMs);
  const reducedRef = useRef(reducedMotion);
  const activeRunIdRef = useRef<string | null>(null);
  const playbackStartRef = useRef<number | null>(null);
  const verdictSeenRef = useRef<boolean>(false);

  paceRef.current = paceMs;
  reducedRef.current = reducedMotion;

  const stopTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const closeStream = useCallback(() => {
    if (esRef.current !== null) {
      esRef.current.close();
      esRef.current = null;
    }
  }, []);

  const finalizePlaybackTiming = useCallback(() => {
    if (!verdictSeenRef.current || queueRef.current.length > 0) {
      return;
    }
    const elapsed =
      playbackStartRef.current !== null
        ? Math.max(0, performance.now() - playbackStartRef.current)
        : 0;
    playbackStartRef.current = null;
    dispatch({ type: "SET_PLAYBACK_ELAPSED", elapsedMs: Math.round(elapsed) });
  }, []);

  const drainAllQueued = useCallback(() => {
    stopTimer();
    if (queueRef.current.length > 0) {
      const batch = queueRef.current.splice(0, queueRef.current.length);
      setQueuedCount(0);
      dispatch({ type: "APPLY_EVENTS_BATCH", events: batch });
    }
    finalizePlaybackTiming();
  }, [finalizePlaybackTiming, stopTimer]);

  const scheduleDrainTick = useCallback(() => {
    if (playbackStartRef.current === null) {
      playbackStartRef.current = performance.now();
    }
    if (timerRef.current !== null) {
      return;
    }
    const tick = () => {
      timerRef.current = null;
      if (queueRef.current.length === 0) {
        setQueuedCount(0);
        finalizePlaybackTiming();
        return;
      }

      if (reducedRef.current || paceRef.current <= 0) {
        drainAllQueued();
        return;
      }

      const toApply: GateEvent[] = [];
      while (queueRef.current.length > 0) {
        const nextEvt = queueRef.current.shift()!;
        toApply.push(nextEvt);
        if (nextEvt.type === "run") {
          break;
        }
      }

      setQueuedCount(queueRef.current.length);
      dispatch({ type: "SET_REPLAYING", isReplaying: queueRef.current.length > 0 });
      dispatch({ type: "APPLY_EVENTS_BATCH", events: toApply });

      if (queueRef.current.length > 0) {
        timerRef.current = window.setTimeout(tick, Math.max(10, paceRef.current));
      } else {
        finalizePlaybackTiming();
      }
    };

    timerRef.current = window.setTimeout(tick, Math.max(10, paceRef.current));
  }, [drainAllQueued, finalizePlaybackTiming]);

  const runGate = useCallback(
    async (headRef: string, seed: number, fresh = false) => {
      closeStream();
      stopTimer();
      queueRef.current = [];
      seenIdsRef.current = new Set();
      playbackStartRef.current = null;
      verdictSeenRef.current = false;
      setQueuedCount(0);

      let runId: string;
      let isCached = false;
      try {
        const res = await startGateRun(
          {
            base: "baseline",
            head: headRef,
            seed,
            pace_ms: 0,
            full: false,
          },
          fresh,
        );
        runId = res.gate_run_id;
        isCached = Boolean(res.cached);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to start gate run";
        dispatch({ type: "SET_ERROR", message: msg });
        return;
      }

      activeRunIdRef.current = runId;
      dispatch({ type: "RESET_FOR_RUN", runId, cached: isCached });

      const es = new EventSource(`/api/gate/runs/${encodeURIComponent(runId)}/events`);
      esRef.current = es;

      es.onmessage = (msgEvt: MessageEvent<string>) => {
        if (activeRunIdRef.current !== runId) {
          return;
        }
        const numericId = msgEvt.lastEventId ? Number.parseInt(msgEvt.lastEventId, 10) : NaN;
        if (!Number.isNaN(numericId)) {
          if (seenIdsRef.current.has(numericId)) {
            return;
          }
          seenIdsRef.current.add(numericId);
        }

        let parsed: GateEvent;
        try {
          parsed = JSON.parse(msgEvt.data) as GateEvent;
        } catch {
          return;
        }

        dispatch({ type: "SET_RECONNECTING", reconnecting: false });

        if (parsed.type === "verdict") {
          verdictSeenRef.current = true;
          es.close();
          if (esRef.current === es) {
            esRef.current = null;
          }
          fetchGateRunSummary(runId)
            .then((summary) => {
              if (activeRunIdRef.current === runId) {
                dispatch({
                  type: "SET_BACKEND_META",
                  completed: true,
                  elapsedMs: summary.elapsed_ms ?? null,
                });
              }
            })
            .catch(() => {
              dispatch({ type: "SET_BACKEND_META", completed: true, elapsedMs: null });
            });
        }

        const shouldQueue =
          !reducedRef.current &&
          paceRef.current > 0 &&
          (parsed.type === "run" ||
            parsed.type === "coverage" ||
            parsed.type === "verdict" ||
            (parsed.type === "stage" &&
              (parsed.name === "oracle" ||
                parsed.name === "verdict" ||
                (parsed.name === "simulate" && parsed.status === "done"))));

        if (shouldQueue || queueRef.current.length > 0) {
          queueRef.current.push(parsed);
          setQueuedCount(queueRef.current.length);
          scheduleDrainTick();
        } else {
          dispatch({ type: "APPLY_EVENT", event: parsed });
          if (parsed.type === "verdict") {
            finalizePlaybackTiming();
          }
        }
      };

      es.addEventListener("error", (rawEvt: Event) => {
        if (activeRunIdRef.current !== runId) {
          return;
        }
        const msgEvent = rawEvt as MessageEvent<string>;
        if (msgEvent.data) {
          try {
            const payload = JSON.parse(msgEvent.data) as { detail?: string };
            es.close();
            dispatch({
              type: "SET_ERROR",
              message: payload.detail ?? "Gate execution failed",
            });
            return;
          } catch {
            // Transient stream disconnect
          }
        }
        if (es.readyState === EventSource.CONNECTING) {
          dispatch({ type: "SET_RECONNECTING", reconnecting: true });
        } else if (es.readyState === EventSource.CLOSED) {
          dispatch({
            type: "SET_ERROR",
            message: "Event stream closed unexpectedly before verdict.",
          });
        }
      });
    },
    [closeStream, finalizePlaybackTiming, scheduleDrainTick, stopTimer],
  );

  useEffect(() => {
    if (reducedMotion || paceMs <= 0) {
      drainAllQueued();
    }
  }, [paceMs, reducedMotion, drainAllQueued]);

  useEffect(() => {
    return () => {
      closeStream();
      stopTimer();
    };
  }, [closeStream, stopTimer]);

  return {
    state,
    queuedCount,
    runGate,
    skipToEnd: drainAllQueued,
  };
}
