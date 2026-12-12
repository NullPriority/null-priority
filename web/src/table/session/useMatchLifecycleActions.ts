import { useEffect, useRef, useState } from "react";
import { api, type GameLifecycle, type Room } from "../../api";

export function useMatchLifecycleActions({ gameId, lifecycle, setLifecycle, setNotice, onExit, onRoom }: {
  gameId: string;
  lifecycle: GameLifecycle | null;
  setLifecycle: (lifecycle: GameLifecycle) => void;
  setNotice: (notice: string) => void;
  onExit: () => void;
  onRoom: (room: Room, invite?: string) => void;
}) {
  const [stopReason, setStopReason] = useState("Pause for a table break");
  const [controlling, setControlling] = useState(false);
  const [preparingRematch, setPreparingRematch] = useState(false);
  const [leavingRoom, setLeavingRoom] = useState(false);
  const roomTransition = useRef(false);

  async function stopMatch() {
    setControlling(true);
    try {
      const result = await api.stop(gameId, stopReason.trim());
      setLifecycle(result.game);
      setNotice("Match stopped. The authoritative record is saved and resumable.");
    } catch (caught) {
      setNotice(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setControlling(false);
    }
  }

  const codexPause = lifecycle?.pause_reason?.kind === "codex_pilot" || lifecycle?.pause_reason?.kind === "codex_call_budget";
  async function resumeMatch() {
    setControlling(true);
    try {
      const result = await api.resume(gameId);
      setLifecycle(result.game);
      setNotice(codexPause
        ? "Match resumed from the saved decision. Codex seats will use fresh chats."
        : "Match resumed from the preserved decision boundary.");
    } catch (caught) {
      setNotice(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setControlling(false);
    }
  }

  async function playAgain() {
    if (roomTransition.current) return;
    roomTransition.current = true;
    setPreparingRematch(true);
    try {
      const result = await api.rematch(gameId);
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      roomTransition.current = false;
      setNotice(caught instanceof Error ? caught.message : "Couldn't open the next table.");
    } finally {
      setPreparingRematch(false);
    }
  }

  async function leaveGameRoom() {
    if (roomTransition.current) return;
    roomTransition.current = true;
    setLeavingRoom(true);
    try {
      await api.leaveGameRoom(gameId);
      onExit();
    } catch (caught) {
      roomTransition.current = false;
      setNotice(caught instanceof Error ? caught.message : "Couldn't leave the room.");
    } finally {
      setLeavingRoom(false);
    }
  }

  function returnToPractice() {
    window.location.hash = "/practice";
    onExit();
  }

  useEffect(() => {
    if (lifecycle?.status !== "complete" || !lifecycle.seat || lifecycle.practice || leavingRoom || preparingRematch) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function checkNextRoom() {
      if (document.visibilityState !== "hidden" && !roomTransition.current) {
        try {
          const { room } = await api.rematchRoom(gameId, controller.signal);
          if (room && !controller.signal.aborted && !roomTransition.current) {
            roomTransition.current = true;
            onRoom(room);
            return;
          }
        } catch {
          // The current table stays available if a lobby lookup fails.
        }
      }
      if (!controller.signal.aborted) timer = window.setTimeout(() => void checkNextRoom(), 2500);
    }
    void checkNextRoom();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [gameId, lifecycle?.status, lifecycle?.seat, lifecycle?.practice, leavingRoom, preparingRematch, onRoom]);

  return {
    stopReason, setStopReason, controlling, codexPause, preparingRematch, leavingRoom,
    stopMatch, resumeMatch, playAgain, leaveGameRoom, returnToPractice,
  };
}
