import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CardArtworkThumbnail } from "../CardSurface";
import { list, record } from "../choices";
import type { JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import styles from "./spellTravel.module.css";

type Pending = Readonly<{
  scope: string; cid: string; face: number; targets: readonly string[];
  before: ReadonlySet<string>; from: DOMRect; revision: number; started: number;
}>;
type Flight = Readonly<{ scope: string; ref: string; card: JsonValue; from: DOMRect; to: DOMRect }>;

function targetsMatch(row: JsonValue | undefined, selected: readonly string[]) {
  const targets = list(row).map(String).sort();
  const saved = [...selected].sort();
  return targets.length === saved.length && targets.every((target, index) => target === saved[index]);
}

export function useSpellTravel(gameId: string, view: ProjectedView | null, enabled: boolean) {
  const pending = useRef<Pending | null>(null);
  const [flight, setFlight] = useState<Flight | null>(null);
  const moving = useRef<HTMLDivElement>(null);
  const scope = JSON.stringify([gameId, view?.principal, view?.timeline]);
  const stack = list(view?.state.stack);
  const current = flight && flight.scope === scope && enabled
    && stack.some(card => record(card).id === flight.ref && !record(card).fd) ? flight : null;

  function remember(source: string, targets: readonly string[]) {
    if (!enabled || !view?.principal.startsWith("pilot:") || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const seat = view.principal.slice("pilot:".length);
    const hand = list(record(record(view.state.players)[seat]).hand);
    const card = record(hand.find(item => record(item).id === source));
    const node = document.querySelector('[data-fan-face="' + CSS.escape(source) + '"]');
    if (!node || typeof card.cid !== "string" || card.fd || card.n === "?") return;
    pending.current = {
      scope, cid: card.cid, face: Number(card.face ?? 0), targets: [...targets],
      before: new Set(stack.map(item => String(record(item).id))), from: node.getBoundingClientRect(),
      revision: view.viewRevision, started: performance.now(),
    };
  }

  useLayoutEffect(() => {
    if (!enabled) {
      pending.current = null;
      setFlight(null);
      return;
    }
    const saved = pending.current;
    if (!saved) return;
    if (!view || scope !== saved.scope || performance.now() - saved.started > 3200) {
      pending.current = null;
      return;
    }
    if (view.viewRevision <= saved.revision) return;
    const expected = stack.filter(item => {
      const row = record(item);
      const origin = record(row.trace).origin;
      return row.kind === "spell" && typeof row.id === "string" && !saved.before.has(row.id)
        && view.principal === "pilot:" + row.ctl && !row.fd && row.cid === saved.cid
        && Number(row.face ?? 0) === saved.face && (origin == null || origin === "hand")
        && targetsMatch(row.targets, saved.targets);
    });
    if (!expected.length) return;
    pending.current = null;
    if (expected.length !== 1) return;
    const [card] = expected;
    const ref = String(record(card).id);
    const destination = document.querySelector('[data-stack-ref="' + CSS.escape(ref) + '"] :is([data-stack-spell-anchor], .card-tile)');
    if (!destination) return;
    const to = destination.getBoundingClientRect();
    if (!to.width || !to.height || !saved.from.width || !saved.from.height) return;
    setFlight({ scope, ref, card, from: saved.from, to });
  }, [enabled, scope, view, stack]);

  useLayoutEffect(() => {
    const node = moving.current;
    if (!current || !node) return;
    const { from, to } = current;
    const animation = node.animate([
      { transform: "translate(" + (from.left - to.left) + "px," + (from.top - to.top) + "px) scale(" +
        from.width / to.width + "," + from.height / to.height + ")" },
      { transform: "none", opacity: .85 },
    ], { duration: 235, easing: "cubic-bezier(.22,.78,.28,1)" });
    void animation.finished.then(() => setFlight(previous => previous === current ? null : previous), () => undefined);
    return () => animation.cancel();
  }, [current]);

  return {
    remember,
    movingRef: current?.ref,
    overlay: current && view && createPortal(<div ref={moving} className={styles.spell}
      aria-hidden="true" data-flight-ref={current.ref}
      style={{ left: current.to.left, top: current.to.top, width: current.to.width, height: current.to.height }}>
      <CardArtworkThumbnail value={current.card} view={view} size="normal" />
    </div>, document.body),
  };
}
