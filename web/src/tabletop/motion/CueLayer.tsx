import { useLayoutEffect, useRef, type RefObject } from "react";
import type { ProjectedView } from "../../protocol";
import type { CombatContactDriver } from "../scene/CombatContacts";
import { contactArrival, lateContactLimit } from "./contactPose";
import { combatCueEntities, combatCueEntity, planCombatCues, type CombatCue } from "./planCues";
import styles from "./combatCues.module.css";
import { combatContactEnabled } from "../renderingOptions";

const cueLifetime = 560;
const cueDeadline = 900;

type MountedCue = {
  cue: CombatCue;
  node: HTMLElement;
  anchor: HTMLElement;
  origin?: HTMLElement;
  expire: number;
  amount: HTMLElement;
  total: number;
};

function anchorFor(field: HTMLElement, endpoint: CombatCue["recipient"]) {
  const ref = CSS.escape(endpoint.ref);
  return field.querySelector<HTMLElement>(endpoint.kind === "seat"
    ? `[data-meridian-face="${ref}"]`
    : `[data-scene-key][data-card-ref="${ref}"]:not([data-zone-well])`);
}

function position(anchor: HTMLElement, layer: DOMRect) {
  const box = anchor.getBoundingClientRect();
  return box.width && box.height ? {
    x: box.left + box.width / 2 - layer.left, y: box.top + box.height / 2 - layer.top,
  } : undefined;
}

export default function CueLayer({ view, driver, motionEnabled }: {
  view: ProjectedView; driver: RefObject<CombatContactDriver | null>; motionEnabled: boolean;
}) {
  const root = useRef<HTMLDivElement>(null);
  const seen = useRef<number | undefined>(undefined);
  const active = useRef<MountedCue[]>([]);

  useLayoutEffect(() => {
    const layer = root.current;
    const owner = layer?.ownerDocument.defaultView;
    if (!layer || !owner) return;

    function clear() {
      for (const item of active.current) {
        owner!.clearTimeout(item.expire);
        driver.current?.cancel(item.cue.key);
        item.node.remove();
      }
      active.current = [];
    }

    owner.addEventListener("resize", clear);
    owner.addEventListener("pagehide", clear);
    owner.document.addEventListener("visibilitychange", clear);
    const field = layer.closest("[data-testid=meridian-field]");
    field?.addEventListener("webglcontextlost", clear, true);
    return () => {
      owner.removeEventListener("resize", clear);
      owner.removeEventListener("pagehide", clear);
      owner.document.removeEventListener("visibilitychange", clear);
      field?.removeEventListener("webglcontextlost", clear, true);
      clear();
    };
  }, [driver, motionEnabled]);

  useLayoutEffect(() => {
    const layer = root.current;
    const owner = layer?.ownerDocument.defaultView;
    const field = layer?.closest<HTMLElement>("[data-testid=meridian-field]");
    const entities = combatCueEntities(view);
    const planned = planCombatCues(seen.current, view, entities);
    seen.current = planned.seen;
    if (!layer || !owner || !field) return;
    active.current = active.current.filter(item => {
      if (!planned.reset && item.anchor.isConnected && entities.has(combatCueEntity(item.cue.recipient))
          && (!item.origin || item.origin.isConnected && item.cue.source && entities.has(combatCueEntity(item.cue.source)))) {
        return true;
      }
      owner.clearTimeout(item.expire);
      driver.current?.cancel(item.cue.key);
      item.node.remove();
      return false;
    });
    if (owner.document.visibilityState === "hidden" || !planned.cues.length
      || view.receivedAt !== undefined && owner.performance.now() - view.receivedAt > cueDeadline) return;

    const rect = layer.getBoundingClientRect();
    const offsets = new Map<string, number>();
    const residual = new Map<string, MountedCue>();
    const animate = motionEnabled && !owner.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const allowContact = combatContactEnabled && animate
      && (view.receivedAt === undefined || owner.performance.now() - view.receivedAt <= lateContactLimit);
    for (const cue of planned.cues) {
      const anchor = anchorFor(field, cue.recipient);
      const to = anchor && position(anchor, rect);
      if (!anchor || !to) continue;
      const origin = cue.source ? anchorFor(field, cue.source) : null;
      const from = origin && position(origin, rect);
      const launched = Boolean(allowContact && from && driver.current?.launch(cue));
      const recipientKey = combatCueEntity(cue.recipient);
      const group = cue.event + ":" + recipientKey;
      const aggregate = !launched ? residual.get(group) : undefined;
      if (aggregate) {
        aggregate.total += cue.amount;
        aggregate.amount.textContent = "−" + aggregate.total;
        aggregate.node.querySelector("[data-contact-trail]")?.remove();
        delete aggregate.node.dataset.damageSource;
        aggregate.origin = undefined;
        continue;
      }
      const node = owner.document.createElement("div");
      node.className = styles.hit;
      node.dataset.combatCue = cue.key;
      node.dataset.damageStep = String(cue.step);
      node.dataset.damageRecipient = cue.recipient.ref;
      node.dataset.damageRevision = String(view.viewRevision);
      if (view.receivedAt !== undefined) node.dataset.damageReceivedAt = String(view.receivedAt);
      node.dataset.damageInstalledAt = String(owner.performance.now());
      node.dataset.firstStrike = String(cue.firstStrike);
      node.dataset.contactMode = launched ? "flight" : "amount";
      if (origin && from && cue.source) node.dataset.damageSource = cue.source.ref;

      if (animate && !launched && origin && from && cue.source) {
        const trail = owner.document.createElement("span");
        const dx = to.x - from.x;
        const dy = to.y - from.y;
        trail.className = styles.trail;
        trail.style.left = `${from.x}px`;
        trail.style.top = `${from.y}px`;
        trail.style.width = `${Math.hypot(dx, dy)}px`;
        trail.style.rotate = `${Math.atan2(dy, dx)}rad`;
        trail.dataset.contactTrail = "";
        node.append(trail);
      }
      const offset = offsets.get(recipientKey) ?? 0;
      offsets.set(recipientKey, offset + 1);
      const amount = owner.document.createElement("span");
      amount.className = styles.amount;
      amount.textContent = "−" + cue.amount;
      amount.style.left = `${to.x + (cue.recipient.kind === "seat" ? 18 : 0)}px`;
      amount.style.top = `${to.y - offset * 16}px`;
      if (launched) amount.style.animationDelay = contactArrival + "ms";
      node.append(amount);
      layer.append(node);
      const expire = owner.setTimeout(() => {
        node.remove();
        active.current = active.current.filter(item => item.node !== node);
      }, cueLifetime + (launched ? contactArrival : 0));
      const mounted = { cue, node, anchor, origin: from ? origin ?? undefined : undefined, expire, amount, total: cue.amount };
      active.current.push(mounted);
      if (!launched) residual.set(group, mounted);
    }
  }, [view, driver, motionEnabled]);

  return <div ref={root} className={styles.cues} aria-hidden="true" data-testid="meridian-combat-cues"
    data-static={!motionEnabled || undefined} />;
}
