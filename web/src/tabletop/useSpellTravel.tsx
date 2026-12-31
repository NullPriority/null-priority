import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CardArtworkThumbnail } from "../CardSurface";
import { list, record } from "../choices";
import type { JsonValue, LegalAction } from "../generated/protocol";
import { prefersReducedMotion, reducedMotionQuery } from "../reducedMotion";
import type { ProjectedView } from "../protocol";
import type { MoveFeedback } from "../GameMenu";
import { measureHandFace } from "./motion/handDeparture";
import { stage } from "./motion/tableau";
import { riseDuration } from "./motion/cardTravel";
import { flightFrames } from "./motion/flightFrames";
import motionStyles from "./motion/zoneMotion.module.css";
import styles from "./spellTravel.module.css";

type Pending = Readonly<{
  scope: string; cid: string; face: number; targets: readonly string[];
  before: ReadonlySet<string>; from: DOMRect; revision: number; started: number;
}>;
type Flight = Readonly<{ scope: string; ref: string; card: JsonValue; view: ProjectedView; from: DOMRect; to: DOMRect }>;

function targetsMatch(row: JsonValue | undefined, selected: readonly string[]) {
  const targets = list(row).map(String).sort();
  const saved = [...selected].sort();
  return targets.length === saved.length && targets.every((target, index) => target === saved[index]);
}

