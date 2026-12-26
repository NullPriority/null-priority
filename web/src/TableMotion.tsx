import { useEffect, useRef, useState } from "react";
import type { PublicGameEvent } from "./api";
import { activityRowSummary } from "./activityPresentation";
import { tableSeat } from "./SeatLabel";
import { asList, asRecord } from "./CardSurface";
import { prefersReducedMotion, reducedMotionQuery } from "./reducedMotion";
import type { ProjectedView } from "./protocol";
import { publicEventSummary, summarizeTableActivity } from "./tablePresentation";

export function projectedPublicEvents(view: ProjectedView): PublicGameEvent[] {
  return view.events.flatMap((row) => row.pub === true && typeof row.id === "number" && typeof row.c === "string"
    ? [{ id: row.id, code: row.c, actor: typeof row.a === "string" ? row.a : null,
        summary: typeof row.s === "string" ? row.s : "", importance: 1,
        cards: Array.isArray(row.cards) ? row.cards : undefined }]
    : []);
}

type TableActivity = ReturnType<typeof summarizeTableActivity>;

function pulse(target: Element, color: string, kind: "damage" | "elimination" | "mill") {
  const animation = target.animate([
    { boxShadow: "inset 0 0 0 2px " + color },
    { boxShadow: "inset 0 0 0 7px transparent" },
  ], { duration: 420, easing: "ease-out" });
  animation.id = "table-motion:" + kind;
}

function playTableMotion(root: HTMLElement, prior: ProjectedView, view: ProjectedView,
  events: PublicGameEvent[], ownSeat: string, activity: TableActivity) {
  const previous = asRecord(prior.state.players);
  const players = asRecord(view.state.players);
  const motionSeat = /^[ABCD]$/.test(ownSeat) && view.principal === prior.principal ? ownSeat : "";
  const hand = motionSeat && root.querySelector("[data-testid=own-hand], [data-testid=hand-panel-collapsed]");
  const library = motionSeat && root.querySelector(`[data-target-zone="${motionSeat}-known_top"]`);
  const knownHand = new Set(asList(asRecord(previous[motionSeat]).hand)
    .flatMap((card) => typeof asRecord(card).id === "string" ? [asRecord(card).id] : []));
  const move = [...events].reverse().find((event) => event.actor === motionSeat
    && (event.code === "stack.cast" || event.code === "land.play")
    && event.cards?.some((card) => knownHand.has(asRecord(card).id)));
  const landRef = move?.code === "land.play"
    ? move.cards?.map((card) => asRecord(card).id).find((ref) => typeof ref === "string" && knownHand.has(ref))
    : undefined;
  const destination = move?.code === "stack.cast"
    ? root.querySelector("[data-testid=stack-toggle]")
    : typeof landRef === "string"
      ? root.querySelector(`[data-own-battlefield=true] [data-card-ref="${CSS.escape(landRef)}"]`)
      : undefined;
  const fromElement = move ? hand : activity.drew ? library : null;
  const toElement = move ? destination : activity.drew ? hand : null;
  const from = fromElement ? fromElement.getBoundingClientRect() : undefined;
  const to = toElement ? toElement.getBoundingClientRect() : undefined;

  if (library && activity.milled) pulse(library, "var(--accent)", "mill");

  // Use public life totals and marked damage to identify an impact. Some
  // damage is prevented or immediately removed, so a target may be absent.
  if (events.some((event) => event.code === "combat.damage")) {
    let remainingObjectPulses = 4;
    for (const seat of ["A", "B", "C", "D"]) {
      const oldPlayer = asRecord(previous[seat]);
      const player = asRecord(players[seat]);
      const board = root.querySelector(`[data-testid="player-${seat}"]:not([hidden])`);
      if (!board) continue;
      if (Number(player.life) < Number(oldPlayer.life)) {
        const life = board.querySelector("[data-player-ref]");
        if (life) pulse(life, "#e99266", "damage");
      }
      const marks = new Map(asList(oldPlayer.bf).map((card) => {
        const old = asRecord(card);
        return [old.id, Number(old.dmg ?? 0)] as const;
      }));
      for (const card of asList(player.bf)) {
        if (remainingObjectPulses === 0) break;
        const current = asRecord(card);
        if (typeof current.id !== "string" || Number(current.dmg ?? 0) <= (marks.get(current.id) ?? 0)) continue;
        const damaged = board.querySelector(`[data-card-ref="${CSS.escape(current.id)}"]`);
        if (!damaged) continue;
        pulse(damaged, "#e99266", "damage");
        remainingObjectPulses--;
      }
    }
  }
  if (!from?.width || !to?.width) return;
  const fromX = from.left + from.width / 2;
  const fromY = from.top + from.height / 2;
  const card = root.ownerDocument.createElement("span");
  card.className = "card-transfer-animation";
  card.dataset.motion = move?.code ?? "card.draw";
  card.setAttribute("aria-hidden", "true");
  card.style.left = `${fromX - 14}px`;
  card.style.top = `${fromY - 20}px`;
  root.ownerDocument.body.append(card);
  const animation = card.animate([
    { transform: "translate(0, 0) rotate(-7deg)", opacity: .85 },
    { transform: `translate(${to.left + to.width / 2 - fromX}px, ${to.top + to.height / 2 - fromY}px) rotate(0)`, opacity: 0 },
  ], { duration: 360, easing: "cubic-bezier(.25,.8,.5,1)" });
  animation.finished.then(() => card.remove(), () => card.remove());
}

