import { list, record } from "../../../choices";
import { visibleCardImageUrl } from "../../../CardSurface";
import { meridianCardBackImage } from "../../cardBack";
import { cover } from "./pileFlight";
import { publicFace, visiblePermanent } from "./pileFaces";
import { dock } from "../drawFlight";
import { captureFans } from "../fanTravel";
import type { BoardMotion } from "../planCues";
import { exileStepMs, publicTransferMs, zoneShowsTransferCard, type OutcomeCue } from "../planOutcomeMotion";
import styles from "../outcomeMotion.module.css";
import { box, cardAnchor, overlaps, seatAnchor, shell, type Effect, type Matched,
  type Previous, type PublicPrints, type Transfer } from "./outcomeDom";

type Cause = "leave" | "death" | "sacrifice" | "destroy" | "series" | "conceal" | "return" | "transfer";
type Started = Array<[string, Effect]>;

// Reproduce the renderer's projection around the centre of the travelling
// print. The supplied matrix maps the upper-left corner of a measured slab.
function projection(plane: DOMMatrixReadOnly | undefined, rect: DOMRect, weight: number) {
  const w = rect.width / 2, h = rect.height / 2;
  const matrix = plane && weight ? [
    1 + (plane.m11 - 1) * weight, 0, 0, 0,
    plane.m21 * weight, 1 + (plane.m22 - 1) * weight, 0, plane.m24 * weight,
    0, 0, 1, 0, plane.m41 * weight, 0, 0, 1,
  ] : [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  return `translate(${-w}px,${-h}px) matrix3d(${matrix.join(",")}) translate(${w}px,${h}px)`;
}

type Planes = { source?: string; target?: string };

// Sample one continuously differentiable arc. Layout stays fixed at print
// size while the compositor interpolates centre, rotation and depth together.
function flightFrames(from: DOMRect, to: DOMRect, table: DOMRect, cause: Cause, startAngle = 0, endAngle = 0, planes: Planes = {}) {
  const source = planes.source ? new DOMMatrixReadOnly(planes.source) : undefined;
  const target = planes.target ? new DOMMatrixReadOnly(planes.target) : undefined;
  const series = cause === "series", offering = cause === "sacrifice";
  const dx = to.x - from.x + (to.width - from.width) / 2;
  const dy = to.y - from.y + (to.height - from.height) / 2;
  const sign = Math.sign(dx) || 1;
  const width = Math.max(from.width, to.width, series ? 0 : Math.min(table.width * .21, table.height * .156));
  const height = width * 1.396;
  const rise = Math.min(height * (series ? .32 : offering ? .85 : .55),
    Math.max(0, from.y + from.height / 2 + dy / 2 - table.y - height * .5));
  return Array.from({ length: 25 }, (_, i) => {
    const t = i / 24, lift = Math.sin(Math.PI * t);
    const smooth = t * t * (3 - 2 * t);
    const u = offering ? smooth * (.32 + .68 * t) : smooth;
    const turn = Math.min(1, Math.max(0, (t - .08) / .68));
    const yaw = cause === "conceal" ? turn * turn * (3 - 2 * turn) * 180 : lift * (offering ? 29 : 16);
    const pitch = (cause === "death" ? -28 : offering ? 32 : 15) * lift;
    const angle = startAngle + (endAngle - startAngle) * u + sign * lift * (cause === "death" ? -13 : 6);
    const sw = (from.width + (to.width - from.width) * u) * (1 - lift) / width + lift * 1.075;
    const sh = (from.height + (to.height - from.height) * u) * (1 - lift) / height + lift * 1.075;
    const x = from.x + from.width / 2 + dx * u - table.x;
    const y = from.y + from.height / 2 + dy * u - table.y - rise * lift;
    const edge = Math.abs(2 * t - 1);
    const shape = projection(t < .5 ? source : target, t < .5 ? from : to, edge * edge);
    return { offset: t, transform: `translate3d(${x}px,${y}px,0) ${shape} perspective(${height * 5}px) ` +
      `rotateZ(${angle}deg) rotateX(${pitch}deg) rotateY(${sign * yaw}deg) scale(${sw},${sh}) translate(-50%,-50%)` };
  });
}

function flight(node: HTMLElement, from: DOMRect, to: DOMRect, table: DOMRect, cause: Cause, start = 0, end = 0, planes?: Planes) {
  const width = Math.max(from.width, to.width, Math.min(table.width * .21, table.height * .156));
  Object.assign(node.style, { width: width + "px", height: width * 1.396 + "px" });
  return node.animate(flightFrames(from, to, table, cause, start, end, planes),
    { duration: cause === "sacrifice" ? 740 : publicTransferMs, fill: "both" });
}

function paintFace(node: HTMLElement, src?: string, name?: string) {
  node.style.backgroundImage = src ? "url(" + JSON.stringify(src) + ")" : "";
  node.textContent = src ? "" : name ?? "";
}

function upright(rect: DOMRect, sideways?: boolean) {
  return sideways ? new DOMRect(rect.x + (rect.width - rect.height) / 2,
    rect.y + (rect.height - rect.width) / 2, rect.height, rect.width) : rect;
}

export function playTransfer(layer: DocumentFragment, root: HTMLElement, previous: Previous,
  current: BoardMotion, cue: Transfer, reduced: boolean, prints: PublicPrints, matched?: Matched,
  cause: Cause = "transfer"): Started {
  const { ref, from, to } = cue;
  const source = from.zone === "bf" ? previous.cards.get(ref) : previous.wells.get(from.seat + ":" + from.zone);
  const anchor = to.zone === "bf"
    ? root.querySelector<HTMLElement>(cardAnchor + "[data-card-ref='" + CSS.escape(ref) + "']")
    : seatAnchor(root, to.seat, "[data-zone-well='" + to.zone + "']");
  const rect = anchor?.getBoundingClientRect();
  if (!anchor || !rect?.width || !rect.height) return [];
  const table = root.getBoundingClientRect();
  const travel = !reduced && source && !overlaps(source, rect);
  const node = shell(layer, travel ? styles.flight : styles.pile, cue);
  node.dataset.outcomeSeat = to.seat;
  node.dataset.outcomeFrom = from.zone;
  node.dataset.outcomeTo = to.zone;
  node.dataset.outcomeTravel = String(Boolean(travel));
  if (to.zone !== "bf") node.dataset.outcomePile = to.zone;
  if (!travel) {
    Object.assign(node.style, box(rect, table));
    const animation = node.animate([{ opacity: .9 }, { opacity: reduced ? .9 : 0 }], { duration: 270, fill: "both" });
    return [["transfer:" + ref, { node, animation, anchor, rect, transfer: cue }]];
  }
  node.dataset.printFlight = ref;
  node.dataset.cause = cause;
  if (cause === "death") node.dataset.stateDeath = ref;
  const front = node.ownerDocument.createElement("span");
  node.append(front);
  const card = list(record(record(current.view.state.players)[to.seat])[to.zone]).map(record).find(c => c.id === ref);
  const old = previous.prints.get(ref);
  const prior = old?.src ?? previous.matched?.get(ref)?.src;
  const original = card && !matched?.get(ref)?.pending && !prior ? visibleCardImageUrl(card, "png", current.view, 976) : undefined;
  function refresh(next: PublicPrints, approved?: Matched) {
    paintFace(front, next.get(ref)?.src ?? approved?.get(ref)?.src ?? prior ?? original, String(card?.n ?? ""));
  }
  refresh(prints, matched);
  const sideways = from.zone === "bf" && (old?.tapped || old?.landscape);
  const turned = Boolean(anchor.dataset.sideways);
  const animation = flight(node, upright(source, sideways), upright(rect, turned), table, cause,
    sideways ? (old?.landscape ? 90 : -90) : 0, turned ? (anchor.dataset.landscape ? 90 : -90) : 0,
    { source: previous.planes.get(from.zone === "bf" ? ref : from.seat + ":" + from.zone), target: anchor.dataset.zonePlane });
  // Preserve the existing top print until the new representative lands.
  // Do not retain a card if it has also left the pile in this update.
  const under = (to.zone === "gy" || to.zone === "ex") && anchor.dataset.cardRef === ref
    ? publicFace(previous.motion, to.seat, to.zone) : undefined;
  let backdrop: HTMLElement | undefined;
  if (under && zoneShowsTransferCard(current.view.state.players, to, under.id)) {
    backdrop = node.ownerDocument.createElement("div");
    backdrop.className = styles.pileCard;
    Object.assign(backdrop.style, box(rect, table), { transform: anchor.dataset.zonePlane ?? "none" });
    paintFace(backdrop, previous.prints.get(under.id)?.src, under.n);
    layer.insertBefore(backdrop, node);
  }
  return [["transfer:" + ref, { node, animation, anchor, rect, transfer: cue, refresh,
    valid: under ? motion => zoneShowsTransferCard(motion.view.state.players, to, under.id) : undefined,
    release() { backdrop?.remove(); },
  }]];
}

// Keep both wells mounted and interactive. Only their painted faces and
// counters trail the projection. One moving node bounds even a long exile.
export function exileSeries(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion,
  moves: Transfer[], prints: PublicPrints, matched?: Matched): Effect | undefined {
  const seat = moves[0].to.seat;
  const source = seatAnchor(root, seat, "[data-zone-well='gy']");
  const anchor = seatAnchor(root, seat, "[data-zone-well='ex']");
  const from = previous.wells.get(seat + ":gy") ?? source?.getBoundingClientRect();
  const to = anchor?.getBoundingClientRect();
  if (moves.length < 2 || !source || !anchor || !from?.width || !to?.width || overlaps(from, to)) return;
  const table = root.getBoundingClientRect();
  const player = (m: BoardMotion) => record(record(m.view.state.players)[seat]);
  const count = (m: BoardMotion, zone: "gy" | "ex") => Number(player(m)[zone + "_n"] ?? list(player(m)[zone]).length);
  const grave = count(previous.motion, "gy"), exile = count(previous.motion, "ex");
  const top = publicFace(previous.motion, seat, "ex");
  const visible = (m: BoardMotion) => (!top || zoneShowsTransferCard(m.view.state.players, moves[0].to, String(top.id)))
    && count(m, "gy") === grave - moves.length && count(m, "ex") === exile + moves.length
    && moves.every(move => zoneShowsTransferCard(m.view.state.players, move.to, move.ref));
  const refs = new Set(moves.map(move => move.ref));
  const pile = list(player(previous.motion).gy).map(record).reverse();
  const cards = pile.filter(c => refs.has(String(c.id)));
  const remaining = pile.find(c => !refs.has(String(c.id)) && !c.fd && !c.phased_out && c.n && c.n !== "?");
  const valid = (m: BoardMotion) => visible(m)
    && (!remaining || zoneShowsTransferCard(m.view.state.players, moves[0].from, String(remaining.id)));
  if (!valid(current)) return;
  if (cards.length !== moves.length || cards.some(card => card.fd || card.phased_out || !card.n || card.n === "?")) return;
  const node = root.ownerDocument.createElement("div");
  node.dataset.exileSeries = seat;
  layer.append(node);
  const planes = { source: previous.planes.get(seat + ":gy") ?? source.dataset.zonePlane, target: anchor.dataset.zonePlane };
  function tile(rect: DOMRect, label?: string, plane?: string) {
    const tile = root.ownerDocument.createElement("div");
    tile.className = styles.well;
    if (label) tile.dataset.pileLabel = label;
    Object.assign(tile.style, box(rect, table));
    const face = root.ownerDocument.createElement("span");
    face.className = styles.pileCard;
    if (plane) face.style.transform = plane;
    tile.append(face);
    node.append(tile);
    return tile;
  }
  const left = tile(from, "Grave", planes.source), right = tile(to, "Exile", planes.target), flying = tile(from);
  const width = Math.max(from.width, to.width);
  Object.assign(flying.style, { left: "0", top: "0", width: width + "px", height: width * 1.396 + "px" });
  flying.dataset.outcome = "transfer";
  flying.dataset.outcomeFrom = "gy";
  flying.dataset.outcomeTo = "ex";
  flying.dataset.outcomeTravel = "true";
  function paint(tile: HTMLElement, card?: ReturnType<typeof record>) {
    const ref = String(card?.id);
    const image = card && (previous.prints.get(ref)?.src ?? prints.get(ref)?.src ?? matched?.get(ref)?.src ?? previous.matched?.get(ref)?.src ??
      (!previous.edition && !matched?.get(ref)?.pending ? visibleCardImageUrl(card, "png", current.view, 976) : undefined));
    const face = tile.firstElementChild as HTMLElement;
    paintFace(face, image, card ? String(card.n) : undefined);
    face.style.opacity = card ? "1" : "0";
  }
  const duration = exileStepMs(cards.length);
  const frames = flightFrames(from, to, table, "series", 0, 0, planes);
  const animation = flying.animate(frames, { duration, iterations: cards.length, fill: "both" });
  let index = -1;
  function stage(next: number) {
    index = next;
    paint(right, index ? cards[index - 1] : top);
    right.dataset.pileCount = String(exile + index);
    paint(flying, cards[index]);
    flying.dataset.outcomeRef = String(cards[index].id);
    paint(left, cards[index + 1] ?? remaining);
    left.dataset.pileCount = String(grave - index - 1);
  }
  // Let one timeline govern every contact. A busy browser catches up to
  // the correct faces and totals without adding a frame's delay per card.
  const uncoverGrave = cover(source, node), uncoverExile = cover(anchor, node);
  stage(0);
  const owner = root.ownerDocument.defaultView!;
  function update() {
    const next = Math.min(cards.length - 1, Math.floor(Number(animation.currentTime) / duration));
    if (next !== index && next >= 0) stage(next);
    request = owner.requestAnimationFrame(update);
  }
  let request = owner.requestAnimationFrame(update);
  return { node, animation, anchor, rect: to, valid,
    masks: moves.map(move => move.ref),
    refresh(next, approved) {
      prints = next;
      matched = approved;
      stage(index);
    },
    release() {
      owner.cancelAnimationFrame(request);
      uncoverGrave();
      uncoverExile();
    },
  };
}

export function playReturn(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion,
  cue: Extract<OutcomeCue, { kind: "return" }>, sleeve?: string, matched?: Matched): Started {
  const { ref, seat } = cue;
  const from = cue.from ? previous.wells.get(seat + ":" + cue.from) : previous.cards.get(ref);
  if (!from) return [];
  const own = cue.known && current.view.principal === "pilot:" + seat;
  const slot = own ? root.querySelector<HTMLElement>('[data-fan-entry] [data-fan-face="' + CSS.escape(ref) + '"]') : null;
  const fan = own ? undefined : captureFans(root).get(seat);
  const end = slot?.getBoundingClientRect() ?? fan?.rect
    ?? seatAnchor(root, seat, "[data-meridian-plinth] small")?.getBoundingClientRect();
  if (!end?.width || !end.height) return [];
  const node = shell(layer, styles.flight, cue);
  const front = root.ownerDocument.createElement("span");
  node.append(front);
  node.dataset.outcomeFrom = cue.from ?? "bf";
  node.dataset.outcomeTo = "hand";
  node.dataset.outcomeTravel = "true";
  const old = previous.prints.get(ref);
  const prior = old?.src ?? previous.matched?.get(ref)?.src;
  // The old public face can turn away, but never sample a remote hand.
  // Only the pilot's matching, fully projected card can supply new art.
  const player = record(record(current.view.state.players)[seat]);
  const card = own ? list(player.hand).map(record).find(c => c.id === ref) : undefined;
  const original = card && !prior && !matched?.get(ref)?.pending ? visibleCardImageUrl(card, "png", current.view, 976) : undefined;
  const departure = cue.from === "gy" || cue.from === "ex" ? publicFace(previous.motion, seat, cue.from, ref)
    : !cue.from ? visiblePermanent(previous.motion, ref) : undefined;
  const refresh = (_: PublicPrints, art?: Matched) =>
    paintFace(front, (own ? art?.get(ref)?.src : undefined) ?? prior ?? original, String(card?.n ?? departure?.n ?? ""));
  refresh(previous.prints, matched);
  if (!own) {
    const back = root.ownerDocument.createElement("span");
    back.dataset.returnSleeve = "";
    paintFace(back, fan?.sleeve ?? sleeve ?? meridianCardBackImage());
    if (!prior && !departure) {
      front.style.backgroundImage = back.style.backgroundImage;
    }
    node.append(back);
  }
  const sideways = !cue.from && (old?.tapped || old?.landscape);
  const source = upright(from, sideways);
  const table = root.getBoundingClientRect();
  const target = slot ? dock(slot, end) : { rect: end, angle: 0 };
  const cause = own ? "return" : "conceal";
  const planes = { source: previous.planes.get(cue.from ? seat + ":" + cue.from : ref) };
  const angle = sideways ? (old?.landscape ? 90 : -90) : 0;
  const animation = flight(node, source, target.rect, table, cause, angle, target.angle, planes);
  const track = slot && new MutationObserver(() => {
    if (!slot.isConnected) return;
    const next = dock(slot, end);
    (animation.effect as KeyframeEffect).setKeyframes(flightFrames(source, next.rect, table, cause,
      angle, next.angle, planes));
  });
  if (slot) {
    slot.dataset.dealing = "true";
    track?.observe(slot.closest("[data-fan-entry]")!, { attributes: true, attributeFilter: ["style"] });
  }
  return [["return:" + ref, { node, animation, refresh,
    valid(motion) {
      if (slot && !slot.isConnected) return false;
      if (motion.view === current.view) return true;
      if (!own || !card) return false;
      const live = record(record(motion.view.state.players)[seat]), hand = list(live.hand).map(record);
      return hand.length === live.hand_n && hand.every(c => c.id && c.n && c.n !== "?" && !c.fd)
        && hand.some(c => c.id === ref && c.n === card.n && c.cid === card.cid && c.face === card.face);
    },
    release() {
      track?.disconnect();
      if (slot) delete slot.dataset.dealing;
      front.remove();
    },
  }]];
}
