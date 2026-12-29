import { type Dispatch, type SetStateAction, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, errorMessage, type GameLifecycle, type Room } from "../../api";
import { clearLobbyRoute } from "../../lobbyRoutes";
import { boardTopic, startPosition, type Topic } from "../../tutorials/board/positions";

type Destination =
  | { route: string }
  | { next: Topic }
  | { room: Room };

export function useMatchLifecycleActions({ gameId, lifecycle, setLifecycle, setNotice, onExit, onRoom, onGame, roomSwitch }: {
  gameId: string;
  lifecycle: GameLifecycle | null;
  setLifecycle: (lifecycle: GameLifecycle) => void;
  setNotice: Dispatch<SetStateAction<string>>;
  onExit: () => void;
  onGame?: (gameId: string, roomId?: string) => void;
  roomSwitch?: { current: ((room: Room) => void) | null };
  onRoom: (room: Room, invite?: string) => void;
}) {
  const [stopReason, setStopReason] = useState("Pause for a table break");
  const [controlling, setControlling] = useState(false);
  const [preparingRematch, setPreparingRematch] = useState(false);
  const [leavingRoom, setLeavingRoom] = useState(false);
  const roomTransition = useRef(false);
  const confirmation = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(confirmation.current), [gameId]);

  // A spectator may watch the entire match without another input to clear
  // this confirmation. A later error or action notice must remain intact.
  function confirmControl(message: string) {
    window.clearTimeout(confirmation.current);
    setNotice(message);
    confirmation.current = window.setTimeout(() => {
      setNotice(current => current === message ? "" : current);
    }, 5000);
  }

  async function stopMatch() {
    setControlling(true);
    try {
      const result = await api.stop(gameId, stopReason.trim());
      setLifecycle(result.game);
      confirmControl("Match stopped. The authoritative record is saved and resumable.");
    } catch (caught) {
      setNotice(errorMessage(caught, String(caught)));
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
      confirmControl(codexPause
        ? "Match resumed from the saved decision. Codex seats will use fresh chats."
        : "Match resumed from the preserved decision boundary.");
    } catch (caught) {
      setNotice(errorMessage(caught, String(caught)));
    } finally {
      setControlling(false);
    }
  }

  async function playAgain() {
    if (lifecycle?.campaign || roomTransition.current) return;
    roomTransition.current = true;
    setPreparingRematch(true);
    try {
      const result = await api.rematch(gameId);
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      roomTransition.current = false;
      setNotice(errorMessage(caught, "Couldn't open the next table."));
    } finally {
      setPreparingRematch(false);
    }
  }

  // Only the server can identify an owned tutorial. Starter table art, a practice
  // setup ID and the visibility of the coach are not evidence of a lesson.
  const lesson = lifecycle?.game_id === gameId && lifecycle.owner && !lifecycle.spectator
    ? lifecycle.practice?.lesson : undefined;
  const mounted = useRef(false);
  const closed = useRef(false);
  const entryHash = useRef(window.location.hash);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const transition = useCallback(async (destination: Destination, explicitLeave = false) => {
    if (roomTransition.current) return;
    roomTransition.current = true;
    setLeavingRoom(true);
    try {
      if (!closed.current && (lesson || explicitLeave)) {
        const result = await api.leaveGameRoom(gameId);
        if (!result.left) throw new Error("The table is still open. Please try again.");
        closed.current = true;
      }
      if (!mounted.current) return;
      if ("room" in destination) {
        onRoom(destination.room);
      } else if ("next" in destination && onGame && lesson) {
        // The current lesson is already closed. Starting its successor belongs
        // to this game host, even if the stream drops the old guide meanwhile.
        const game = await startPosition(destination.next);
        if (mounted.current) onGame(game.game_id, game.room_id);
        else await api.leaveGameRoom(game.game_id);
      } else {
        const route = "route" in destination ? destination.route : "/tutorials/board";
        if (route) window.location.hash = route;
        else clearLobbyRoute();
        onExit();
      }
    } catch (caught) {
      if (!mounted.current) return;
      roomTransition.current = false;
      setLeavingRoom(false);
      // A failed deletion leaves the same table and membership available for retry.
      if (lesson) clearLobbyRoute();
      if (closed.current && "next" in destination) {
        window.location.hash = "/tutorials/board";
        onExit();
      } else {
        setNotice(errorMessage(caught, "Couldn't leave the room."));
      }
    }
  }, [gameId, lesson, onExit, onGame, onRoom, setNotice]);

  useLayoutEffect(() => {
    if (!lesson && !lifecycle?.campaign) return;
    const navigate = () => {
      const route = window.location.hash;
      if (!route || route.startsWith("#/")) void transition({ route });
    };
    const switchRoom = (room: Room) => {
      if (room.game_id !== gameId) void transition({ room });
    };
    if (roomSwitch) roomSwitch.current = switchRoom;
    window.addEventListener("popstate", navigate);
    window.addEventListener("hashchange", navigate);
    // A fragment may have changed while the first lifecycle packet was loading.
    if (window.location.hash !== entryHash.current && window.location.hash.startsWith("#/")) navigate();
    return () => {
      if (roomSwitch?.current === switchRoom) roomSwitch.current = null;
      window.removeEventListener("popstate", navigate);
      window.removeEventListener("hashchange", navigate);
    };
  }, [gameId, lesson, lifecycle?.campaign, roomSwitch, transition]);

  function leaveGameRoom() {
    // Leaving the campaign table preserves the encounter. Only a confirmed
    // concession or a rules outcome may consume an expedition.
    if (lifecycle?.campaign) return transition({ route: "/campaign" });
    return transition({ route: "" }, true);
  }

  function exitGame() {
    if (roomTransition.current) return;
    if (lifecycle?.campaign) void leaveGameRoom();
    else if (lesson) void transition({ route: window.location.hash });
    else onExit();
  }

  function exitLesson(route: string) {
    void transition({ route });
  }

  function changeLesson(next: Topic) {
    void transition({ next });
  }

  function returnToPractice() {
    if (lesson) exitLesson(boardTopic(lesson) ? "/tutorials/board" : "/tutorials/gameplay");
    else {
      window.location.hash = "/practice";
      onExit();
    }
  }

  useEffect(() => {
    if (lifecycle?.status !== "complete" || !lifecycle.seat || lifecycle.campaign || lifecycle.practice || leavingRoom || preparingRematch) return;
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
  }, [gameId, lifecycle?.status, lifecycle?.seat, lifecycle?.campaign, lifecycle?.practice, leavingRoom, preparingRematch, onRoom]);

  return {
    stopReason, setStopReason, controlling, codexPause, preparingRematch, leavingRoom,
    stopMatch, resumeMatch, playAgain, leaveGameRoom, returnToPractice, exitGame, exitLesson, changeLesson,
  };
}
