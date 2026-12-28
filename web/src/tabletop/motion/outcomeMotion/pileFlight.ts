import { visibleCardImageUrl } from "../../../CardSurface";
import { record } from "../../../choices.ts";
import { meridianCardBackImage } from "../../cardBack";
import { animateDraw } from "../drawFlight";
import { captureFans } from "../fanTravel";
import { handDeparture } from "../handDeparture";
import { pileTravelMs } from "../libraryShuffle";
import { recentPublicEvents, type BoardMotion } from "../planCues";
import { bottomArrivalMs, type BottomMove, type OutcomeCue } from "../planOutcomeMotion";
import outcome from "../outcomeMotion.module.css";
import { box, cardAnchor, seatAnchor, shell, type Effect, type Matched, type Previous, type PublicPrints } from "./outcomeDom";
import { changedFaces, pileSides, player, publicFace, visiblePermanent, type Face } from "./pileFaces";
import styles from "./pileFlight.module.css";

type Cue = Extract<OutcomeCue, { kind: "pile" | "mill" | "tuck" | "bottom" }>;
type Started = Array<[string, Effect]>;

type Pose = { rect: DOMRect; angle: number };
const url = (src: string) => "url(" + JSON.stringify(src) + ")";

function artwork(card: Face, motion: BoardMotion, prints: PublicPrints, matched?: Matched) {
  const art = matched?.get(card.id);
  return art?.pending ? undefined : art?.src ?? prints.get(card.id)?.src ?? visibleCardImageUrl(card, "png", motion.view, 976);
}

function element(parent: HTMLElement, css: string) {
  const part = parent.ownerDocument.createElement("div");
  part.className = css;
  if (css === styles.face) part.dataset.pileSide = "face";
  if (css === styles.back) part.dataset.pileSide = "sleeve";
  parent.append(part);
  return part;
}

function paint(front: HTMLElement, card: Face, src?: string) {
  front.textContent = card.n;
  const image = front.ownerDocument.createElement("img");
  image.alt = "";
  image.decoding = "sync";
  image.onerror = () => image.remove();
  const update = (next?: string) => {
    if (!next || next === image.getAttribute("src")) return;
    image.src = next;
    front.append(image);
  };
  update(src);
  return update;
}

// A fixed print lets the compositor move and turn both registered faces
// without forcing a new layout on every frame of a multiple-card discard.
const width = 192, height = width * 1.396;
function movingCard(node: HTMLElement, sleeve: string) {
  const card = element(node, styles.card);
  card.dataset.pileCardMotion = "";
  Object.assign(card.style, { left: "0", top: "0", width: width + "px", height: height + "px" });
  const back = element(card, styles.back);
  back.style.backgroundImage = url(sleeve);
  return { card, back };
}

function frame(table: DOMRect, rect: DOMRect, offset: number, flip: number, angle = 0, pitch = 0): Keyframe {
  const x = rect.left - table.left + (rect.width - width) / 2;
  const y = rect.top - table.top + (rect.height - height) / 2;
  return { offset, transform: "translate3d(" + x + "px," + y + "px,0) perspective(900px) rotateZ(" + angle +
    "deg) rotateX(" + pitch + "deg) rotateY(" + flip + "deg) scale(" + rect.width / width + "," + rect.height / height + ")" };
}

function between(table: DOMRect, a: DOMRect, b: DOMRect, t: number, lift: number, spread = 0) {
  const mix = (x: number, y: number) => x + (y - x) * t;
  const scale = Math.sin(Math.PI * t);
  const width = mix(a.width, b.width) + scale * Math.min(50, table.height * .055);
  const height = mix(a.height, b.height) + scale * Math.min(50, table.height * .055) * 1.396;
  const x = mix(a.x + a.width / 2, b.x + b.width / 2) - width / 2 + spread * scale;
  const y = mix(a.y + a.height / 2, b.y + b.height / 2) - height / 2 + lift * scale;
  const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));
  return new DOMRect(clamp(x, table.left, table.right - width), clamp(y, table.top, table.bottom - height), width, height);
}

