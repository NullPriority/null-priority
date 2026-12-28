import { useLayoutEffect, useRef } from "react";
import { consecutiveMotion, departedRef, recentPublicEvents, type BoardMotion } from "./planCues";
import { bottomArrivalMs, publicTransferMs, departureNotice, planOutcomeCues, zoneShowsTransferCard, type OutcomeCue } from "./planOutcomeMotion";
import { captureFans } from "./fanTravel";
import { planZoneCues } from "./planZoneMotion";
import { resolutionPlan } from "./resolutionPlan";
import { meridianCardBackImage } from "../cardBack";
import { list, record } from "../../choices";
import { visibleCardImageUrl } from "../../CardSurface";
import styles from "./outcomeMotion.module.css";
import { prefersReducedMotion, reducedMotionQuery } from "../../reducedMotion";
import {
  anchored, box, cardAnchor, cardsInView, discard, overlaps, releaseArrival,
  resetGeometry, seatAnchor, shell, transferNames, unoccupiedSource, valueLabels,
  wellsInView, type Effect, type Previous, type PublicPrints, type Transfer,
} from "./outcomeMotion/outcomeDom.ts";

// Keep both wells mounted and interactive. Only their painted faces and
// counters trail the projection. One moving node bounds even a long exile.
function exileSeries(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion,
  moves: Transfer[], prints: PublicPrints): Effect | undefined {
  const seat = moves[0].to.seat;
  const source = seatAnchor(root, seat, "[data-zone-well='gy']");
  const anchor = seatAnchor(root, seat, "[data-zone-well='ex']");
  const from = source?.getBoundingClientRect(), to = anchor?.getBoundingClientRect();
  if (!source || !anchor || !from?.width || !to?.width || overlaps(from, to)) return;
  const table = root.getBoundingClientRect();
  const player = (m: BoardMotion) => record(record(m.view.state.players)[seat]);
  const count = (m: BoardMotion, zone: "gy" | "ex") => Number(player(m)[zone + "_n"] ?? list(player(m)[zone]).length);
  const grave = count(previous.motion, "gy"), exile = count(previous.motion, "ex");
  const top = list(player(previous.motion).ex).map(record).find(card => !card.fd && card.n && card.n !== "?");
  const valid = (m: BoardMotion) => (!top || zoneShowsTransferCard(m.view.state.players, moves[0].to, String(top.id)))
    && count(m, "gy") === grave - moves.length && count(m, "ex") === exile + moves.length
    && moves.every(move => zoneShowsTransferCard(m.view.state.players, move.to, move.ref));
  if (!valid(current)) return;
  const refs = new Set(moves.map(move => move.ref));
  const cards = list(player(previous.motion).gy).map(record).reverse().filter(c => refs.has(String(c.id)));
  if (cards.length !== moves.length || cards.some(card => card.fd || card.phased_out || !card.n || card.n === "?")) return;
  const node = root.ownerDocument.createElement("div");
  node.dataset.exileSeries = seat;
  layer.append(node);
  function tile(rect: DOMRect, zone?: string) {
    const card = root.ownerDocument.createElement("div");
    card.className = styles.pileCard;
    if (zone) card.dataset.pileLabel = zone;
    Object.assign(card.style, box(rect, table));
    node.append(card);
    return card;
  }
  const left = tile(from, "Grave"), right = tile(to, "Exile"), flying = tile(from);
  flying.dataset.outcome = "transfer";
  flying.dataset.outcomeFrom = "gy";
  flying.dataset.outcomeTo = "ex";
  flying.dataset.outcomeTravel = "true";
  function paint(tile: HTMLElement, card?: ReturnType<typeof record>) {
    const ref = String(card?.id);
    const image = card && (previous.prints.get(ref)?.src ?? prints.get(ref)?.src ??
      (!previous.edition ? visibleCardImageUrl(card, "png", current.view, 976) : undefined));
    tile.style.backgroundImage = image ? "url(" + JSON.stringify(image) + ")" : "";
    tile.textContent = !image && card ? String(card.n) : "";
  }
  const x = to.left - from.left, y = to.top - from.top;
  const arc = y * .48 - from.height * .24;
  const scale = to.width / from.width + "," + to.height / from.height;
  let index = 0;
  function advance() {
    // Lift the top card first. The destination keeps its prior face until
    // the first contact, and never starts counting from an empty pile.
    paint(right, index ? cards[index - 1] : top);
    right.dataset.pileCount = String(exile + index);
    if (index === cards.length) return;
    paint(flying, cards[index]);
    flying.dataset.outcomeRef = String(cards[index].id);
    index++;
    paint(left, cards[index]);
    left.dataset.pileCount = String(grave - index);
    return flying.animate([
      { transform: "translate(0,0)" },
      { transform: `translate(${x * .48}px,${arc}px) rotate(${Math.sign(x) * 7}deg) scale(1.13)`, offset: .48 },
      { transform: `translate(${x}px,${y}px) scale(${scale})` },
    ], { duration: Math.max(42, Math.min(170, 2200 / cards.length)), easing: "ease-in-out", fill: "both" });
  }
  return { node, animation: advance()!, anchor, rect: to, advance, valid };
}