export function useSpellTravel(gameId: string, view: ProjectedView | null, enabled: boolean,
  draft: string | undefined, submitting: boolean, receipt: MoveFeedback | null) {
  const preview = useRef<{ node: HTMLElement; view: ProjectedView; action: string;
    receipt: MoveFeedback | null; release: () => void } | null>(null);
  const pending = useRef<Pending | null>(null);
  const [flight, setFlight] = useState<Flight | null>(null);
  const moving = useRef<HTMLDivElement>(null);
  const scope = JSON.stringify([gameId, view?.principal, view?.timeline]);
  const stack = list(view?.state.stack);
  const current = flight && flight.scope === scope && enabled && flight.view === view ? flight : null;

  function begin(action: LegalAction) {
    if (!enabled || !view?.principal.startsWith("pilot:") || typeof action.card !== "string"
      || (action.action !== "cast" && action.action !== "play_land")) return;
    const reduced = reducedMotionQuery(window);
    const seat = view.principal.slice(6);
    const hand = list(record(record(view.state.players)[seat]).hand);
    const card = hand.map(record).find(row => row.id === action.card);
    const face = document.querySelector<HTMLElement>('[data-fan-entry] [data-fan-face="' + CSS.escape(action.card) + '"]');
    const root = face?.closest<HTMLElement>('[data-testid="meridian-field"]');
    if (reduced.matches || !root || !face || !card || card.fd || !card.n || card.n === "?") return;

    preview.current?.release();
    const pose = measureHandFace(face);
    const from = pose ? Object.assign(pose.rect, { angle: pose.angle }) : face.getBoundingClientRect();
    const field = root.getBoundingClientRect();
    if (!from.width || !from.height) return;
    const depth = Math.min(2, root.querySelectorAll("[data-tableau-ref]").length);
    const space = action.action === "cast" ? stage(root, field, depth, seat) : undefined;
    const dest = space ? new DOMRect(field.x + space.x, field.y + space.y, space.width, space.height) : from;
    // Only the pilot's own hand is visible here. The public tableau always
    // creates its own print from the next authorized projection.
    const node = document.createElement("div");
    node.className = motionStyles.held;
    node.dataset.handDeparture = action.card;
    node.setAttribute("aria-hidden", "true");
    Object.assign(node.style, { left: dest.left - field.left + "px", top: dest.top - field.top + "px",
      width: dest.width + "px", height: dest.height + "px", pointerEvents: "none" });
    const image = face.querySelector("img");
    if (image?.naturalWidth) node.append(image.cloneNode());
    else node.textContent = String(card.n);
    root.append(node);
    face.style.opacity = "0";
    face.style.pointerEvents = "none";
    if (!space && pose) node.style.transform = "rotate(" + pose.angle + "deg)";
    if (space) {
      node.dataset.flightRef = action.card;
      node.animate(flightFrames(from, dest, false, "cast"), { duration: riseDuration });
    }
    const release = () => {
      if (preview.current?.node !== node) return;
      node.remove();
      face.style.removeProperty("opacity");
      face.style.removeProperty("pointer-events");
      reduced.removeEventListener("change", release);
      document.removeEventListener("visibilitychange", release);
      window.removeEventListener("resize", release);
      preview.current = null;
    };
    reduced.addEventListener("change", release);
    document.addEventListener("visibilitychange", release);
    window.addEventListener("resize", release);
    preview.current = { node, view, action: action.id, receipt, release };
  }

  useLayoutEffect(() => () => preview.current?.release(), []);
  useLayoutEffect(() => {
    const item = preview.current;
    if (!item) return;
    const accepted = receipt !== item.receipt && receipt?.receipt === "accepted";
    if (!enabled || item.view !== view || !item.node.isConnected ||
      (!submitting && !accepted && (draft !== item.action || receipt !== item.receipt))) item.release();
    else if (accepted && !submitting) {
      // A no-change receipt can precede the stream update. Bound the grace
      // period so the pilot always recovers the hand if no update follows.
      const timer = window.setTimeout(item.release, 1200);
      return () => window.clearTimeout(timer);
    }
  }, [enabled, view, draft, submitting, receipt]);

  function remember(source: string, targets: readonly string[]) {
    if (!enabled || !view?.principal.startsWith("pilot:") || prefersReducedMotion(window)) return;
    const seat = view.principal.slice("pilot:".length);
    const hand = list(record(record(view.state.players)[seat]).hand);
    const card = record(hand.find(item => record(item).id === source));
    const node = preview.current?.node.dataset.handDeparture === source
      ? preview.current.node : document.querySelector('[data-fan-face="' + CSS.escape(source) + '"]');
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
        && view.principal === "pilot:" + row.ctl && !row.fd && row.n !== "?" && row.cid === saved.cid
        && Number(row.face ?? 0) === saved.face && (origin == null || origin === "hand")
        && targetsMatch(row.targets, saved.targets);
    });
    if (!expected.length) return;
    pending.current = null;
    if (expected.length !== 1) return;
    const [card] = expected;
    const ref = String(record(card).id);
    // The field already owns this cast. Retain the short rail flight only
    // as a fallback for compact or crowded tables without a tableau.
    if (document.querySelector('[data-tableau-ref="' + CSS.escape(ref) + '"]')) return;
    const destination = document.querySelector('[data-stack-ref="' + CSS.escape(ref) + '"] :is([data-stack-spell-anchor], .card-tile)');
    if (!destination) return;
    const to = destination.getBoundingClientRect();
    if (!to.width || !to.height || !saved.from.width || !saved.from.height) return;
    setFlight({ scope, ref, card, view, from: saved.from, to });
  }, [enabled, scope, view, stack]);

  useLayoutEffect(() => {
    const node = moving.current;
    if (!current || !node) {
      if (flight) setFlight(null);
      return;
    }
    const { from, to } = current;
    const animation = node.animate([
      { transform: "translate(" + (from.left - to.left) + "px," + (from.top - to.top) + "px) scale(" +
        from.width / to.width + "," + from.height / to.height + ")" },
      { transform: "none", opacity: .85 },
    ], { duration: 235, easing: "cubic-bezier(.22,.78,.28,1)" });
    void animation.finished.then(() => setFlight(previous => previous === current ? null : previous), () => undefined);
    return () => animation.cancel();
  }, [current, flight]);

  return {
    begin, remember,
    movingRef: current?.ref,
    overlay: current && view && createPortal(<div ref={moving} className={styles.spell}
      aria-hidden="true" data-flight-ref={current.ref}
      style={{ left: current.to.left, top: current.to.top, width: current.to.width, height: current.to.height }}>
      <CardArtworkThumbnail value={current.card} view={view} size="normal" />
    </div>, document.body),
  };
}