function flight(table: DOMRect, pose: Pose, end: DOMRect, startOpen: boolean, endOpen: boolean,
  index: number, total: number, fromHand: boolean) {
  const start = pose.rect;
  const inward = start.y < table.top + table.height * .28 ? 1 : -1;
  const sign = Math.sign(end.x - start.x) || 1;
  const spread = (index - (total - 1) / 2) * Math.min(56, start.width * .61);
  const lift = inward * Math.min(table.height * .17, Math.max(start.height, end.height) * .86);
  const path = Array.from({ length: 17 }, (_, i) => {
    const t = i / 16, u = t * t * (3 - 2 * t);
    const p = Math.max(0, Math.min(1, (t - .18) / .56));
    const flip = p * p * (3 - 2 * p);
    const roll = startOpen === endOpen ? +!startOpen : startOpen ? flip : 1 - flip;
    const air = Math.sin(Math.PI * t);
    const rect = i === 0 ? start : i === 16 ? end : between(table, start, end, u, lift, spread);
    // Clear the lower lip of the fan before crossing the adjacent cards.
    if (fromHand && i > 0 && i < 16) rect.y -= Math.min(rect.y - table.top, air * (1 - t) * start.height * .78);
    return frame(table, rect, t, roll * 180, pose.angle * (1 - u) + sign * air * 9, -8 * air);
  });
  return pileSides(path, startOpen, endOpen);
}

function bottom(node: HTMLElement, root: HTMLElement, previous: Previous, current: BoardMotion,
  cue: BottomMove, anchor: HTMLElement, rect: DOMRect, sleeve: string, prints: PublicPrints, matched?: Matched): Started {
  const { seat, ref, destination } = cue;
  const library = seatAnchor(root, seat, "[data-zone-well=lib]");
  const grave = seatAnchor(root, seat, "[data-zone-well=gy]")?.getBoundingClientRect();
  const source = previous.wells.get(seat + ":lib");
  const face = publicFace(current, seat, destination, ref);
  if (!library || !grave?.width || !source?.width || !face) { node.remove(); return []; }
  const table = root.getBoundingClientRect();
  const roomRight = source.right + source.width <= table.right;
  const sign = (roomRight && grave.x > source.x) || source.left - source.width < table.left ? 1 : -1;
  const extract = (p: number) => new DOMRect(source.x + sign * source.width * p, source.y + p * 4, source.width, source.height);
  const { card, back } = movingCard(node, sleeve);
  const update = paint(element(card, styles.face), face);
  const refresh = (latest: PublicPrints, art?: Matched) => {
    const src = artwork(face, current, latest, art);
    if (src) node.style.backgroundImage = url(src);
    update(src);
  };
  refresh(prints, matched);
  const rise = destination === "bf";
  const contact = rise ? .63 : 1;
  const liftY = source.y < table.top + source.height ? source.height * .72 : -source.height * .72;
  const path = [
    frame(table, source, 0, 180), frame(table, source, .08, 180),
    frame(table, extract(.44), .19, 180), frame(table, extract(1), .32, 180),
  ];
  for (let i = 1; i <= 12; i++) {
    const t = i / 12, u = t * t * (3 - 2 * t), air = Math.sin(t * Math.PI);
    path.push(frame(table, between(table, extract(1), grave, u, liftY),
      .32 + (contact - .32) * t, 180 * (1 - u), sign * 8 * air, -9 * air));
  }
  if (rise) for (let i = 0; i <= 10; i++) {
    const t = i / 10, u = t * t * (3 - 2 * t), air = Math.sin(t * Math.PI);
    path.push(frame(table, between(table, grave, rect, u, -grave.height * .74),
      .69 + .31 * t, 0, -6 * air, -8 * air));
  }
  // The mirrored sleeve is upright on the turned plane. Clip the part
  // still underneath the deck, without narrowing or stretching the card.
  const clip = (p: number, offset: number) => ({ offset, clipPath: sign > 0
    ? "inset(0 0 0 " + p + "%)" : "inset(0 " + p + "% 0 0)" });
  const timing = { duration: bottomArrivalMs, fill: "both" as const };
  const slide = back.animate([clip(100, 0), clip(100, .08), clip(56, .19), clip(0, .32), clip(0, 1)], timing);
  const lift = (duration: number) => library.dispatchEvent(new CustomEvent("np-library-lift",
    { bubbles: true, detail: { seat, duration, sign } }));
  const flat = previous.renderer === "flat" ? library.animate([{ transform: "none" },
    { offset: .25, transform: "translateY(-12px) rotate(" + -sign * 7 + "deg)" },
    { offset: .7, transform: "translateY(-12px) rotate(" + -sign * 7 + "deg)" }, { transform: "none" }], 440) : undefined;
  if (!flat) lift(440);
  const animation = card.animate(pileSides(path, false, true, (.32 + contact) / 2), timing);
  const uncover = !rise && anchor.dataset.cardRef === ref ? cover(anchor, node) : undefined;
  return [["bottom:" + ref, { node, animation, anchor, rect, refresh,
    transfer: { kind: "transfer", ref, from: { seat, zone: "gy" }, to: { seat, zone: destination } },
    release() { uncover?.(); slide.cancel(); flat?.cancel(); if (!flat) lift(0); },
  }]];
}