export function TableMotion({ view, ownSeat }: { view: ProjectedView; ownSeat: string }) {
  const cursor = useRef<number | null>(null);
  const priorView = useRef<ProjectedView | null>(null);
  const noticeRoot = useRef<HTMLDivElement>(null);
  const outcomeElement = useRef<HTMLSpanElement>(null);
  const [notice, setNotice] = useState<{ id: number; text: string; elimination: boolean }>();
  const [ownNotice, setOwnNotice] = useState<{ id: number; text: string }>();
  useEffect(() => {
    const prior = priorView.current;
    priorView.current = view;
    const recent = projectedPublicEvents(view);
    const latest = Math.max(cursor.current ?? 0, ...recent.map((event) => event.id));
    const previous = cursor.current;
    cursor.current = latest;
    if (previous === null || latest <= previous) return;
    const events = recent.filter((event) => event.id > previous);
    const activity = summarizeTableActivity(events, ownSeat);
    if (activity.ownText) setOwnNotice({ id: latest, text: activity.ownText });
    const last = [...events].reverse().find((event) => event.code === "player.eliminated") ?? activity.latestPublic;
    if (last) {
      const summary = publicEventSummary(last);
      const elimination = last.code === "player.eliminated";
      const seat = tableSeat(last.actor);
      const action = activityRowSummary(summary, seat);
      const text = seat && (elimination || last.code === "stack.cast")
        ? "Seat " + seat + " " + action.charAt(0).toLowerCase() + action.slice(1) : summary;
      setNotice({ id: last.id, elimination, text });
    }
    const root = noticeRoot.current?.closest<HTMLElement>(".game-shell");
    const window = root?.ownerDocument.defaultView;
    if (!prior || !root || !window || prefersReducedMotion(window)) return;
    if (!activity.drew && !activity.milled && !events.some((event) =>
      ["land.play", "stack.cast", "combat.damage"].includes(event.code))) return;
    const frame = window.requestAnimationFrame(() => playTableMotion(root, prior, view, events, ownSeat, activity));
    return () => window.cancelAnimationFrame(frame);
  }, [ownSeat, view]);
  useEffect(() => {
    if (!notice) return;
    const outcome = outcomeElement.current;
    const outcomeView = outcome?.ownerDocument.defaultView;
    const motion = outcomeView ? reducedMotionQuery(outcomeView) : undefined;
    if (notice.elimination && outcome && motion && !motion.matches) pulse(outcome, "#c58ac7", "elimination");
    const timer = window.setTimeout(() => setNotice(undefined), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (!ownNotice) return;
    const timer = window.setTimeout(() => setOwnNotice(undefined), 3200);
    return () => window.clearTimeout(timer);
  }, [ownNotice]);
  return <div ref={noticeRoot} className="table-move-notice" aria-live="polite">
    {ownNotice && <span key={`own-${ownNotice.id}`}>{ownNotice.text}</span>}
    {notice && <span key={notice.id} ref={notice.elimination ? outcomeElement : undefined}>{notice.text}</span>}
  </div>;
}
