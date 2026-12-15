import { useRef, useEffect } from "react";
import type { GameLifecycle } from "../../api";
import { interfaceSound } from "./interfaceSound";

export function useResultSound(gameId: string, sleeveSeat: string | null | undefined, connection: string,
  lifecycle: GameLifecycle | null, loopPlayback: boolean) {
  // The result sound follows the visible verdict, including the last hit
  // in a replayed shortcut. Never replay it by re-opening a completed table.
  const resultAudio = useRef<string | null>(null);
  useEffect(() => {
    if (!sleeveSeat || connection !== "LIVE") { resultAudio.current = null; return; }
    if (lifecycle?.status === "active") resultAudio.current = gameId;
    if (lifecycle?.status !== "complete" || resultAudio.current !== gameId || loopPlayback) return;
    resultAudio.current = null;
    if (!lifecycle.draw && lifecycle.winner) interfaceSound(lifecycle.winner === sleeveSeat ? "victory" : "defeat");
  }, [gameId, sleeveSeat, connection, lifecycle?.status, lifecycle?.winner, lifecycle?.draw, loopPlayback]);
}