function flyAcrossZones(node: HTMLElement, from: DOMRect, to: DOMRect, table: DOMRect) {
  const width = Math.min(table.width * .26, Math.max(from.width, to.width, table.height * .15));
  const height = width * 1.396;
  const cx = (from.left + to.left + (from.width + to.width) / 2) / 2;
  const cy = (from.top + to.top + (from.height + to.height) / 2) / 2;
  const mid = new DOMRect(Math.max(table.left, Math.min(table.right - width, cx - width / 2)),
    Math.max(table.top, Math.min(table.bottom - height, cy - height * .96)), width, height);
  const roll = Math.sign(to.left - from.left) * 6;
  return node.animate([
    { ...box(from, table), transform: "rotate(0deg)", easing: "cubic-bezier(.22,.58,.48,1)" },
    { ...box(mid, table), transform: "rotate(" + roll + "deg)", offset: .46, easing: "cubic-bezier(.4,0,.6,1)" },
    { ...box(to, table), transform: "rotate(0deg)" },
  ], { duration: publicTransferMs, fill: "both" });
}

function playTransfer(layer: DocumentFragment, root: HTMLElement, table: DOMRect, previous: Previous,
  cue: Transfer, reduced: boolean, prints: PublicPrints): Array<[string, Effect]> {
  const from = cue.from.zone === "bf" ? previous.cards.get(cue.ref)
    : previous.wells.get(cue.from.seat + ":" + cue.from.zone);
  const anchor = cue.to.zone === "bf"
    ? root.querySelector<HTMLElement>(cardAnchor + "[data-card-ref='" + CSS.escape(cue.ref) + "']")
    : seatAnchor(root, cue.to.seat, "[data-zone-well='" + cue.to.zone + "']");
  const rect = anchor?.getBoundingClientRect();
  if (!anchor || !rect?.width || !rect.height) return [];

  // A pile proxy is meaningful for a buried card, without showing another print.
  const travel = !reduced && from && !overlaps(from, rect);
  const src = prints.get(cue.ref)?.src || previous.prints.get(cue.ref)?.src;
  const node = shell(layer, travel ? (src ? styles.bottomCard : styles.transfer) : styles.pile, cue);
  if (travel && src) {
    node.style.backgroundImage = "url(" + JSON.stringify(src) + ")";
    node.dataset.printFlight = cue.ref;
  }
  node.dataset.outcomeFrom = cue.from.zone;
  node.dataset.outcomeTo = cue.to.zone;
  node.dataset.outcomeTravel = travel ? "true" : "false";
  const end = box(rect, table);
  const animation = travel
    ? flyAcrossZones(node, from!, rect, table)
    : node.animate([{ ...end, opacity: .9 }, { ...end, opacity: reduced ? .9 : 0 }],
      { duration: 270, fill: "both" });
  return [["transfer:" + cue.ref, { node, animation, anchor, rect, transfer: cue }]];
}

