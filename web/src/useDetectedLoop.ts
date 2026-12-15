import { useEffect, useRef, useState } from "react";
import type { ProjectedView } from "./protocol";
import { api, type DetectedLoop, type LoopResponse } from "./api";

export function useDetectedLoop(gameId: string, enabled: boolean, version: number | undefined, view?: ProjectedView | null) {
  const [status, setStatus] = useState<{ gameId: string; loop: DetectedLoop | null }>();
  const [sending, setSending] = useState(false);
  const [fault, setFault] = useState<{ id?: string; message: string }>();
  const read = useRef<AbortController | null>(null);
  const currentGame = useRef(gameId);
  currentGame.current = gameId;
  const loop = enabled && status?.gameId === gameId ? status.loop : null;

  // With only human seats, no bot is asking the server to discover a loop.
  // Request discovery only at the controller's empty-stack priority after
  // the same public ability resolves again. The server verifies the cycle.
  const seat = view?.decision?.actor;
  const ready = seat && view?.principal === "pilot:" + seat && view.decision?.kind === "priority"
    && Array.isArray(view.state.stack) && !view.state.stack.length;
  const boundary = ready ? view.events.at(-1) : undefined;
  const source = boundary?.source;
  const ability = source && typeof source === "object" && !Array.isArray(source) && source.kind === "ability" ? source.label : null;
  const checkId = ability && boundary?.pub === true && boundary.c === "stack.resolve" && boundary.a === seat
    && view?.events.some(row => row.pub === true && row.id !== boundary.id && row.c === "stack.resolve"
      && row.a === seat && row.source && typeof row.source === "object" && !Array.isArray(row.source)
      && row.source.kind === "ability" && row.source.label === ability)
    ? boundary.id : undefined;
  const [discovery, setDiscovery] = useState<number>();
  useEffect(() => {
    if (enabled && typeof checkId === "number" && !loop && !sending) setDiscovery(checkId);
  }, [enabled, checkId, loop, sending]);
  useEffect(() => {
    if (!enabled || version === undefined) return;
    const request = new AbortController();
    read.current = request;
    void api.detectedLoop(gameId, request.signal).then(
      (result) => { if (!request.signal.aborted) setStatus({ gameId, loop: result.loop }); },
      () => { /* The next streamed version or reconnect retries the read. */ },
    );
    return () => request.abort();
  }, [enabled, gameId, version, discovery]);

  async function respond(response: LoopResponse) {
    if (sending || !enabled) return;
    const previousRead = read.current;
    previousRead?.abort();
    const stillCurrent = () => currentGame.current === gameId && read.current === previousRead;
    setFault(undefined);
    setSending(true);
    try {
      const result = await api.respondToLoop(gameId, response);
      if (stillCurrent()) setStatus({ gameId, loop: result.loop });
    } catch (cause) {
      if (currentGame.current === gameId) {
        setFault({
          id: "id" in response ? response.id : undefined,
          message: cause instanceof Error ? cause.message : "The loop response did not reach the table.",
        });
        try {
          const readAtRetry = read.current;
          const result = await api.detectedLoop(gameId);
          if (currentGame.current === gameId && read.current === readAtRetry) setStatus({ gameId, loop: result.loop });
        } catch { /* Reconnection will refresh the proposal. */ }
      }
    } finally {
      setSending(false);
    }
  }

  return {
    loop, sending, error: fault && (fault.id === undefined || fault.id === loop?.id) ? fault.message : "", respond,
    blocking: Boolean(loop && loop.stage !== "finished"),
  };
}