function search(node: HTMLElement, root: HTMLElement, previous: Previous, current: BoardMotion, seat: string,
  source: DOMRect, count: number, sleeve: string, matched?: Matched): Effect | undefined {
  if (current.view.principal !== "pilot:" + seat || !recentPublicEvents(previous.motion, current).some(event =>
    event.c === "library.search" && event.a === seat && record(event.motion).to === "hand")) return;
  const cards = changedFaces(previous.motion, current, seat, "hand", count, true);
  const plane = seatAnchor(root, seat, "[data-zone-well=lib]")?.dataset.libraryPlane;
  const arrivals = cards.slice(0, 8).flatMap((card, i) => {
    const target = root.querySelector<HTMLElement>('[data-fan-face="' + CSS.escape(card.id) + '"]');
    const end = target?.getBoundingClientRect();
    if (!target || !end?.width || target.dataset.dealing) return [];
    const original = visibleCardImageUrl(card, "png", current.view, 976);
    const art = matched?.get(card.id);
    const draw = animateDraw(root, node, source, end, sleeve, count, {
      ref: card.id, original, node: target, name: card.n, edition: previous.edition,
      cid: typeof card.cid === "string" ? card.cid : undefined, index: Number(card.face ?? 0),
      art: art?.pending ? undefined : art?.src ?? original, open: false, delay: i * 46, plane,
    });
    target.dataset.dealing = "true";
    return [{ draw, target }];
  });
  const last = arrivals.at(-1);
  if (!last) return;
  const valid = (motion: BoardMotion) => {
    const live = changedFaces(previous.motion, motion, seat, "hand", count, true);
    return arrivals.every(({ draw, target }) => {
      const { ref, name, cid, index } = draw.draw;
      const card = live.find(c => c.id === ref);
      return target.isConnected && card?.n === name && card.cid === cid && Number(card.face ?? 0) === index;
    });
  };
  return { node, animation: last.draw.animation, valid,
    refresh(_, art) {
      for (const { draw } of arrivals) {
        const { front, ref } = draw.draw;
        const src = art?.get(ref)?.src;
        if (src && front.getAttribute("src") !== src) {
          front.src = src;
          if (!front.parentElement) draw.front.append(front);
        }
      }
    },
    release() {
      for (const { draw, target } of arrivals) {
        delete target.dataset.dealing;
        draw.animation.cancel();
        draw.dispose();
      }
    },
  };
}

const covered = new WeakMap<HTMLElement, HTMLElement>();
export function cover(anchor: HTMLElement, node: HTMLElement) {
  covered.set(anchor, node);
  anchor.dataset.pileLanding = "";
  return () => {
    if (covered.get(anchor) !== node) return;
    covered.delete(anchor);
    delete anchor.dataset.pileLanding;
  };
}