// Hidden endpoints travel under sleeves. The public wells retain their
// projected order, and a large batch costs at most four simultaneous backs.
function playPile(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion,
  cue: Extract<OutcomeCue, { kind: "pile" | "mill" | "tuck" }>, reduced: boolean, sleeve?: string): Array<[string, Effect]> {
  const { seat } = cue;
  const from = cue.kind === "mill" ? "lib" : cue.from, to = cue.kind === "mill" ? "gy" : cue.to;
  const library = (motion: BoardMotion) => Number(record(record(motion.view.state.players)[seat]).lib_n);
  const count = cue.kind === "mill" ? library(previous.motion) - library(current) : cue.count;
  const anchor = to === "hand" ? seatAnchor(root, seat, "[data-opponent-hand]") ?? seatAnchor(root, seat, "[data-meridian-plinth] small")
    : seatAnchor(root, seat, "[data-zone-well='" + to + "']");
  const rect = anchor?.getBoundingClientRect();
  if (!anchor || !rect?.width) return [];
  const table = root.getBoundingClientRect();
  const local = current.view.principal === "pilot:" + seat;
  const hand = (box?: DOMRect) => {
    const width = Math.min(104, table.height * .11);
    if (local && root.querySelector("[data-fan-face]")) {
      return new DOMRect(table.left + (table.width - width) / 2, table.bottom - width, width, width * 1.396);
    }
    return box && new DOMRect(box.left + (box.width - width * .5) / 2, box.top, width * .5, width * .698);
  };
  const old = cue.kind === "tuck" ? previous.cards.get(cue.ref) : previous.wells.get(seat + ":" + from) ??
    seatAnchor(root, seat, "[data-zone-well='" + from + "']")?.getBoundingClientRect();
  const origin = from === "hand" ? hand(old) : old, end = to === "hand" ? hand(rect)! : rect;
  // Neighbouring piles may overlap by several pixels in a compact dock.
  const travel = !reduced && origin?.width && Math.hypot(origin.x - end.x, origin.y - end.y) > 3;
  const key = [cue.kind, seat, from, to, cue.kind === "tuck" ? cue.ref : ""].join(":");
  const node = shell(layer, travel ? "" : styles.pile, cue);
  node.dataset.outcomeFrom = from;
  node.dataset.outcomeTo = to;
  node.dataset.outcomeTravel = String(Boolean(travel));
  node.dataset.outcomeCount = String(count);
  if (!travel || !origin) {
    Object.assign(node.style, box(rect, table));
    const animation = node.animate([{ opacity: 1 }, { opacity: reduced ? 1 : 0 }], { duration: 290, fill: "both" });
    return [[key, { node, animation, anchor, rect }]];
  }
  const total = Math.min(4, count);
  const dx = end.left + end.width / 2 - origin.left - origin.width / 2;
  const dy = end.top + end.height / 2 - origin.top - origin.height / 2;
  const sign = Math.sign(dx) || 1;
  const animations = Array.from({ length: total }, (_, i) => {
    const back = root.ownerDocument.createElement("div");
    back.className = styles.bottomCard;
    Object.assign(back.style, box(origin, table));
    back.style.backgroundImage = "url(" + JSON.stringify(sleeve ?? meridianCardBackImage()) + ")";
    node.append(back);
    const lift = (origin.top - table.top > origin.height ? -1 : 1) * (origin.height * .38 + 6 * i);
    return back.animate([
      { transform: "translate(0,0) rotate(0deg)", opacity: 0 },
      { opacity: 1, offset: .09 },
      { transform: `translate(${dx * .5}px,${dy * .5 + lift}px) rotate(${sign * (8 + i * 3)}deg) scale(1.17)`, offset: .48 },
      { opacity: 1, offset: .86 },
      { transform: `translate(${dx}px,${dy}px) rotate(0deg) scale(${end.width / origin.width},${end.height / origin.height})`, opacity: 0 },
    ], { delay: i * 85, duration: 470, easing: "ease-in-out", fill: "both" });
  });
  return [[key, { node, animation: animations[total - 1], anchor, rect,
    release: () => animations.forEach(animation => animation.cancel()) }]];
}

