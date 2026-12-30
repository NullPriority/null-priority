import { combatPaths } from "./tabletop/combatPaths";
import { useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { asList, asRecord } from "./CardSurface";
import type { ProjectedView } from "./protocol";
import type { CombatAim, CombatLink } from "./combatPresentation";
import { markerId, type CompanionLink } from "./CompanionLinks";
import { center, edge, drawAttackGroup, drawMeridianArrow, type Bounds } from "./tabletop/meridianArrow";
import "./combat-presentation.css";

type Point = { x: number; y: number };

export function targetZones(view: ProjectedView): Map<string, string> {
  const result = new Map<string, string>();
  for (const [seat, player] of Object.entries(asRecord(view.state.players))) {
    for (const [zone, rows] of Object.entries(asRecord(player))) {
      if (!["gy", "ex", "cmd", "known_top"].includes(zone)) continue;
      for (const item of asList(rows)) {
        const ref = asRecord(item).id;
        if (typeof ref === "string") result.set(ref, `${seat}-${zone}`);
      }
    }
  }
  return result;
}

function visibleBounds(node: Element): Bounds | null {
  const document = node.ownerDocument;
  const window = document.defaultView!;
  if (window.getComputedStyle(node).visibility !== "visible") return null;
  const box = node.getBoundingClientRect();
  let left = Math.max(0, box.left);
  let right = Math.min(window.innerWidth, box.right);
  let top = Math.max(0, box.top);
  let bottom = Math.min(window.innerHeight, box.bottom);
  for (let parent = node.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
    const style = window.getComputedStyle(parent);
    if (style.overflowX !== "visible") {
      const clip = parent.getBoundingClientRect();
      left = Math.max(left, clip.left);
      right = Math.min(right, clip.right);
    }
    if (style.overflowY !== "visible") {
      const clip = parent.getBoundingClientRect();
      top = Math.max(top, clip.top);
      bottom = Math.min(bottom, clip.bottom);
    }
  }
  return right > left && bottom > top ? { left, right, top, bottom } : null;
}

function portraitAnchor(doc: Document, ref: string, seat?: string): Bounds | null {
  if (!seat || ref !== seat) return null;
  const node = doc.querySelector('[data-meridian-avatar="' + CSS.escape(seat) + '"]');
  const rect = node && visibleBounds(node);
  if (!rect) return null;
  const x = (rect.left + rect.right) / 2, y = rect.top + (rect.bottom - rect.top) * .44;
  const radius = Math.min(rect.right - rect.left, rect.bottom - rect.top) * .425;
  return { left: x - radius, top: y - radius, right: x + radius, bottom: y + radius, portrait: true };
}

// Use the particular card in an open fan, or its public pile when tucked.
// Never search by name or use a hidden-zone card as an ability origin.
function permanentSelectors(id: string) {
  return [
    `[data-attachment-select="${id}"]`,
    `[data-scene-key][data-card-ref="${id}"]:not([data-zone-well])`,
    `[data-attachment-refs~="${id}"]`,
  ];
}

function permanentBounds(document: Document, ref: string) {
  for (const selector of permanentSelectors(CSS.escape(ref))) {
    const node = document.querySelector(selector);
    const box = node && visibleBounds(node);
    if (box) return box;
  }
}

function anchor(document: Document, ref: string, zone?: string, seat?: string, source = false): Bounds | null {
  const portrait = portraitAnchor(document, ref, seat);
  if (portrait) return portrait;
  const id = CSS.escape(ref);
  const selectors = [...permanentSelectors(id), `[data-card-ref="${id}"]`, `[data-stack-ref="${id}"]`, `[data-player-ref="${id}"]`];
  if (source) selectors.unshift(
    '[data-flight-ref="' + id + '"]', '[data-tableau-ref="' + id + '"]', '[data-compact-stack-source="' + id + '"]', '[data-fan-face="' + id + '"]',
`[data-zone-offer][data-card-ref="${id}"].selected-card`);
  if (source) selectors.push(`[data-action-source="${id}"]`);
  else selectors.unshift(`[data-tableau-ref="${id}"]`);
  if (zone) selectors.push(`[data-target-zone="${CSS.escape(zone)}"]`);
  if (seat) selectors.push(`[data-seat-anchor="${CSS.escape(seat)}"]`);
  for (const selector of selectors) {
    for (const node of document.querySelectorAll(selector)) {
      const bounds = visibleBounds(node);
      if (bounds && node.matches("[data-tableau-ref], [data-flight-ref]")) {
        // Aim at the strip still exposed by the next card in the pile.
        if (!source && node.hasAttribute("data-tableau-depth")) {
          const depth = Number(node.getAttribute("data-tableau-depth"));
          const above = document.querySelector(`[data-tableau-depth="${depth - 1}"]`);
          const left = above && visibleBounds(above)?.left;
          if (left && left > bounds.left) bounds.right = Math.min(bounds.right, left);
        }
        return { ...bounds, floatingSpell:true };
      }
      if (bounds && node.matches("[data-attachment-select], [data-scene-key]:not([data-zone-well])")) return {...bounds,fieldCard:true};
      if (bounds) return node.closest("[data-stack-ref]") ? { ...bounds, stackRow: true } : bounds;
    }
  }
  return null;
}

function combatAnchor(document: Document, ref: string, seat?: string): Bounds | null {
  const portrait = portraitAnchor(document, ref, seat);
  if (portrait) return portrait;
  const id = CSS.escape(ref);
  const selectors = [
    '[data-entering-attacker="' + id + '"]',
    '[data-testid="meridian-field"] button[data-scene-key][data-card-ref="' + id + '"]:not([data-zone-well])',
    '[data-meridian-plinth][data-player-ref="' + id + '"]',
    '.player-board .battlefield-card[data-card-ref="' + id + '"]',
    '.player-board > header [data-player-ref="' + id + '"]',
  ];
  if (ref === seat) selectors.push('[data-seat-anchor="' + id + '"]');
  for (const selector of selectors) {
    for (const node of document.querySelectorAll(selector)) {
      const bounds = visibleBounds(node);
      if (bounds) return bounds;
    }
  }
  return null;
}

function classicArrow(ctx: CanvasRenderingContext2D, from: Bounds, target: Bounds, aiming: boolean, stackLink: boolean, viewportWidth: number, color?: string, direct = false) {
  const origin = center(from);
  const destination = center(target);
  const adjacent = !direct && Math.abs(origin.y - destination.y) < 24 && Math.abs(origin.x - destination.x) < 150;
  const start = stackLink ? { x: from.right + 1, y: origin.y }
    : adjacent ? { x: origin.x, y: from.top - 3 } : edge(from, destination, 3);
  const to = stackLink ? { x: target.right + 1, y: destination.y }
    : adjacent ? { x: destination.x, y: target.top - 3 } : edge(target, origin, 3);
  if (Math.hypot(to.x - start.x, to.y - start.y) < 8) return false;
  const distance = Math.hypot(to.x - start.x, to.y - start.y);
  const bend = direct ? 0 : adjacent ? 28 : Math.min(51, distance * .11 + 9);
  const gutter = Math.min(viewportWidth - 5, Math.max(start.x, to.x) + 15);
  const endControl = stackLink ? { x: gutter, y: to.y }
    : { x: (start.x + to.x) / 2, y: (start.y + to.y) / 2 - bend };
  const hue = color ?? "#c8e0cf";
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.setLineDash(aiming ? [5, 5] : []);
  ctx.beginPath();
  ctx.moveTo(start.x, start.y);
  if (stackLink) ctx.bezierCurveTo(gutter, start.y, endControl.x, endControl.y, to.x, to.y);
  else ctx.quadraticCurveTo(endControl.x, endControl.y, to.x, to.y);
  ctx.strokeStyle = "rgb(5 10 7 / 80%)";
  ctx.lineWidth = 4.25;
  ctx.stroke();
  ctx.strokeStyle = hue;
  ctx.lineWidth = aiming ? 1.4 : 1.85;
  ctx.stroke();
  ctx.setLineDash([]);
  const angle = Math.atan2(to.y - endControl.y, to.x - endControl.x);
  ctx.fillStyle = hue;
  ctx.beginPath();
  ctx.moveTo(to.x, to.y);
  for (const offset of [-0.38, 0.38]) {
    ctx.lineTo(to.x - Math.cos(angle + offset) * 9, to.y - Math.sin(angle + offset) * 9);
  }
  ctx.closePath();
  ctx.fill();
  ctx.beginPath();
  ctx.arc(start.x, start.y, 1.9, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  return true;
}

function pointedTarget(field: Element, point: Point, eligible: ReadonlySet<string>) {
  for (const node of field.querySelectorAll("[data-eligible-target][data-card-ref], [data-tableau-ref]")) {
    const ref = node.getAttribute("data-tableau-ref") ?? node.getAttribute("data-card-ref");
    if (!ref || !eligible.has(ref)) continue;
    const bounds = node.getBoundingClientRect();
    if (point.x >= bounds.left && point.x <= bounds.right &&
        point.y >= bounds.top && point.y <= bounds.bottom) return ref;
  }
}

function aimGuide(source: Bounds, viewport: Window): Bounds {
  const { x, y } = center(source);
  const inward = { x: viewport.innerWidth * .46, y: viewport.innerHeight * .45 };
  const angle = Math.atan2(inward.y - y, inward.x - x);
  const rim = edge(source, { x: x + Math.cos(angle), y: y + Math.sin(angle) }, 0);
  const length = Math.min(80, viewport.innerHeight * .08);
  const tipX = rim.x + length * Math.cos(angle), tipY = rim.y + length * Math.sin(angle);
  return { left: tipX, right: tipX, top: tipY, bottom: tipY };
}

export function TargetArrowLayer({
  sourceRef, targets, candidates, zones, stackPositions, combatLinks, combatAim, seats, host, traceOrigin, abilityOrigin, draftAim, movingSource, links,
}: {
  links?: readonly CompanionLink[];
  sourceRef: string;
  targets: readonly string[];
  candidates: readonly string[];
  zones: Map<string, string>;
  stackPositions: ReadonlyMap<string, number>;
  combatLinks: readonly CombatLink[];
  combatAim?: CombatAim;
  seats: ReadonlyMap<string, string>;
  host?: HTMLElement;
  traceOrigin?: string;
  abilityOrigin?: string;
  draftAim?: boolean;
  movingSource?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const pointer = useRef<Point | null>(null);
  const active = Boolean(sourceRef && (targets.length || candidates.length || traceOrigin)) || combatLinks.length > 0 || Boolean(combatAim) || Boolean(links?.length);

  useLayoutEffect(() => {
    const surface = canvas.current;
    const context = surface?.getContext("2d");
    if (!active || !surface || !context) return;
    const document = surface.ownerDocument;
    const window = document.defaultView!;
    const meridian = Boolean(document.querySelector(".game-shell[data-tabletop]"));
    const arrow: typeof drawMeridianArrow = meridian ? drawMeridianArrow : classicArrow;
    const marker = (link: CompanionLink) => {
      const element = document.querySelector('[data-window-link="' + CSS.escape(markerId(link)) + '"]');
      return element ? visibleBounds(element) : null;
    };
    const boundsFor = (ref: string, source = false) => anchor(document, ref, zones.get(ref), seats.get(ref), source);
    const palette = new Map<string, string | undefined>();
    const colorFor = (ref: string) => {
      const seat = seats.get(ref);
      if (!seat) return undefined;
      if (!palette.has(seat)) {
        const marker = document.querySelector('[data-seat="' + CSS.escape(seat) + '"]');
        palette.set(seat, marker ? window.getComputedStyle(marker).getPropertyValue("--seat-color").trim() || undefined : undefined);
      }
      return palette.get(seat);
    };
    const eligible = new Set(candidates);
    const candidateZones = new Set(candidates.map((ref) => zones.get(ref)));
    const selectedZones = new Set(targets.map((ref) => zones.get(ref)));
    let frame = 0;
    const draw = () => {
      frame = 0;
      const scale = window.devicePixelRatio || 1;
      const width = Math.round(window.innerWidth * scale);
      const height = Math.round(window.innerHeight * scale);
      if (surface.width !== width || surface.height !== height) {
        surface.width = width;
        surface.height = height;
      }
      context.setTransform(scale, 0, 0, scale, 0, 0);
      context.clearRect(0, 0, window.innerWidth, window.innerHeight);
      // A compact sheet covers the board. Its public target list remains
      // visible, but no board vector may be painted over that document.
      if (meridian && !host && document.querySelector("[data-compact-table] [data-meridian-sheet]:not([hidden])")) {
        surface.dataset.arrowCount = surface.dataset.attackArrowCount = surface.dataset.blockArrowCount = "0";
        surface.dataset.stagedCombatArrowCount = "0";
        surface.dataset.tracedSource = "";
        return;
      }
      // Keep a targeted ability connected to its public source after payment.
      // If the permanent left play, retain the stack row as the source.
      const origin = abilityOrigin && !traceOrigin ? permanentBounds(document, abilityOrigin) : null;
      const source = origin ? { ...origin, fieldCard: true } : sourceRef ? boundsFor(sourceRef, true) : null;
      const targetBounds = (ref: string) => source?.fieldCard && ref === (origin ? abilityOrigin : sourceRef)
        ? source : boundsFor(ref);
      const protectedLabels = meridian && source?.fieldCard
        ? Array.from(document.querySelectorAll(
          "[data-compact-table] :is([data-meridian-plinth], [data-zone-well] > b, [data-lane-types], [data-lane-pages], [data-lane-caption], " +
          "[data-seat-target] > :is(strong,small,span:not([data-meridian-avatar])))"), el => el.getBoundingClientRect())
          .filter(box => box.width && box.height)
        : [];
      let attacks = 0;
      let blocks = 0;
      let staged = 0;
      // A card or seat can anchor several links in one synchronous draw.
      const combatAnchors = new Map<string, Bounds | null>();
      const combatBounds = (ref: string) => {
        if (!combatAnchors.has(ref)) combatAnchors.set(ref, combatAnchor(document, ref, seats.get(ref)));
        return combatAnchors.get(ref) ?? null;
      };
      const field = meridian && !host && (combatLinks.length || combatAim) && !links?.length
        ? document.querySelector("#meridian-battlefield") : null;
      let route: ReturnType<typeof combatPaths> | undefined;
      if (field) {
        const area=field.getBoundingClientRect();
        const labels=Array.from(field.querySelectorAll(
          "[data-meridian-plinth], [data-zone-well] > b, [data-lane-caption], [data-lane-pages], [data-lane-types], " +
          "[data-seat-target] > :is(strong,small,span:not([data-meridian-avatar])), [data-power-toughness]"),
          el => el.getBoundingClientRect()).filter(r=>r.width && r.height);
        context.save();
        // Labels steer curves, but never punch holes through the overlay.
        context.beginPath();
        context.rect(area.left,area.top,area.width,area.height);
        context.clip();
        // Large attacks use the grouped path below. Keep individual
        // curve searches bounded even when hundreds of tokens attack.
        if (combatLinks.length <= 12) {
          const cards=Array.from(field.querySelectorAll("[data-scene-key]"), el=>el.getBoundingClientRect());
          route=combatPaths(area, labels, cards, Math.max(1,Math.min(3.4, window.innerWidth/1366, window.innerHeight/768)));
        }
      }
      const pairs = new Map<CombatLink, Bounds>();
      const drawCombat = (link: CombatLink) => {
        const cross = links?.find(row => row.kind === link.kind && row.from === seats.get(link.from) && row.to === seats.get(link.to));
        const from = cross && cross.fromDetached !== Boolean(host) ? marker(cross) : combatBounds(link.from);
        const to = cross && cross.fromDetached === Boolean(host) ? marker(cross) : combatBounds(link.to);
        const color = meridian ? link.kind === "block" ? "#8ce9e4" : "#efbf81" : colorFor(link.from);
        if (!from || !to || !arrow(context, from, to, Boolean(link.staged), false, window.innerWidth, color, Boolean(host && cross), link.kind, false, [], route?.(from,to,pairs.get(link)))) return;
        if (link.kind === "block") blocks++;
        else attacks++;
        if (link.staged) staged++;
      };
      const grouped=new Set<CombatLink>();
      if(meridian&&!host&&!links?.length){
        const bySeat=new Map<string,CombatLink[]>();
        for(const link of combatLinks){
          if(link.kind!=="attack"||!combatBounds(link.to)?.portrait||!combatBounds(link.from))continue;
          const set=bySeat.get(link.to)??[];
          set.push(link);bySeat.set(link.to,set);
        }
        let obstacles:Bounds[]|undefined;
        for(const [seat,group] of bySeat){
          if (group.length === 2) {
            pairs.set(group[0], combatBounds(group[1].from)!);
            pairs.set(group[1], combatBounds(group[0].from)!);
          }
          if(group.length<2)continue;
          obstacles??=Array.from(document.querySelectorAll("#meridian-battlefield :is([data-scene-key],[data-meridian-plinth])"),
            element=>element.getBoundingClientRect()).filter(rect=>!!rect.width&&!!rect.height);
          if(!drawAttackGroup(context,group.map(row=>combatBounds(row.from)!),combatBounds(seat)!,window.innerWidth,obstacles))continue;
          for(const link of group){grouped.add(link);attacks++;if(link.staged)staged++;}
        }
      }
      for(const link of combatLinks)if(!grouped.has(link))drawCombat(link);
      if (combatAim) {
        const point = pointer.current;
        const pointedAt = (point && document.elementFromPoint(point.x, point.y)) ?? document.activeElement;
        const target = pointedAt?.closest("[data-attack-ref], [data-card-ref], [data-player-ref], [data-seat-anchor], [data-seat-target]");
        const positioned = meridian && point && pointedAt?.closest('[data-testid="meridian-field"]')
          && combatAim.destinations.find(ref => {
            const bounds = combatBounds(ref);
            return bounds && point.x >= bounds.left && point.x <= bounds.right && point.y >= bounds.top && point.y <= bounds.bottom;
          });
        const ref = positioned || (target?.getAttribute("data-attack-ref") ?? target?.getAttribute("data-card-ref")
          ?? target?.getAttribute("data-player-ref") ?? target?.getAttribute("data-seat-anchor") ?? target?.getAttribute("data-seat-target"));
        const kind = combatAim.kind ?? "attack";
        const onTarget = ref && combatAim.destinations.includes(ref);
        for (const source of combatAim.sources ?? [combatAim.source]) {
          if (onTarget && ref) {
            drawCombat({ from: source, to: ref, kind, staged: true });
          } else if (meridian && point && pointedAt?.closest('[data-testid="meridian-field"]')) {
            const from = combatBounds(source);
            const aim = { left: point.x, top: point.y, right: point.x, bottom: point.y };
            if (from && arrow(context, from, aim, true, false, window.innerWidth,
                kind==="block" ? "#8ce9e4" : "#efbf81", false, kind)) {
              staged++;
              if (kind==="block") blocks++; else attacks++;
            }
          }
        }
      }
      if (field) context.restore();
      let count = 0;
      let tracedSource = "";
      delete surface.dataset.spellTarget;
      if (host) for (const link of links ?? []) {
        if (link.kind !== "target") continue;
        const start = marker(link);
        if (!start) continue;
        for (const ref of link.selected) {
          const end = boundsFor(ref);
          if (end && arrow(context, start, end, false, false, window.innerWidth, "#b5cbff", true)) count++;
        }
      }
      if (source) {
        // A trace never falls back to a zone label or seat when the original card is absent.
        const origin = traceOrigin ? anchor(document, traceOrigin) : null;
        if (traceOrigin && origin) {
          context.save();
          const traceColor = colorFor(traceOrigin) ?? colorFor(sourceRef);
          context.strokeStyle = traceColor ?? "#c8e0cf";
          context.lineWidth = 2.4;
          context.setLineDash([5, 4]);
          context.strokeRect(origin.left, origin.top, origin.right - origin.left, origin.bottom - origin.top);
          if (traceOrigin !== sourceRef) {
            arrow(context, origin, source, true, stackPositions.has(traceOrigin), window.innerWidth, traceColor, false, "trace");
          }
          context.restore();
          tracedSource = traceOrigin;
        }
        for (const target of new Set(targets)) {
          const cross = !host && links?.find(row => row.kind === "target" && row.selected.includes(target));
          const bounds = cross ? marker(cross) : targetBounds(target);
          const stackLink = stackPositions.has(sourceRef) && stackPositions.has(target)
            && (!meridian || Boolean(source.stackRow && bounds?.stackRow));
          if (bounds?.floatingSpell) surface.dataset.spellTarget = target;
          if (bounds && arrow(context, source, bounds, false, stackLink, window.innerWidth, cross ? "#b5cbff" : colorFor(sourceRef), false, "target", false, protectedLabels)) count++;
        }
        const point = pointer.current;
        const focused = document.activeElement;
        const hovered = point && document.elementFromPoint(point.x, point.y);
        const pointedAt = hovered ?? focused;
        const candidate = pointedAt?.closest("[data-attachment-select], [data-card-ref], [data-player-ref], [data-seat-target], [data-meridian-avatar]");
        const pointedSeat = candidate?.getAttribute("data-seat-target") ?? candidate?.getAttribute("data-meridian-avatar")
          ?? candidate?.getAttribute("data-player-ref");
        const fieldUnderPointer = hovered && !hovered.closest("[data-fan-occluder], [data-fan-entry]")
          && hovered.closest('[data-testid="meridian-field"]');
        // WebGL receives pointer events instead of its DOM anchors. Only test
        // mounted targets on this page, even if the offer lists a whole zone.
        const sceneTarget = draftAim && point && fieldUnderPointer && !pointedSeat
          ? pointedTarget(fieldUnderPointer, point, eligible) : undefined;
        const aimedAt = pointedSeat || sceneTarget || candidate?.getAttribute("data-attachment-select") || candidate?.getAttribute("data-card-ref") || "";
        const zone = pointedAt?.closest("[data-target-zone]");
        const zoneId = zone?.getAttribute("data-target-zone") ?? "";
        if (eligible.has(aimedAt) && !targets.includes(aimedAt)) {
          const bounds = targetBounds(aimedAt);
          if (bounds && arrow(context, source, bounds, true, false, window.innerWidth, colorFor(sourceRef), false, "target", false, protectedLabels)) count++;
        } else if (zone && candidateZones.has(zoneId) && !selectedZones.has(zoneId)) {
          const bounds = visibleBounds(zone);
          if (bounds && arrow(context, source, bounds, true, false, window.innerWidth, colorFor(sourceRef))) count++;
        } else if (draftAim && candidates.length && !targets.includes(aimedAt)) {
          const overSource = point && point.x >= source.left && point.x <= source.right
            && point.y >= source.top && point.y <= source.bottom;
          if (fieldUnderPointer && point && !overSource) {
            const aim = { left: point.x, top: point.y, right: point.x, bottom: point.y };
            if (arrow(context, source, aim, true, false, window.innerWidth, colorFor(sourceRef))) count++;
          } else if (meridian && !targets.length) {
            // Give touch and keyboard users a cue before the first pointer move.
            // Never imply that an arbitrary option was selected among several.
            const hint = candidates.length === 1 ? targetBounds(candidates[0]) : aimGuide(source, window);
            if (hint && arrow(context, source, hint, true, false, window.innerWidth, colorFor(sourceRef), false, "target", false, protectedLabels)) count++;
          }
        }
      }
      surface.dataset.arrowCount = String(count);
      surface.dataset.tracedSource = tracedSource;
      surface.dataset.attackArrowCount = String(attacks);
      surface.dataset.blockArrowCount = String(blocks);
      surface.dataset.stagedCombatArrowCount = String(staged);
      // A raised hand card eases back after targeting starts. Track its CSS
      // transition only while it moves, including the final settled frame.
      const hand = meridian && sourceRef && document.querySelector('[data-fan-face="' + CSS.escape(sourceRef) + '"]');
      const casting = meridian && sourceRef && document.querySelector('[data-flight-ref="' + CSS.escape(sourceRef) + '"]');
      // A pending hand spell can remain at rest while its pilot chooses targets.
      const moving = casting && (!casting.hasAttribute("data-hand-departure") ||
        casting.getAnimations().some(animation => animation.playState === "running"));
      if (moving || (movingSource && movingSource === sourceRef) || (hand && hand.getAnimations().some(a => a instanceof CSSTransition && a.transitionProperty === "transform" && a.playState === "running"))) schedule();
    };
    function schedule() {
      if (!frame) frame = window.requestAnimationFrame(draw);
    }
    function move(event: PointerEvent) {
      pointer.current = { x: event.clientX, y: event.clientY };
      schedule();
    }
    function focus() {
      pointer.current = null;
      schedule();
    }
    draw();
    if (candidates.length || combatAim) {
      window.addEventListener("pointermove", move, { passive: true });
      window.addEventListener("focusin", focus);
      document.documentElement.addEventListener("pointerleave", focus);
    }
    const fanTransitions = ["transitionrun", "transitionend", "transitioncancel"];
    function followSource(event: Event) {
      if (event.target instanceof Element && event.target.getAttribute("data-fan-face") === sourceRef) schedule();
    }
    if (meridian && sourceRef) for (const name of fanTransitions) window.addEventListener(name, followSource);
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    const sizes = new ResizeObserver(schedule);
    const pageChanges = new MutationObserver(schedule);
    // Combat may already be in the first packet, before the lazy field mounts.
    // Subscribe to the shell only until this document has its own board.
    const mounting = new MutationObserver(watchTable);
    function watchTable() {
      const table = document.querySelector('.table-workspace, [data-testid="meridian-field"]');
      if (!table) return false;
      mounting.disconnect();
      pageChanges.observe(table, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-hidden", "hidden"] });
      const frame = table.closest("[data-meridian-frame]");
      if (frame) pageChanges.observe(frame, {subtree:true,childList:true,attributes:true,
        attributeFilter:["hidden","aria-hidden","data-meridian-sheet","data-compact-stack-source","data-tableau-ref","data-tableau-depth","data-attachment-refs"]});
      sizes.observe(table);
      for (const node of document.querySelectorAll(".player-board, .table-sidebar, .companion-links")) sizes.observe(node);
      schedule();
      return true;
    }
    if (!watchTable()) {
      const shell = document.querySelector(".game-shell");
      if (shell) mounting.observe(shell, { childList: true, subtree: true });
    }
    return () => {
      window.cancelAnimationFrame(frame);
      mounting.disconnect();
      pageChanges.disconnect();
      sizes.disconnect();
      window.removeEventListener("pointermove", move);
      window.removeEventListener("focusin", focus);
      document.documentElement.removeEventListener("pointerleave", focus);
      for (const name of fanTransitions) window.removeEventListener(name, followSource);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
    };
  }, [active, candidates, sourceRef, targets, zones, stackPositions, combatLinks, combatAim, seats, host, traceOrigin, abilityOrigin, draftAim, movingSource, links]);

  return active ? createPortal(<canvas ref={canvas} className="target-arrow-layer"
    aria-hidden="true" data-testid="target-arrow-layer" data-source-ref={sourceRef || undefined} />, host ?? document.body) : null;
}