export function playPile(layer: DocumentFragment, root: HTMLElement, previous: Previous, current: BoardMotion,
  cue: Cue, reduced: boolean, sleeve = meridianCardBackImage(), prints: PublicPrints = new Map(), matched?: Matched): Started {
  const { seat } = cue;
  const from = cue.kind === "mill" || cue.kind === "bottom" ? "lib" : cue.from;
  const to = cue.kind === "mill" ? "gy" : cue.kind === "bottom" ? cue.destination : cue.to;
  const count = cue.kind === "mill" ? Number(player(previous.motion, seat).lib_n) - Number(player(current, seat).lib_n)
    : cue.kind === "bottom" ? 1 : cue.count;
  const anchor = to === "bf" && cue.kind === "bottom"
    ? root.querySelector<HTMLElement>(cardAnchor + '[data-card-ref="' + CSS.escape(cue.ref) + '"]')
    : to === "hand" ? seatAnchor(root, seat, "[data-opponent-hand]") ?? seatAnchor(root, seat, "[data-meridian-plinth] small")
    : seatAnchor(root, seat, "[data-zone-well='" + to + "']");
  const rect = anchor?.getBoundingClientRect();
  if (!anchor || !rect?.width || !(count > 0)) return [];
  const table = root.getBoundingClientRect();
  const source = cue.kind === "tuck" ? previous.cards.get(cue.ref)
    : from === "hand" ? previous.fans.get(seat)?.rect ?? previous.wells.get(seat + ":hand")
    : previous.wells.get(seat + ":" + from);
  const key = [cue.kind, seat, from, to, "ref" in cue ? cue.ref : ""].join(":");
  const node = shell(layer, styles.batch, cue);
  node.dataset.outcomeFrom = from;
  node.dataset.outcomeTo = to;
  node.dataset.outcomeCount = String(count);
  node.dataset.outcomeTravel = "true";
  if (!reduced && cue.kind === "bottom") return bottom(node, root, previous, current, cue, anchor, rect, sleeve, prints, matched);
  if (!reduced && from === "lib" && to === "hand" && source?.width) {
    const deal = search(node, root, previous, current, seat, source, count, sleeve, matched);
    if (deal) return [[key, deal]];
  }
  const own = from === "hand" && !reduced ? changedFaces(previous.motion, current, seat, "hand", count, false) : [];
  const incoming = !reduced && (to === "gy" || to === "ex")
    ? changedFaces(previous.motion, current, seat, to, count, true) : [];
  const outgoing = cue.kind === "tuck" && !reduced ? visiblePermanent(previous.motion, cue.ref) : undefined;
  const end = to === "hand" ? captureFans(root).get(seat)?.rect ?? rect : rect;
  const flights: Animation[] = [];
  const refreshers: NonNullable<Effect["refresh"]>[] = [];
  const total = Math.min(count, own.length ? 24 : 8);
  const masks: string[] = [];
  const visible = new Set(incoming);
  const representative = anchor.dataset.cardRef;
  let uncover: (() => void) | undefined;
  if (!reduced && representative && (incoming.some(card => card.id === representative) || to === "lib")) {
    masks.push(representative);
    if (to === "lib") masks.push("lib:" + seat);
    uncover = cover(anchor, node);
    const pose = { transformOrigin: "0 0", transform: anchor.dataset.zonePlane ?? anchor.dataset.libraryPlane ?? "none" };
    const prior = to === "gy" || to === "ex" ? publicFace(previous.motion, seat, to) : undefined;
    if (prior && (to === "gy" || to === "ex") && publicFace(current, seat, to, prior.id)) {
      visible.add(prior);
      const under = element(node, styles.under);
      Object.assign(under.style, box(rect, table), pose);
      paint(under, prior, artwork(prior, previous.motion, previous.prints, previous.matched));
    } else if (to === "lib" && Number(player(previous.motion, seat).lib_n) > 0) {
      const deck = element(node, styles.under);
      Object.assign(deck.style, box(rect, table), pose, { backgroundImage: url(sleeve) });
    }
  }
  for (let i = 0; i < total && !reduced; i++) {
    // Exile is a set. Fan its public members together and finish with
    // the displayed representative, without assigning a library order.
    const index = to === "ex" ? total - i - 1 : count - total + i;
    const arrival = incoming[index];
    const held = arrival ? own.find(face => face.id === arrival.id) : to === "lib" ? own[index] : undefined;
    const pose = held && handDeparture(root, held.id);
    if (!pose && !source?.width) continue;
    const { card } = movingCard(node, sleeve);
    const face = arrival ?? held ?? outgoing;
    const prior = held ?? outgoing;
    if (face) {
      const src = prior ? pose?.src ?? artwork(prior, previous.motion, previous.prints, previous.matched)
        : artwork(face, current, prints, matched);
      const update = paint(element(card, styles.face), face, src);
      if (arrival) refreshers.push((latest, art) => update(art?.get(face.id)?.src ?? latest.get(face.id)?.src));
    }
    const print = outgoing && previous.prints.get(outgoing.id);
    const initial = pose ?? { rect: source!, angle: print?.landscape ? 90 : print?.tapped ? -90 : 0 };
    if (initial.angle && !pose) {
      const r = initial.rect;
      initial.rect = new DOMRect(r.x + (r.width-r.height)/2, r.y + (r.height-r.width)/2, r.height, r.width);
    }
    const frames = flight(table, initial, end, !!prior, !!arrival, i, total, !!pose);
    const delay = to === "ex" && from === "lib" ? 0 : pileTravelMs(i + 1) - pileTravelMs(1);
    flights.push(card.animate(frames, { duration: pileTravelMs(1), delay, fill: "both" }));
  }
  const animation = flights.at(-1);
  if (!animation) {
    uncover?.();
    node.className = outcome.pile;
    node.dataset.outcomeTravel = "false";
    Object.assign(node.style, box(rect, table));
    return [[key, { node, anchor, rect, animation: node.animate([{ opacity: 1 }, { opacity: reduced ? 1 : 0 }], 290) }]];
  }
  const valid = (motion: BoardMotion) => {
    if (motion.view === current.view) return true;
    if ((to !== "gy" && to !== "ex") || !incoming.length || anchor.dataset.cardRef !== representative) return false;
    for (const face of visible) {
      const live = publicFace(motion, seat, to, face.id);
      if (live?.n !== face.n || live.cid !== face.cid || live.face !== face.face) return false;
    }
    return true;
  };
  return [[key, { node, anchor, rect, animation, masks, valid,
    refresh(latest, art) { for (const refresh of refreshers) refresh(latest, art); },
    release() { uncover?.(); for (const travel of flights) travel.cancel(); },
  }]];
}