function play(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion, cue: OutcomeCue, reduced: boolean,
  occupied: readonly DOMRect[], prints: PublicPrints, sleeves: ReadonlyMap<string, { image: string }>): Array<[string, Effect]> {
  const origin = root.getBoundingClientRect();
  if (cue.kind === "bottom") {
    const lib = previous.wells.get(cue.seat + ":lib");
    const grave = seatAnchor(root, cue.seat, "[data-zone-well='gy']")?.getBoundingClientRect();
    const anchor = cue.destination === "gy" ? seatAnchor(root, cue.seat, "[data-zone-well='gy']")
      : root.querySelector<HTMLElement>(cardAnchor + "[data-card-ref='" + CSS.escape(cue.ref) + "']");
    const rect = anchor?.getBoundingClientRect();
    if (!lib || !grave?.width || !anchor || !rect?.width) return [];
    const base = box(lib, origin), via = box(grave, origin), end = box(rect, origin);
    const node = shell(layer, styles.bottomCard, cue);
    node.dataset.outcomeTo = cue.destination;
    const transfer: Transfer = { kind:"transfer", ref:cue.ref, from:{seat:cue.seat, zone:"gy"},
      to:{seat:cue.seat,zone:cue.destination} };
    const effects: Array<[string, Effect]> = [];
    const back = sleeves.get(cue.seat)?.image;
    const image = prints.get(cue.ref)?.src ?? back;
    if (image) node.style.backgroundImage = "url(" + JSON.stringify(image) + ")";
    if (cue.destination === "bf" && !reduced) anchor.dataset.bottomArrival = cue.ref;
    if (!reduced) {
      const deck = shell(layer, styles.bottomDeck, cue);
      if (back) deck.style.backgroundImage = "url(" + JSON.stringify(back) + ")";
      Object.assign(deck.style, base);
      const animation = deck.animate([{transform:"translateY(0)",opacity:1}, {transform:"translateY(-18%) rotate(-4deg)",offset:.28},
        {transform:"translateY(-18%) rotate(-4deg)",offset:.67,opacity:1}, {transform:"translateY(0)",opacity:1}],
        { duration:420, easing:"ease-in-out", fill:"both" });
      effects.push(["lift:" + cue.ref, {node:deck, animation}]);
    }
    const path = [
      {...base, offset:0, opacity:0, transform:"scaleX(.12)"},
      {...base, offset:.09, opacity:1, transform:"translateX(24%) scaleX(.25)"},
      {...via, offset:.43, opacity:1, transform:"translateY(-14%) rotate(4deg) scale(1.08)"},
      {...via, offset:.51, opacity:1, transform:"none"},
      {...via, offset:.65, opacity:1, transform:"none"},
      {...end, offset:.92, opacity:1, transform:"translateY(-6%) scale(1.05)"},
      {...end, offset:1, opacity:0, transform:"none"},
    ];
    const animation = node.animate(reduced ? [{...end,opacity:.7},{...end,opacity:0}] : path,
      { duration: reduced ? 220 : bottomArrivalMs, fill:"both" });
    effects.push(["bottom:" + cue.ref, {node,animation,anchor,rect,transfer}]);
    return effects;
  }
  if (cue.kind === "values") {
    const commander = cue.commander && seatAnchor(root, cue.seat, "[data-commander-id='" + CSS.escape(cue.commander) + "']");
    const anchor = cue.ref ? root.querySelector<HTMLElement>(cardAnchor + "[data-card-ref='" + CSS.escape(cue.ref) + "']")
      : commander || seatAnchor(root, cue.seat, "[data-meridian-plinth] strong");
    const rect = anchor?.getBoundingClientRect();
    if (!anchor || !rect?.width || !rect.height) return [];
    const node = shell(layer, styles.values, cue);
    node.style.left = Math.max(4, Math.min(origin.width - 4, rect.left - origin.left + rect.width / 2)) + "px";
    node.style.top = Math.max(2, rect.top - origin.top) + "px";
    if (cue.commander) node.dataset.outcomeCommander = cue.commander;
    if (cue.damage) node.dataset.outcomeDamage = String(cue.damage);
    for (const part of valueLabels(cue)) {
      const line = layer.ownerDocument.createElement("span");
      line.textContent = part.text;
      if (part.kind) line.dataset.lifeChange = part.kind;
      node.append(line);
    }
    const animation = node.animate(reduced || cue.damage ? [{ opacity: 1 }, { opacity: 1 }]
      : [{ opacity: .88 }, { opacity: 1, offset: .7 }, { opacity: 0, transform: "translateY(-7px)" }],
    { duration: 450, fill: "both" });
    return [["values:" + (cue.ref ?? cue.seat + ":" + (cue.commander ?? "player")), { node, animation, anchor, rect }]];
  }
  if (cue.kind === "transfer") return playTransfer(layer, root, origin, previous, cue, reduced, prints);
  if (cue.kind === "mill" || cue.kind === "pile" || cue.kind === "tuck") return playPile(layer, root, previous, current, cue, reduced, sleeves.get(cue.seat)?.image);

  const priorRect = previous.cards.get(cue.ref);
  if (!priorRect) return [];
  if (cue.kind === "return") {
    if (reduced) return [];
    const local = previous.motion.view.principal === "pilot:" + cue.seat;
    const face = local && cue.known && root.querySelector<HTMLElement>('[data-fan-face="' + CSS.escape(cue.ref) + '"]');
    const fan = !local && captureFans(root).get(cue.seat);
    const end = (face && face.getBoundingClientRect()) || (fan && fan.rect) ||
      seatAnchor(root, cue.seat, "[data-meridian-plinth] small")?.getBoundingClientRect();
    if (!end?.width) return [];
    const node = shell(layer, styles.bottomCard, cue);
    // Never choose a remote hand slot. A concealed destination travels
    // under the owner's sleeve, without carrying the old face into hand.
    const src = (cue.known && previous.prints.get(cue.ref)?.src) || sleeves.get(cue.seat)?.image || meridianCardBackImage();
    node.style.backgroundImage = "url(" + JSON.stringify(src) + ")";
    const width = Math.max(priorRect.width, Math.min(138, origin.height * .16));
    const mid = new DOMRect((priorRect.x + end.x) / 2, Math.max(origin.y, (priorRect.y + end.y) / 2 - width * .54),
      width, width * 1.396);
    const animation = node.animate([
      { ...box(priorRect, origin), transform: "none", easing: "ease-out" },
      { ...box(mid, origin), transform: "rotate(-6deg)", offset: .38, easing: "ease-in-out" },
      { ...box(end, origin), transform: "none" },
    ], { duration: 485, fill: "both" });
    if (face) face.dataset.dealing = "true";
    return [["return:" + cue.ref, { node, animation, release() { if (face) delete face.dataset.dealing; } }]];
  }
  if (cue.kind === "leave" && !cue.stateDeath && cue.seat && cue.pile && !reduced) {
    const move: Transfer = { kind: "transfer", ref: cue.ref, from: { zone: "bf", seat: cue.seat },
      to: { zone: cue.pile, seat: cue.seat } };
    return playTransfer(layer, root, origin, previous, move, reduced, prints);
  }
  if (cue.kind === "leave" && cue.stateDeath && !reduced) {
    const target = cue.seat && cue.pile ? seatAnchor(root, cue.seat, "[data-zone-well='gy']") : null;
    const end = target?.getBoundingClientRect();
    const death = shell(layer, styles.death, cue);
    death.dataset.stateDeath = cue.ref;
    const src = previous.prints.get(cue.ref)?.src;
    if (src && end) death.style.backgroundImage = "url(" + JSON.stringify(src) + ")";
    Object.assign(death.style, box(priorRect, origin));
    const dx = end ? end.left + end.width/2 - priorRect.left - priorRect.width/2 : 0;
    const dy = end ? end.top + end.height/2 - priorRect.top - priorRect.height/2 : 0;
    const finish = end ? Math.min(end.width/priorRect.width, end.height/priorRect.height, .81) : .08;
    if (end) death.dataset.outcomePile = "gy";
    const animation = death.animate([
      {transform:"translate(0,0) rotate(0deg) scale(1)", opacity:1, filter:"brightness(1)", offset:0},
      {transform:"translate(0,-5%) rotate(-2deg) scale(1.05)", filter:"saturate(.45) brightness(1.3)", offset:.19},
      {transform:"translate(0,1%) rotate(3deg) scale(.89)", filter:"grayscale(1) brightness(.64)", offset:.39},
      {transform:"translate("+dx*.53+"px,"+(dy*.53-priorRect.height*.37)+"px) rotate("+Math.sign(dx)*13+"deg) scale(.68)",
        opacity:.92, offset:.71},
      {transform:"translate("+dx+"px,"+dy+"px) rotate(0deg) scale("+finish+")", opacity:0, filter:"grayscale(1) brightness(.45)",offset:1},
    ],{duration:end ? 670 : 420,fill:"both",easing:"ease-in-out"});
    const transfer: Transfer | undefined = cue.seat && cue.pile ? {kind:"transfer",ref:cue.ref,
      from:{seat:cue.seat,zone:"bf"},to:{seat:cue.seat,zone:cue.pile}} : undefined;
    return [["death:" + cue.ref, { node:death, animation, transfer, anchor:target ?? undefined, rect:end }]];
  }
  const from = unoccupiedSource(priorRect, origin, occupied);
  const result: Array<[string, Effect]> = [];
  if (cue.kind === "destroy" && from) {
    const node = shell(layer, styles.fracture, cue);
    Object.assign(node.style, box(from, origin));
    const animation = node.animate(reduced ? [{ opacity: 1 }, { opacity: 1 }]
      : [{ opacity: 1, scale: 1 }, { opacity: .82, scale: 1.07, offset: .44 }, { opacity: 0, scale: 1.18 }],
    { duration: reduced ? 330 : 120, fill: "both" });
    result.push(["destroy:" + cue.ref, { node, animation }]);
  }
  if (cue.pile && cue.seat) {
    const anchor = seatAnchor(root, cue.seat, "[data-zone-well='" + cue.pile + "']");
    const rect = anchor?.getBoundingClientRect();
    if (anchor && rect?.width && rect.height) {
      const node = shell(layer, reduced || !from ? styles.pile : styles.transfer, cue);
      node.dataset.outcomePile = cue.pile;
      const end = box(rect, origin);
      const animation = reduced || !from
        ? node.animate([{ ...end, opacity: .9 }, { ...end, opacity: reduced ? .9 : 0 }],
          { duration: 270, fill: "both" })
        : node.animate([
          { ...box(from, origin), opacity: 0 },
          { opacity: .95, offset: .2 },
          { ...end, opacity: .12 },
        ], { delay: cue.kind === "destroy" ? 110 : 0, duration: 200, fill: "both", easing: "ease-out" });
      result.push(["transfer:" + cue.ref, { node, animation, anchor, rect }]);
    }
  }
  return result;
}

