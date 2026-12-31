import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { GameSessionHost } from "../../GameSessionHost";
import { asRecord } from "../../CardSurface";
import type { SessionReview } from "../../gameSession/types";
import type { CommandEnvelope } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { Figure } from "../motion/figureCatalog";
import type { World } from "../scene/worlds";
import { gameId, guest, lifecycleFor, useReviewPreferences } from "./reviewSession";
import { supplementTable } from "./fixtureRoster";
import type { ProjectSample } from "./auditExamples";
import type { Phase, sizes } from "./interactionFixtures";
import styles from "./auditGame.module.css";

type TableProps = {
  view: ProjectedView; scene: boolean; motion: boolean; resetKey: string;
  arrival?: SessionReview["arrival"];
  effects?: SessionReview["effects"]; emotes?: SessionReview["emotes"];
  figure?: Figure; world?: World; onCommand?: (envelope: CommandEnvelope) => void;
  actionId?: string; phase?: Phase; id?: string;
};

// Never remount the session for packet, principal or scenario changes. A
// sequence shares one review key, with real revision and event transitions.
export function ReviewTable({ view, scene, motion, resetKey, figure, world = "tide", id, phase,
  onCommand, actionId, effects, emotes, arrival }: TableProps) {
  const accountTable = useReviewPreferences();
  const attempted = useRef<string | undefined>(undefined);
  const [receipt, setReceipt] = useState<{ key: string; action: string }>();
  const projected = useMemo<ProjectedView>(() => ({
    ...view, timeline: resetKey,
    state: { ...view.state, game: { ...asRecord(view.state.game), id: gameId } },
  }), [view, resetKey]);
  const lifecycle = useMemo(() => lifecycleFor(projected), [projected]);
  const review: SessionReview = {
    view: projected, lifecycle, scene, motion, world, figure, resetKey, actionId, effects, emotes, arrival,
    command: async (_, envelope) => {
      if (phase === "Reconnect" && attempted.current !== resetKey) {
        attempted.current = resetKey;
        throw Error("Simulated disconnect");
      }
      const ok = phase !== "Rejected";
      if (ok) {
        setReceipt({key: resetKey, action: envelope.action_id});
        onCommand?.(structuredClone(envelope));
      }
      return { receipt: {
        ok, code: ok ? "ok" : "invalid_choice", summary: ok ? "Local preview" : "Choice rejected. Review and try again.",
        game_id: envelope.game_id, decision_id: envelope.decision_id, command_id: envelope.command_id,
        state_revision: projected.viewRevision, state_changed: false, event_ids: [], replayed: phase === "Reconnect",
      } };
    },
  };
  const root = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = root.current;
    if (!element) return;
    let frame = 0;
    let stable = 0;
    let sizeBefore = "";
    let cancelled = false;
    delete element.dataset.auditReady;
    const active = () => {
      const value = element.querySelector<HTMLElement>(".game-shell")?.dataset.auditAction;
      if (value) element.dataset.auditAction = value;
      else delete element.dataset.auditAction;
    };
    active();
    const observer = new MutationObserver(active);
    const shell = element.querySelector(".game-shell");
    if (shell) observer.observe(shell, {attributes:true, attributeFilter:["data-audit-action"]});
    // Wait for the renderer to switch out of its temporary DOM fallback
    // and for the newly measured form to stop changing size.
    function measure() {
      if (!element || cancelled) return;
      const field = element.querySelector<HTMLElement>("[data-field-renderer]");
      const form = element.ownerDocument.querySelector("[data-testid=decision-panel]");
      const bounds = form?.getBoundingClientRect();
      const signature = [field?.dataset.fieldRenderer, bounds?.x, bounds?.y, bounds?.width, bounds?.height].join("/");
      stable = sizeBefore === signature ? stable + 1 : 0;
      sizeBefore = signature;
      if (field && !element.querySelector("[data-scene-loading=true]") && stable >= 3) {
        element.dataset.auditReady = field.dataset.fieldRenderer;
        return;
      }
      frame = requestAnimationFrame(measure);
    }
    document.fonts.ready.then(() => { if (!cancelled) frame = requestAnimationFrame(measure); });
    return () => { cancelled = true; observer.disconnect(); cancelAnimationFrame(frame); };
  }, [resetKey, scene]);
  return <main className={styles.game} ref={root} data-testid="audit-game" data-sample={id}>
    <GameSessionHost gameId={gameId} guest={guest} system={null} accountTable={accountTable}
      onExit={() => {}} onRoom={() => {}} renderer="tabletop" review={review} />
    {!motion && receipt?.key === resetKey && <output className={styles.receipt}>
      Local choice · {receipt.action} · Reset to replay
    </output>}
  </main>;
}

type Props = {
  id: string; phase: Phase; spectator: boolean; size: typeof sizes[number];
  project: ProjectSample; crowded?: boolean; scene?: boolean; resetKey: string; actionId?: string;
};

export default function AuditGame({ id, phase, spectator, size, project, crowded = false, scene = true, resetKey, actionId }: Props) {
  const view = useMemo(() => {
    const snapshot = project(phase, spectator, size);
    return supplementTable(snapshot.view, id, crowded);
  }, [id, phase, spectator, size, project, crowded]);
  return <ReviewTable view={view} id={id} phase={phase} resetKey={resetKey} scene={scene} motion={false} actionId={actionId} />;
}
