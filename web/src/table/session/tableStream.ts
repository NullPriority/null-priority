import type { Dispatch, RefObject, SetStateAction } from "react";
import { api, ApiError, streamProtocols, streamUrl, type GameLifecycle } from "../../api";
import type { DecisionPacket } from "../../generated/protocol";
import { canFollowProjection, ingestPacket, type ProjectedView } from "../../protocol";
import { DISPLAY_TEXT_PROTOCOL, restoreProjectionText } from "./projectionText";

export function startTableStream({
  gameId, viewRef, ingestChain, streamGeneration, setConnection, setAcceptedStream, setNotice,
  setView, setLifecycle, setReconnectAttempts, refreshLogHistory, onAccessLost, onPrincipalChange,
}: {
  gameId: string;
  viewRef: RefObject<ProjectedView | null>;
  ingestChain: RefObject<Promise<void>>;
  streamGeneration: RefObject<number>;
  setConnection: Dispatch<SetStateAction<string>>;
  setAcceptedStream: Dispatch<SetStateAction<number>>;
  setNotice: Dispatch<SetStateAction<string>>;
  setView: Dispatch<SetStateAction<ProjectedView | null>>;
  setLifecycle: Dispatch<SetStateAction<GameLifecycle | null>>;
  setReconnectAttempts: Dispatch<SetStateAction<number>>;
  refreshLogHistory: () => void;
  onAccessLost: () => void;
  onPrincipalChange: () => void;
}): () => void {
  let stopped = false;
  let acceptedProjection = false;
  let socket: WebSocket | null = null;
  let terminal = false;
  let retry = 250;
  let restarting = false;
  let timer = 0;
  function connect() {
    if (stopped) return;
    setConnection(restarting ? "RESTARTING" : "CONNECTING");
    const generation = ++streamGeneration.current;
    const stream = new WebSocket(streamUrl(gameId), [...streamProtocols(), DISPLAY_TEXT_PROTOCOL]);
    let streamView: ProjectedView | null = null;
    socket = stream;
    stream.onopen = () => { if (!stopped && socket === stream && !restarting) setConnection("SYNCING"); };
    stream.onmessage = (event) => {
      if (stopped || socket !== stream) return;
      let message: {
        type: string;
        packet?: DecisionPacket;
        display_texts_v1?: unknown;
        token_art?: Record<string, string>;
        game?: GameLifecycle;
        message?: string;
        code?: string;
      };
      try {
        message = JSON.parse(String(event.data));
        if (!message || typeof message.type !== "string") throw new Error("Invalid stream message");
      } catch {
        setNotice("The table stream was interrupted. Reconnecting…");
        stream.close();
        return;
      }
      if (message.type === "terminal") {
        terminal = true;
        setConnection("STOPPED");
        setNotice(message.message ?? "This game connection is no longer available.");
        if (message.code === "game_access_lost") {
          viewRef.current = null;
          setView(null);
          setLifecycle(null);
        onAccessLost();
        }
        stream.close();
        return;
      }
      if (message.type === "spectator_delay_waiting" || message.type === "rewind_waiting") {
        setConnection(message.type === "rewind_waiting" ? "REWIND_WAITING" : "DELAYED_WAITING");
        setNotice("");
        return;
      }
      if (message.type !== "projection" || !message.packet) {
        if (message.game) setLifecycle(message.game);
        return;
      }
      ingestChain.current = ingestChain.current
        .then(async () => {
          if (stopped || socket !== stream || stream.readyState !== WebSocket.OPEN) return;
          const packet = restoreProjectionText(message.packet!, message.display_texts_v1);
          const next = await ingestPacket(streamView, packet, message.token_art, message.game);
          if (stopped || socket !== stream || stream.readyState !== WebSocket.OPEN) return;
          if (!canFollowProjection(viewRef.current, next, message.game)) {
            throw new Error("The reconnected projection belongs to another player.");
          }
          if (viewRef.current && viewRef.current.principal !== next.principal) onPrincipalChange();
          const refreshEvents = !streamView || next.state.event !== streamView.state.event;
          if (!streamView) {
            retry = 250;
            setReconnectAttempts(0);
          }
          streamView = next;
          viewRef.current = { ...next, receivedAt: event.timeStamp };
          acceptedProjection = true;
          setAcceptedStream(generation);
          setView(viewRef.current);
          if (message.game) setLifecycle(message.game);
          restarting = false;
          setConnection("LIVE");
          if (refreshEvents) refreshLogHistory();
        })
        .catch((error) => {
          if (stopped || socket !== stream) return;
          setNotice(error instanceof Error ? error.message : String(error));
          stream.close();
        });
    };
    stream.onclose = event => {
      if (stopped || terminal || socket !== stream) return;
      restarting ||= event.code === 1012;
      setConnection(restarting ? "RESTARTING" : "RECONNECTING");
      setReconnectAttempts((value) => value + 1);
      timer = window.setTimeout(connect, retry);
      retry = Math.min(retry * 2, restarting ? 1000 : 5000);
    };
  }
  api.game(gameId)
    .then((result) => {
      if (!stopped && !acceptedProjection) setLifecycle(result.game);
    })
    .catch((caught) => {
      if (stopped) return;
      if (caught instanceof ApiError && caught.status === 425) {
        if (!viewRef.current) setConnection((current) => current === "REWIND_WAITING" ? current : "DELAYED_WAITING");
        return;
      }
      setNotice(caught instanceof Error ? caught.message : String(caught));
    });
  function stop() {
    window.removeEventListener("pagehide", departing);
    stopped = true;
    window.clearTimeout(timer);
    socket?.close();
    viewRef.current = null;
  }
  function departing(event: PageTransitionEvent) {
    // A discarded document can still receive a final projection during
    // teardown. Cached pages keep the normal socket recovery lifecycle.
    if (!event.persisted) stop();
  }
  window.addEventListener("pagehide", departing);
  connect();
  return stop;
}