export function OutcomeMotionLayer({ motion, renderer, layout, motionEnabled, prints, edition, sleeves, onZoneFlights }: {
  onZoneFlights: (refs: ReadonlySet<string>) => void;
  sleeves: ReadonlyMap<string, { image: string }>; prints: PublicPrints; edition: string;
  motion?: BoardMotion; renderer: "scene" | "flat"; layout: object; motionEnabled: boolean;
}) {
  const layerRef = useRef<HTMLDivElement>(null);
  const announcement = useRef<HTMLSpanElement>(null);
  const prior = useRef<Previous>(undefined);
  const effects = useRef(new Map<string, Effect>());
  const flying = useRef(new Set<string>());

  useLayoutEffect(() => {
    const layer = layerRef.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!root || !owner) return;
    function clear() {
      resetGeometry(prior.current, effects.current);
      prior.current = undefined;
      if (announcement.current) announcement.current.textContent = "";
    }
    let width = root.clientWidth, height = root.clientHeight;
    const resize = new ResizeObserver(() => {
      if (root.clientWidth === width && root.clientHeight === height) return;
      width = root.clientWidth; height = root.clientHeight;
      resetGeometry(prior.current, effects.current);
    });
    const reduced = reducedMotionQuery(owner);
    resize.observe(root);
    owner.document.addEventListener("visibilitychange", clear);
    // A new projection can arrive after matchMedia starts reporting reduced
    // motion but before its change listener runs. Keep that announcement
    // and the previous public totals for calculating the next delta.
    function onPreferenceChange() {
      resetGeometry(prior.current, effects.current);
      if (motionEnabled && !reduced.matches && announcement.current) announcement.current.textContent = "";
    }
    reduced.addEventListener("change", onPreferenceChange);
    return () => {
      resize.disconnect();
      owner.document.removeEventListener("visibilitychange", clear);
      reduced.removeEventListener("change", onPreferenceChange);
      clear();
    };
  }, [motionEnabled]);

  useLayoutEffect(() => {
    const layer = layerRef.current;
    const root = layer?.parentElement;
    const owner = layer?.ownerDocument.defaultView;
    if (!layer || !root || !owner) return;
    const previous = prior.current;
    if (previous && previous.renderer !== renderer) resetGeometry(previous, effects.current);
    const advanced = Boolean(motion && previous && previous.motion.view !== motion.view);
    if (!motion || !previous || advanced || previous.layout !== layout || previous.motion.scope !== motion.scope) {
      prior.current = motion ? { motion, layout, renderer, prints, edition, cards: cardsInView(root), wells: wellsInView(root) } : undefined;
    } else {
      previous.prints = prints;
      previous.edition = edition;
    }
    if (!motion || !previous || previous.edition !== edition || previous.motion.scope !== motion.scope || owner.document.visibilityState !== "visible"
      || (advanced && !consecutiveMotion(previous.motion, motion))) {
      for (const effect of effects.current.values()) discard(effect);
      effects.current.clear();
      if (announcement.current) announcement.current.textContent = "";
      return;
    }
    // An approved print can arrive while the card is still travelling.
    // Stack it over the sleeve only for the same public destination.
    for (const effect of effects.current.values()) {
      const ref = effect.transfer?.ref;
      if (!ref || !(effect.node.dataset.outcome === "bottom" || effect.node.dataset.printFlight)) continue;
      const src = prints.get(ref)?.src;
      if (src && zoneShowsTransferCard(motion.view.state.players, effect.transfer!.to, ref)) {
        effect.node.style.backgroundImage = "url(" + JSON.stringify(src) + ")";
      }
    }
    const departures = new Set(advanced ? recentPublicEvents(previous.motion, motion).map(departedRef) : []);
    if (advanced || previous.layout !== layout) for (const [key, effect] of effects.current) {
      const departed = effect.node.dataset.outcome === "values" && effect.node.dataset.outcomeRef
        && departures.has(effect.node.dataset.outcomeRef);
      const transfer = effect.transfer;
      if (advanced && effect.node.dataset.outcome === "return") {
        discard(effect);
        effects.current.delete(key);
        continue;
      }
      const revoked = (transfer && !zoneShowsTransferCard(motion.view.state.players, transfer.to, transfer.ref))
        || (effect.valid && !effect.valid(motion));
      if (!departed && !revoked && anchored(effect)) continue;
      discard(effect);
      effects.current.delete(key);
    }
    if (!advanced || (motion.view.receivedAt !== undefined && owner.performance.now() - motion.view.receivedAt > 400)) return;

    const reduced = !motionEnabled || prefersReducedMotion(owner);
    const notices: string[] = [];
    let rendered = 0;
    const cues = planOutcomeCues(previous.motion, motion);
    // Exact owner draws already travel face-up in ZoneMotionLayer. An
    // opponent's public draw, or a batch without individual draw receipts,
    // only warrants sleeves moving toward the aggregate hand position.
    if (!reduced && motion.view.events.some(event => event.c === "card.draw")) {
      const own = motion.view.principal.startsWith("pilot:") ? motion.view.principal.slice(6) : "";
      for (const draw of planZoneCues(previous.motion, motion, own)) {
        if (draw.kind === "draw" && !draw.refs.length) {
          cues.push({ kind: "pile", seat: draw.seat, from: "lib", to: "hand", count: draw.count });
        }
      }
    }
    const aggregate = departureNotice(cues);
    if (reduced) for (const cue of cues) if (cue.kind === "return") notices.push("Card returned to Seat " + cue.seat + "’s hand.");
    const occupied = cues.some(cue => cue.kind === "destroy" || cue.kind === "leave")
      ? [...root.querySelectorAll("[data-scene-key]")].map(node => node.getBoundingClientRect()) : [];
    // Measure every destination against the same layout. Attaching one
    // effect at a time forces another style and layout pass for the next
    // graveyard, which can stall the first frame of a board wipe.
    const batch = layer.ownerDocument.createDocumentFragment();
    // A physical wave already carries every public departing face. A second
    // HTML transfer would reach the destination well before the wave did.
    const carried = renderer === "scene" && !reduced && occupied.length
      ? new Set(resolutionPlan(previous.motion, motion)
        .filter(plan => plan.combat || ["blast", "sweep", "banish", "exile"].includes(plan.family))
        .flatMap(plan => plan.targets.filter(t => t.kind === "card" && t.to).map(t => t.ref)))
      : undefined;
    const exiles = new Map<string, Transfer[]>();
    for (const cue of cues) if (cue.kind === "transfer" && cue.from.zone === "gy" && cue.to.zone === "ex"
      && cue.from.seat === cue.to.seat) {
      const group = exiles.get(cue.to.seat) ?? [];
      group.push(cue);
      exiles.set(cue.to.seat, group);
    }
    for (const cue of cues) {
      if (rendered >= 12) break;
      if ((cue.kind === "destroy" || cue.kind === "leave") && carried?.has(cue.ref)) continue;
      const group = cue.kind === "transfer" && exiles.get(cue.to.seat);
      let started: Array<[string, Effect]>;
      if (group && cue.kind === "transfer" && group.includes(cue)) {
        if (group[0] !== cue) continue;
        const series = !reduced && exileSeries(batch, root, previous, motion, group, prints);
        started = series ? [["exile:" + group[0].to.seat, series]] : playTransfer(batch, root, root.getBoundingClientRect(), previous, group[0], reduced, prints);
      } else started = play(batch, root, previous, motion, cue, reduced, occupied, prints, sleeves);
      for (const [key, effect] of started) {
        const old = effects.current.get(key);
        if (old) discard(old);
        if (effects.current.size >= 16 && !old) {
          discard(effect);
          continue;
        }
        if (!reduced && effect.transfer && (effect.node.dataset.outcome === "bottom" || effect.node.dataset.printFlight)) {
          const ref = effect.transfer.ref;
          const target = effect.anchor;
          if (effect.transfer.to.zone === "bf" && target) target.dataset.bottomArrival = ref;
          flying.current.add(ref);
          onZoneFlights(new Set(flying.current));
          effect.release = () => {
            flying.current.delete(ref);
            onZoneFlights(new Set(flying.current));
          };
        }
        effects.current.set(key, effect);
        const finish = () => {
          if (effects.current.get(key) === effect) {
            const next = effect.advance?.();
            if (next) {
              effect.animation.cancel();
              effect.animation = next;
              next.onfinish = finish;
              return;
            }
            releaseArrival(effect);
            effects.current.delete(key);
          }
          effect.node.remove();
        };
        effect.animation.onfinish = finish;
      }
      if (!started.length) continue;
      rendered++;
      if (reduced) {
        if (cue.kind === "values") notices.push(valueLabels(cue).slice(0, 2).map(part => part.text).join(", "));
        else if (cue.kind === "leave" && cue.stateDeath) notices.push("Creature died.");
        else if (cue.kind === "destroy") notices.push("Permanent destroyed.");
        else if (cue.kind === "bottom") notices.push(cue.destination === "bf"
          ? "Bottom card moved to the graveyard, then the battlefield." : "Bottom card moved to the graveyard.");
        else if (cue.kind === "mill") notices.push("Cards milled.");
        else if (cue.kind === "pile" || cue.kind === "tuck") notices.push(cue.count + (cue.count === 1 ? " card" : " cards") + " moved to " + transferNames[cue.to] + ".");
        else if (cue.kind === "transfer") notices.push("Card moved to " + transferNames[cue.to.zone] + ".");
      }
    }
    if (batch.hasChildNodes()) layer.append(batch);
    if (aggregate && announcement.current) {
      announcement.current.textContent = aggregate;
    } else if (reduced && announcement.current && notices.length) {
      announcement.current.textContent = notices.length === 1 ? notices[0] : notices.slice(0, 2).join(". ");
    }
  }, [motion, renderer, layout, motionEnabled, prints, edition, onZoneFlights]);

  return <>
    <div ref={layerRef} className={styles.layer} aria-hidden="true" />
    <span ref={announcement} className={styles.announcement} role="status" />
  </>;
}
