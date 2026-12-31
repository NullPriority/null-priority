import { useLayoutEffect, useRef, type RefObject } from "react";
import type { ProjectedView } from "../../protocol";
import type { CombatContactDriver } from "../scene/CombatContacts";
import { publicClashes } from "./combatClash";
import { strikeTiming, lateContactLimit } from "./contactPose";
import { combatCueEntities, combatCueEntity, planCombatCues, type CombatCue } from "./planCues";
import styles from "./combatCues.module.css";
import { combatContactEnabled, type CombatMotion } from "../renderingOptions";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";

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
  cleanup?: () => void;
};

function anchorFor(field: HTMLElement, endpoint: CombatCue["recipient"]) {
  const ref = CSS.escape(endpoint.ref);
  return field.querySelector<HTMLElement>(
    endpoint.kind === "seat"
      ? `[data-meridian-face="${ref}"]`
      : `[data-scene-key][data-card-ref="${ref}"]:not([data-zone-well])`,
  );
}

function position(anchor: HTMLElement, layer: DOMRect) {
  const box = anchor.getBoundingClientRect();
  return box.width && box.height
    ? {
        x: box.left + box.width / 2 - layer.left,
        y: box.top + box.height / 2 - layer.top,
      }
    : undefined;
}

export default function CueLayer({
  view,
  driver,
  motionEnabled,
  combatMotion,
}: {
  view: ProjectedView;
  driver: RefObject<CombatContactDriver | null>;
  motionEnabled: boolean;
  combatMotion: CombatMotion;
}) {
  const root = useRef<HTMLDivElement>(null);
  const previous = useRef<ProjectedView | undefined>(undefined);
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
        item.cleanup?.();
        item.node.remove();
      }
      active.current = [];
    }

    const media = reducedMotionQuery(owner);
    media.addEventListener("change", clear);
    owner.addEventListener("resize", clear);
    owner.addEventListener("pagehide", clear);
    owner.document.addEventListener("visibilitychange", clear);
    const field = layer.closest("[data-testid=meridian-field]");
    field?.addEventListener("webglcontextlost", clear, true);
    return () => {
      media.removeEventListener("change", clear);
      owner.removeEventListener("resize", clear);
      owner.removeEventListener("pagehide", clear);
      owner.document.removeEventListener("visibilitychange", clear);
      field?.removeEventListener("webglcontextlost", clear, true);
      clear();
    };
  }, [driver, motionEnabled, combatMotion]);

  useLayoutEffect(() => {
    const layer = root.current;
    const owner = layer?.ownerDocument.defaultView;
    const field = layer?.closest<HTMLElement>("[data-testid=meridian-field]");
    const old = previous.current;
    previous.current = view;
    // The parent remounts this layer whenever the game or pilot changes.
    const clashes = old && old !== view ? publicClashes({ view: old, scope: old.principal }, { view, scope: view.principal }) : [];
    const entities = combatCueEntities(view);
    const planned = planCombatCues(seen.current, view, entities);
    seen.current = planned.seen;
    if (!layer || !owner || !field) return;
    active.current = active.current.filter((item) => {
      if (
        !planned.reset &&
        item.anchor.isConnected &&
        entities.has(combatCueEntity(item.cue.recipient)) &&
        (!item.origin ||
          (item.origin.isConnected && item.cue.source && entities.has(combatCueEntity(item.cue.source))))
      ) {
        return true;
      }
      owner.clearTimeout(item.expire);
      driver.current?.cancel(item.cue.key);
      item.cleanup?.();
      item.node.remove();
      return false;
    });
    const finale = field.hasAttribute("data-meridian-final");
    if (
      owner.document.visibilityState === "hidden" ||
      !planned.cues.length ||
      (!finale && view.receivedAt !== undefined && owner.performance.now() - view.receivedAt > cueDeadline)
    )
      return;

    const rect = layer.getBoundingClientRect();
    const offsets = new Map<string, number>();
    const residual = new Map<string, MountedCue>();
    const animate =
      motionEnabled && combatMotion !== "amount" && !prefersReducedMotion(owner);
    const allowContact =
      combatContactEnabled &&
      animate &&
      (finale || view.receivedAt === undefined || owner.performance.now() - view.receivedAt <= lateContactLimit);
    const sources = new Set(planned.cues.flatMap((c) => (c.source?.kind === "card" ? [c.source.ref] : [])));
    const singleDestination = sources.size === planned.cues.length;
    const limit = singleDestination || planned.cues.every((c) => c.recipient.kind === "seat") ? 6 : 3;
    const next = new Map<number, number>();
    const chain = new Map<string, { amount: HTMLElement; sum: number; hits: number }>();
    // Across a simultaneous wave, alternate the two halves of the row.
    // Keep the event and step boundaries intact. Only visual slots change.
    const ranks = new Map<string, number>();
    if (limit === 6 && sources.size >= 4 && allowContact) {
      const locations = [...sources]
        .flatMap((ref) => {
          const a = anchorFor(field, { ref, kind: "card" });
          return a ? [{ ref, x: a.getBoundingClientRect().left }] : [];
        })
        .sort((a, b) => a.x - b.x)
        .slice(0, limit);
      const split = Math.ceil(locations.length / 2);
      locations.forEach(({ ref }, i) => ranks.set(ref, i < split ? 2 * i : 2 * (i - split) + 1));
    }
    for (const cue of planned.cues) {
      const anchor = anchorFor(field, cue.recipient);
      const to = anchor && position(anchor, rect);
      if (!anchor || !to) continue;
      const origin = cue.source ? anchorFor(field, cue.source) : null;
      const from = origin && position(origin, rect);
      const recipientKey = combatCueEntity(cue.recipient);
      const group = cue.event + ":" + cue.step + ":" + recipientKey;
      let mounted: MountedCue;
      const strike = () => {
        if (!mounted?.node.isConnected) return;
        const { amount, node } = mounted;
        const prior = chain.get(group);
        if (prior) prior.amount.hidden = true;
        const sum = (prior?.sum ?? 0) + mounted.total;
        const hits = (prior?.hits ?? 0) + 1;
        chain.set(group, { amount, sum, hits });
        if (hits > 1) {
          amount.textContent = "−" + sum;
          amount.dataset.hitCount = String(hits);
          amount.style.top = prior!.amount.style.top;
        }
        amount.hidden = false;
        node.dataset.damageShownAt = String(owner.performance.now());
        if (cue.recipient.kind === "seat") {
          field.dispatchEvent(new CustomEvent("meridian-combat-readout", { detail: cue.key }));
        }
        owner.clearTimeout(mounted.expire);
        mounted.expire = owner.setTimeout(expireCue, cueLifetime);
      };
      const index = next.get(cue.event) ?? 0;
      const rank = cue.source ? ranks.get(cue.source.ref) : undefined;
      const timing = strikeTiming(rank ?? index, Math.min(limit, sources.size));
      const clash = allowContact && !cue.source && clashes.find(c => c.event === cue.event &&
        (cue.recipient.ref === c.blocker || cue.recipient.ref === c.attacker));
      const launched = Boolean(
        allowContact &&
        from &&
        index < limit &&
        (!ranks.size || rank !== undefined) &&
        driver.current?.launch(cue, timing, strike),
      );
      if (launched) next.set(cue.event, index + 1);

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
      const unit = Math.min(2.6, Math.max(1, rect.height / 840));
      const seat = cue.recipient.kind === "seat";
      const line = launched ? 0 : offset;
      const side = seat ? 27 * unit : 0;
      amount.style.left = Math.max(23, Math.min(rect.width - 23, to.x + side)) + "px";
      amount.style.top = Math.max(34 * unit, to.y - line * 18 * unit) + "px";
      amount.style.fontSize = Math.round(13 * unit) + "px";
      if (launched || clash) amount.hidden = true;
      node.append(amount);
      layer.append(node);
      function expireCue() {
        node.remove();
        active.current = active.current.filter((item) => item.node !== node);
      }
      const expire = owner.setTimeout(expireCue, launched || clash ? 3400 : cueLifetime);
      mounted = {
        cue,
        node,
        anchor,
        origin: from ? (origin ?? undefined) : undefined,
        expire,
        amount,
        total: cue.amount,
      };
      active.current.push(mounted);
      if (clash) {
        node.dataset.contactMode = "clash";
        const badge = anchor.querySelector<HTMLElement>("[data-damage-badge]");
        const previousVisibility = badge?.style.visibility ?? "";
        if (badge) badge.style.visibility = "hidden";
        mounted.cleanup = () => {
          field.removeEventListener("meridian-impact-sparks", contact, true);
          owner.clearTimeout(timeout);
          if (badge) badge.style.visibility = previousVisibility;
        };
        const show = () => { mounted.cleanup?.(); mounted.cleanup = undefined; strike(); };
        const contact = (event: Event) => {
          if ((event as CustomEvent).detail?.key === "clash-" + cue.event) show();
        };
        const timeout = owner.setTimeout(show, 1150);
        field.addEventListener("meridian-impact-sparks", contact, true);
      }
      if (!launched) residual.set(group, mounted);
    }
  }, [view, driver, motionEnabled, combatMotion]);

  return (
    <div
      ref={root}
      className={styles.cues}
      aria-hidden="true"
      data-testid="meridian-combat-cues"
      data-static={!motionEnabled || combatMotion === "amount" || undefined}
    />
  );
}
