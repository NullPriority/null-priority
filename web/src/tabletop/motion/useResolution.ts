import { useLayoutEffect, useReducer, useRef, useState } from "react";
import { useThree } from "@react-three/fiber";
import { Matrix4, Quaternion, Vector3 } from "three";
import { wipeGroups } from "./wipePaths";
import { attackerBreak, blockerBreak, clashGeometry, publicClashes, type Clash } from "./combatClash";
import { combatContactEnabled } from "../renderingOptions";
import { list, record } from "../../choices";
import { visibleCardImageUrl } from "../../CardSurface";
import type { BoardMotion } from "./planCues";
import { consecutiveMotion, recentPublicEvents } from "./planCues";
import { departureSet } from "./publicDepartures";
import {
  carriesDeparture,
  resolutionPlan,
  faceIn,
  type Sequence,
  type Destination,
  type PublicCard,
  type Target,
} from "./resolutionPlan";
import { type Loadout, styleFor, themes, pacing, contactSpacing, waveDistance, waveReach } from "./effectLibrary";
import { leavingRect } from "./tableau";
import { useSpellPrograms } from "../scene/useSpellPrograms";
import { avatarFaceSocket } from "../scene/SeatAvatar";
import {
  pitch,
  perspectiveDistance,
  rectCenter,
  placementFace,
  screenToWorld,
  unprojectPoint,
  sceneArtworkKey,
  type BoardLayout,
  type Size,
  type CardPlacement,
} from "../scene/boardLayout";
import { useReducedMotionQuery } from "../../reducedMotion";

type Slot = { x: number; y: number; width?: number };
type Prints=ReadonlyMap<string,import("../../MatchArtwork").BoardPrint>;
type State = { matches?:Prints; motion: BoardMotion; layout: BoardLayout; size: Size; slots: Map<string, Slot> };
type Picture = {
  image: CardPlacement;
  previousPile?: CardPlacement;
  pileDepth?: number;
  to?: Destination;
  end: Vector3;
  name: string;
  cid?: unknown;
  face: number;
  width: number;
};
type Mark = Target & {
  pickup?: { source: Vector3; sourceWidth?: number };
  origin?: CardPlacement;
  orientation?: Quaternion;
  poseScale?: Vector3;
  position: Vector3;
  width: number;
  depth: number;
  tapped?: boolean;
  picture?: Picture;
  delay: number;
};
export type Act = {
  plan: Sequence;
  routes: ReturnType<typeof wipeGroups>;
  landed: Set<string>;
  reveal: (key: string) => void;
  clash?: Clash;
  impact: number;
  wave: boolean;
  duration: number;
  deadline: number;
  finish: () => void;
  palette: (typeof themes)[keyof typeof themes];
  hero?: Picture;
  source: Vector3;
  sourceWidth?: number;
  fromPermanent?: boolean;
  focus: Vector3;
  lifeOrigin?: Vector3;
  scale: number;
  marks: Mark[];
  scope: string;
  size: Size;
  nonce: number;
};

// A spell may arrive at the same graveyard as the creatures it removed.
// Never let one flight unmask the other's image or counter.
export function pileFlightKey(act: Act, picture: Picture) {
  return act.routes.byRef.get(picture.to!.ref)?.key ?? picture.to!.ref;
}

// Spend the face budget on actual physical slots. A stack, attachment or
// another page must not crowd out an on-screen departure from another seat.
function scenePlan(old: State, motion: BoardMotion, next: BoardLayout) {
  const visible = new Set<string>();
  // Treat a whole physical stack as one face only if a single receipt
  // puts every member in the same public pile. A partial stack stays put.
  const groups = old.layout.cards.filter(row => row.stack && row.stack.length > 1 &&
    row.card && !row.card.faceDown && !row.zone && !row.relation);
  if (groups.length) for (const event of recentPublicEvents(old.motion, motion)) {
    if (!event.departure_cues) continue;
    const moved = new Map(departureSet(event,motion.view.state.players).map(item=>[item.ref,item.seat]));
    for (const row of groups) {
      const seat = moved.get(row.card!.id);
      if (seat && row.stack!.every(member=>!member.faceDown && moved.get(member.id) === seat)) visible.add(row.card!.id);
    }
  }
  for (const layout of [old.layout, next]) {
    for (const row of layout.cards) {
      if (row.zone || row.relation?.placement === "under" || !row.card || row.card.faceDown) continue;
      if (!row.stack || row.stack.length <= 1) visible.add(row.card.id);
    }
  }
  return resolutionPlan(old.motion, motion, visible);
}

