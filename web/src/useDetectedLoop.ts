import { useEffect, useRef, useState } from "react";
import { api, type DetectedLoop, type LoopResponse } from "./api";

export function useDetectedLoop(gameId: string, enabled: boolean, version: number | undefined) {
  const [status, setStatus] = useState<{ gameId: string; loop: DetectedLoop | null }>();
  const [sending, setSending] = useState(false);
  const [fault, setFault] = useState<{ id?: string; message: string }>();
  const read = useRef<AbortController | null>(null);
  const currentGame = useRef(gameId);
  currentGame.current = gameId;
  const loop = enabled && status?.gameId === gameId ? status.loop : null;

  useEffect(() => {
    if (!enabled || version === undefined) return;
    const request = new AbortController();
    read.current = request;
    void api.detectedLoop(gameId, request.signal).then(
      (result) => { if (!request.signal.aborted) setStatus({ gameId, loop: result.loop }); },
      () => { /* The next streamed version or reconnect retries the read. */ },
    );
    return () => request.abort();
  }, [enabled, gameId, version]);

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