function sameModel(image: Picture, board: BoardMotion) {
  if(!image.to) return list(board.view.state.stack).map(record).some(row=>
    (row.kind==="spell"||row.kind==="spell_copy")&&!row.fd&&!row.phased_out&&row.n===image.name&&
      row.cid===image.cid&&Number(row.face??0)===image.face);
  const current = faceIn(board.view, image.to);
  return current && current.n === image.name && current.cid === image.cid && Number(current.face ?? 0) === image.face;
}
function authorised(a: Act, board: BoardMotion, layout: BoardLayout, size: Size) {
  if (
    a.scope !== board.scope ||
    size.width !== a.size.width ||
    size.height !== a.size.height ||
    (a.hero && !sameModel(a.hero, board)) ||
    (a.plan.emitter && !faceIn(board.view, a.plan.emitter)) ||
    (a.lifeOrigin && a.plan.lifeSource?.kind === "permanent" && !layout.cards.some(row =>
      !row.zone && !row.card?.faceDown && row.card?.id === a.plan.lifeSource?.ref))
  )
    return false;
  return a.marks.every((m) =>
    m.picture
      ? sameModel(m.picture, board)
      : m.kind === "seat"
        ? layout.seats.some((x) => x.seat.id === m.seat) || Boolean((m.amount || m.loss) && record(record(board.view.state.players)[m.seat]).in===0)
        : m.effect === "destroy" || layout.cards.some((x) => !x.zone && !x.card?.faceDown &&
          (x.card?.id === m.ref || x.stack?.some(c => !c.faceDown && c.id === m.ref))),
  );
}
const none: Act[] = [];
export function useResolution(motion: BoardMotion | undefined, layout: BoardLayout, size: Size, setting: Loadout, readyForLighting=true, matches?:Prints, contacts=true) {
  const gl = useThree((state) => state.gl),
    camera = useThree((state) => state.camera),
    invalidate = useThree((state) => state.invalidate);
  const canvas = gl.domElement,
    owner = canvas.ownerDocument.defaultView!;
  const media = useReducedMotionQuery(owner);
  const previous = useRef<State | undefined>(undefined);
  const [acts, set] = useState<Act[]>(none);
  const [, refresh] = useReducer((n: number) => n + 1, 0);
  // Keep transforms only for the actual painted slot. A previous incarnation
  // of a reused reference cannot lend its pose to another visible card.
  const poses = useRef(new WeakMap<CardPlacement, Matrix4>()).current;
  useLayoutEffect(() => {
    const stop = () => {
      previous.current = undefined;
      set(none);
      invalidate();
    };
    const cancel = () => {
      // A click to pass or resolve the next object must not cancel the shot
      // already in flight. Private and stale models still fail authorised().
      set(playing => playing.some(a => !a.hero && !a.fromPermanent)
        ? playing.filter(a => a.hero || a.fromPermanent) : playing);
      invalidate();
    };
    const field = canvas.closest('[data-testid="meridian-field"]');
    media.addEventListener("change", stop);
    owner.document.addEventListener("visibilitychange", stop);
    owner.addEventListener("resize", stop);
    field?.addEventListener("pointerdown", cancel, true);
    field?.addEventListener("keydown", cancel, true);
    return () => {
      media.removeEventListener("change", stop);
      owner.document.removeEventListener("visibilitychange", stop);
      owner.removeEventListener("resize", stop);
      field?.removeEventListener("pointerdown", cancel, true);
      field?.removeEventListener("keydown", cancel, true);
    };
  }, [canvas, media, owner, invalidate]);
  useLayoutEffect(() => {
    const old = previous.current,
      now = owner.performance.now();
    if (!motion || owner.document.hidden || media.matches) {
      previous.current = undefined;
      set(none);
      return;
    }
    if (old?.motion.view === motion.view && old.layout === layout && old.matches===matches) return;
    const slots = new Map<string, Slot>(),
      bounds = canvas.getBoundingClientRect();
    const root = canvas.closest("[data-meridian-frame]");
    const stack = root?.querySelector("[data-meridian-activity-slot] .stack-items");
    const clip = stack?.getBoundingClientRect();
    if (stack && clip)
      for (const node of stack.querySelectorAll<HTMLElement>("[data-stack-ref]:not([aria-hidden=true])")) {
        const r = (node.querySelector("[data-stack-spell-anchor]") ?? node).getBoundingClientRect();
        if (r.bottom < clip.top || r.top > clip.bottom) continue;
        if (r.width && r.height)
          slots.set(node.dataset.stackRef!, {
            x: Math.min(size.width * 0.994, r.left - bounds.left),
            y: Math.max(size.height * 0.125, Math.min(size.height * 0.87, r.y - bounds.top + r.height * 0.5)),
          });
      }
    // Take the settled (untransformed) tableau footprint, including when
    // the response window closes before the lift has finished.
    for (const node of root?.querySelectorAll<HTMLElement>("[data-tableau-ref]") ?? []) {
      if (node.offsetWidth && node.offsetHeight) slots.set(node.dataset.tableauRef!, {
        x: node.offsetLeft + node.offsetWidth / 2,
        y: node.offsetTop + node.offsetHeight / 2,
        width: node.offsetWidth,
      });
    }
    previous.current = { motion, layout, size, slots, matches };
    if (old?.motion.view === motion.view) return;
    if (
      !old ||
      !consecutiveMotion(old.motion, motion) ||
      (motion.view.receivedAt != null && now - motion.view.receivedAt > 1500) ||
      size.width !== old.size.width ||
      size.height !== old.size.height
    ) {
      set(none);
      return;
    }
    const choices = scenePlan(old, motion, layout);
    if (!choices.length) return;
    const place = (x: number, y: number, h: number) =>
      new Vector3(
        ...screenToWorld(camera.type === "PerspectiveCamera" ? unprojectPoint({ x, y }, size, h) : { x, y }, size, h),
      );
    const scale = Math.min(size.height * 0.21, size.width * 0.147);
    const rowAt = (ref: string, world: BoardLayout, includeSlot = false) =>
      world.cards.find(
        (row) =>
          !row.zone &&
          row.relation?.placement !== "under" &&
          !row.card?.faceDown &&
          (includeSlot || !row.stack || row.stack.length <= 1) &&
          (row.card?.id === ref || (includeSlot && row.stack?.some(card => !card.faceDown && card.id === ref))),
      );
    function picture(card: PublicCard | undefined, to: Destination | undefined, priorRef?:string): Picture | undefined {
      if (!card || !to || !motion) return;
      const destination = layout.cards.find((row) => row.seat === to.seat && row.zone === to.zone);
      if (!destination) return;
      const previousPrint=priorRef?old?.matches?.get(priorRef):undefined;
      const previousPile = old?.layout.cards.find(row => row.seat === to.seat && row.zone === to.zone);
      const destinationPrint = matches?.get(to.ref);
      const custom = destinationPrint ?? previousPrint;
      // A pending print can still resolve with its already public title.
      // Never request substitute art while the seat's approval is pending.
      const print = custom?.pending ? undefined : custom?.src ?? visibleCardImageUrl(card, "png", motion.view, 976);
      const image = {
        ...destination,
        card: {
          id: to.ref,
          art: print,
          artKey: custom && !custom.pending ? "approved:"+custom.asset : undefined,
          fallbackArt: custom ? undefined : visibleCardImageUrl(card, "normal", motion.view),
          name: String(card.n),
          tapped: false,
        },
      };
      return {
        image,
        previousPile,
        to,
        name: String(card.n),
        cid: card.cid,
        face: Number(card.face ?? 0),
        pileDepth: destination.card?.id === to.ref ? destination.height / Math.cos(pitch) : undefined,
        end: new Vector3(...screenToWorld(rectCenter(destination), size, placementFace(destination) + .15)),
        width: destination.width,
      };
    }
    const pairs = contacts && combatContactEnabled ? publicClashes(old.motion, motion) : [];
    const field = canvas.closest<HTMLElement>("#meridian-battlefield");
    // A counter and its target leave two different visible tableau slots.
    const pickup = (ref: string) => {
      const rect = field && leavingRect(field, motion, ref);
      const slot = rect?.width ? { x: rect.left - bounds.left + rect.width / 2,
        y: rect.top - bounds.top + rect.height / 2, width: rect.width } : old.slots.get(ref);
      const source = place(slot?.x ?? size.width * 0.965, slot?.y ?? size.height * 0.44, slot?.width ? scale * .6 : 10);
      const sourceWidth = slot?.width && slot.width * (camera.type === "PerspectiveCamera"
        ? 1 - (source.y * Math.cos(pitch) + source.z * Math.sin(pitch)) / perspectiveDistance(size.height) : 1);
      return { slot, source, sourceWidth };
    };
    const batch: Act[] = [];
    const resolvedEntries = new Set(recentPublicEvents(old.motion, motion).flatMap(event => {
      const receipt = record(event.motion), entries = record(event.entry_cues);
      if (event.c !== "stack.resolve" || receipt.v !== 1 || receipt.kind !== "stack" ||
          typeof receipt.ref !== "string" || entries.v !== 1 || list(entries.cards).length > 64) return [];
      return list(entries.cards).map(record).some(({ ref, seat }) => typeof ref === "string" &&
        typeof seat === "string" && rowAt(ref, layout, true)?.seat === seat) ? [receipt.ref] : [];
    }));
    for (const plan of choices) {
      let hero = picture(plan.source, plan.to, plan.sourceRef);
      const { slot, source, sourceWidth } = pickup(plan.sourceRef);
      const near = layout.seats.find((s) => s.seat.id === plan.seat)?.local;
      const marks: Mark[] = [];
      const wide = plan.family === "sweep" || plan.family === "banish" || plan.family === "blast";
      // Keep a spell that brings permanents into play on the side of its
      // destination pile. Its retreat stays outside the arriving card row.
      const side = hero && plan.family === "resolve" && resolvedEntries.has(plan.sourceRef)
        ? rectCenter(hero.image) : undefined;
      const heroScale = side ? scale * .64 : scale;
      const focus = side ? place(
        Math.max(size.width * .115, Math.min(size.width * .885, side.x)),
        size.height * (side.y > size.height / 2 ? .27 : .64),
        heroScale * .68,
      ) : place(
        size.width * (plan.family === "counter" && plan.targets.length ? 0.666 : slot?.width && slot.x>size.width*.59 ? 0.47 : 0.535),
        size.height * (wide ? 0.49 : near ? 0.55 : 0.44),
        scale * 0.68,
      );
      if(plan.copy&&plan.source){
        const row=layout.cards.find(c=>c.seat===plan.seat&&c.zone==="gy");
        const copyPrint = old.matches?.get(plan.sourceRef);
        const print = copyPrint?.pending ? undefined : copyPrint?.src ?? visibleCardImageUrl(plan.source,"png",motion.view,976);
        if(row&&print){
          const name=String(plan.source.n);
          hero={image:{...row,card:{id:plan.sourceRef,name,art:print,tapped:false}},end:focus,
            width:scale*.22,name,cid:plan.source.cid,face:Number(plan.source.face??0)};
        }
      }
      const emitterSlot = plan.emitter?.zone === "bf" ? rowAt(plan.emitter.ref, layout, true)
        : plan.emitter && layout.cards.find(row => row.zone === plan.emitter!.zone && row.seat === plan.emitter!.seat);
      if (emitterSlot) {
        focus.set(...screenToWorld(rectCenter(emitterSlot), size, placementFace(emitterSlot) + 9));
      }
      const pair = plan.combat && pairs.find(p => plan.targets.some(t =>
        t.to?.zone === "gy" && (t.ref === p.attacker || t.ref === p.blocker)));
      const clash = pair ? clashGeometry(pair, old.layout, size) : undefined;
      const opponents = plan.family === "pulse" || plan.family === "drain";
      const controller = layout.seats.find(s => s.seat.id === plan.seat);
      if (plan.family === "pulse" && controller) focus.set(...avatarFaceSocket(controller, size));
      const emitter = plan.lifeSource?.kind === "permanent" && rowAt(plan.lifeSource.ref, layout, true);
      const lifeOrigin = emitter ? new Vector3(...screenToWorld(rectCenter(emitter), size, placementFace(emitter) + 4))
        : plan.lifeSource?.kind === "spell" && hero ? focus : undefined;
      const impact = plan.family === "pulse" ? pacing.pulse : plan.family === "drain" || plan.family === "restore"
        ? hero ? pacing.impact : lifeOrigin ? pacing.drain : 142 :
        clash ? (plan.targets.some(t => t.ref === clash.blocker && t.to) ? blockerBreak : attackerBreak) : wide ? (hero || emitterSlot ? pacing.sweepStart : 82) : hero ? pacing.impact : emitterSlot ? pacing.abilityImpact : 142;
      for (const target of plan.targets) {
        if (target.kind === "card" && target.to && !carriesDeparture(plan, target)) continue;
        const seat = layout.seats.find((s) => s.seat.id === target.seat && !s.seat.retiring) ??
          ((target.amount || target.loss) && target.kind==="seat" ? old.layout.seats.find(s=>s.seat.id===target.seat) : undefined);
        if (!seat) continue;
        const priorRow = rowAt(target.ref, old.layout, !!target.to || !!target.amount);
        const liveRow = rowAt(target.ref, layout, !!target.amount);
        const row = target.to ? priorRow : (liveRow ?? priorRow);
        const dest = picture(target.card, target.to,target.ref);
        const life = target.kind === "seat" && (target.effect === "drain" || target.effect === "restore");
        const total = life && field?.querySelector<HTMLElement>(
          '[data-meridian-plinth][data-player-ref="' + CSS.escape(target.seat) + '"] strong',
        )?.getBoundingClientRect();
        const position = total && total.width && total.height
          ? place(total.x + total.width / 2 - bounds.x, total.y + total.height / 2 - bounds.y, 12)
          : target.kind === "seat"
            ? new Vector3(...avatarFaceSocket(seat, size))
            : target.kind === "stack"
              ? place(size.width * 0.405, size.height * 0.455, scale * 0.56)
              : row
                ? new Vector3(...screenToWorld(rectCenter(row), size, placementFace(row)))
                : undefined;
        if (!position) continue;
        const origin = target.kind === "card" && dest ? priorRow : undefined;
        const pose = origin && poses.get(origin);
        const orientation = pose ? new Quaternion() : undefined;
        const poseScale = pose ? new Vector3() : undefined;
        if (pose && orientation && poseScale) pose.decompose(position, orientation, poseScale);
        const tapped = Boolean(row?.card?.tapped || row?.card?.landscape);
        const width =
          target.kind === "stack" ? scale * 0.94 : row ? (tapped ? row.height / Math.cos(pitch) : row.width) : seat.avatar.width;
        const radius = waveDistance(plan.family, position.x - focus.x, position.z - focus.z);
        const reach = waveReach(size);
        const delay = opponents || life ? 0 : clash ? (target.ref === clash.attacker ? attackerBreak - impact : 0) : wide
          ? Math.round(Math.min(1, radius / reach) * pacing.propagation)
          : marks.length * (emitterSlot ? contactSpacing(plan.targets.length) : pacing.spacing);
        marks.push({
          ...target,
          pickup: target.kind === "stack" ? pickup(target.ref) : undefined,
          origin,
          orientation,
          poseScale,
          position,
          width,
          tapped,
          depth: row ? (tapped ? row.width : row.height / Math.cos(pitch)) : width * 1.4,
          picture: dest,
          delay,
        });
      }
      if (!hero && !marks.length) continue;
      const routes = wipeGroups(plan.combat ? [] : marks, impact);
      const landed = new Set<string>();
      batch.push({
        plan,
        routes,
        landed,
        reveal: key => {
          if (landed.has(key)) return;
          landed.add(key);
          refresh();
        },
        clash,
        impact,
        wave: wide,
        scope: motion.scope,
        size,
        hero,
        marks,
        source,
        sourceWidth,
        fromPermanent: Boolean(emitterSlot),
        scale: heroScale,
        focus,
        lifeOrigin,
        nonce: motion.view.viewRevision,
        palette: themes[styleFor(plan.family, setting)],
        duration: Math.max(hero ? pacing.settled : 0, impact + 733 + Math.max(0, ...marks.map((m) => m.delay)),
          ...routes.groups.map(g => g.land + 130)),
        deadline: now + 6500,
        finish: () => set((playing) => playing.filter((a) => a.plan !== plan)),
      });
    }
    set((current) => {
      const used = new Set(batch.flatMap((b) => b.marks.map((m) => m.ref)));
      const keep = current.filter(
        (row) =>
          row.deadline > now && authorised(row, motion, layout, size) &&
          !row.marks.some((m) => used.has(m.ref) && (m.kind !== "seat" || !row.plan.emitter)),
      );
      if (!batch.length && keep.length === current.length) return current;
      return [...batch, ...keep].slice(0, 3);
    });
  }, [motion, layout, size, canvas, camera, owner, media, setting, matches, contacts, poses]);
  useLayoutEffect(() => {
    if (!acts.length) return;
    // Cleanup still runs after a lost rendering surface or a suspended tab.
    const timer = owner.setTimeout(
      () => set((c) => c.filter((item) => item.deadline > owner.performance.now())),
      Math.max(0, Math.min(...acts.map((a) => a.deadline)) - owner.performance.now()) + 1,
    );
    invalidate();
    return () => owner.clearTimeout(timer);
  }, [acts, invalidate, owner]);
  const valid =
    motion && !media.matches && !owner.document.hidden
      ? acts.filter((a) => authorised(a, motion, layout, size))
      : none;
  const additional = valid.flatMap((a) =>
    [a.hero, ...a.marks.map((m) => m.picture)].flatMap((p) => (p?.image ? [p.image] : [])),
  );
  const heldPiles = new Map<string, CardPlacement | undefined>();
  for (const act of valid) {
    for (const p of [act.hero, ...act.marks.map(m => m.picture)]) {
      if (!p?.to || p.pileDepth === undefined || act.landed.has(pileFlightKey(act, p))) continue;
      const prior = p.previousPile;
      const priorFace = prior?.card;
      const confirmed = priorFace && motion && faceIn(motion.view, { ...p.to, ref: priorFace.id });
      const held = confirmed && confirmed.n === priorFace?.name && !priorFace?.faceDown && !priorFace?.artKey
        ? prior : undefined;
      heldPiles.set(p.to.ref, held);
      if (held) additional.push(held);
    }
  }
  const keys = new Set(layout.cards.map((c) => sceneArtworkKey(c.card)));
  // Retain a loaded print across the commit that removed it. Only a
  // still-visible, matching destination can borrow the old texture.
  const old = previous.current;
  // Warm just the top two public spell faces while there is still a real
  // response window. Never request images of hidden or face-down objects.
  if (motion && !media.matches && !owner.document.hidden) {
    for (const entry of list(motion.view.state.stack).slice(0, 2)) {
      const card = record(entry);
      if (
        (card.kind !== "spell" && card.kind !== "spell_copy") ||
        typeof card.n !== "string" ||
        card.n === "?" ||
        card.fd ||
        typeof card.id !== "string"
      )
        continue;
      const anchor = layout.cards.find((row) => row.seat === card.ctl && row.zone === "gy");
      const custom=matches?.get(card.id);
      if (custom?.pending) continue;
      const art = custom?.src??visibleCardImageUrl(card, "png", motion.view, 976);
      if (anchor && art)
        additional.push({
          ...anchor,
          card: { id: card.id, name: card.n, art, artKey: custom ? "approved:"+custom.asset : undefined, fallbackArt: custom ? undefined : visibleCardImageUrl(card, "normal", motion.view) },
        });
    }
  }
  if (
    old &&
    motion &&
    old.motion.view !== motion.view &&
    !media.matches &&
    !owner.document.hidden &&
    consecutiveMotion(old.motion, motion)
  ) {
    for (const plan of scenePlan(old, motion, layout)) {
      for (const mark of plan.targets) {
        if (!mark.to || !mark.card) continue;
        const slot = old.layout.cards.find(
          (c) => !c.zone && c.card?.id === mark.ref && !c.card.faceDown && !c.card.artKey,
        );
        if (slot) additional.push(slot);
      }
    }
  }
  useSpellPrograms(Boolean(motion && readyForLighting));
  const extras = additional
    .filter((c) => {
      const key = sceneArtworkKey(c.card);
      if (!key || keys.has(key)) return false;
      keys.add(key);
      return true;
    })
    .slice(0, pacing.maxFaces + 2);
  return { acts: valid, extras, poses, heldPiles };
}
