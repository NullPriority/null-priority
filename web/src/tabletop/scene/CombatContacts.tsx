import { useLayoutEffect, useRef, type RefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { Vector3, type Group, type Texture } from "three";
import type { CombatCue } from "../motion/planCues";
import {
  cardContactEdge,
  contactArrival,
  contactLength,
  contactRecoil,
  lateContactLimit,
  strikeTransform,
  type ContactPoint,
  type ContactTiming,
} from "../motion/contactPose";
import {
  pitch,
  placementFace,
  rectCenter,
  screenToWorld,
  type BoardLayout,
  type CardPlacement,
  type Size,
} from "./boardLayout";
import { avatarFaceSocket, type AvatarPose } from "./SeatAvatar";
import { ContactSparks } from "./ContactSparks";
import { reducedMotionQuery } from "../../reducedMotion";

type Flight = {
  cue: CombatCue;
  key: string;
  source: string;
  art: Texture;
  from: ContactPoint;
  target: ContactPoint;
  rest: Group;
  width: number;
  length: number;
  tapped: boolean;
  wait: number;
  speed: number;
  time: number;
  touched: boolean;
  arrived: () => void;
  anchor: HTMLElement;
  readout?: HTMLElement | null;
};
type Rig = { avatars: Map<string, AvatarPose>; cards: Map<string, Group> };
type Scene = { layout: BoardLayout; size: Size; artFor: (row: CardPlacement) => Texture | undefined };
export type CombatContactDriver = {
  launch: (cue: CombatCue, timing: ContactTiming, arrived: () => void) => boolean;
  cancel: (key: string) => void;
};
function object(layout: BoardLayout, ref: string) {
  return layout.cards.find(
    (r) => !r.zone && !r.relation && r.card?.id === ref && !r.card?.faceDown && (r.stack?.length ?? 0) < 2,
  );
}
function center(row: CardPlacement, size: Size) {
  return screenToWorld(rectCenter(row), size, placementFace(row));
}
function point({ layout, size }: Scene, endpoint: CombatCue["recipient"], from: ContactPoint) {
  if (endpoint.kind === "seat") {
    const seat = layout.seats.find((s) => s.seat.id === endpoint.ref && !s.seat.retiring);
    return seat ? avatarFaceSocket(seat, size) : undefined;
  }
  const row = object(layout, endpoint.ref);
  // Placements already contain the projected width of a sideways card.
  return row
    ? cardContactEdge(from, center(row, size), row.width / 2, row.height / Math.cos(pitch) / 2)
    : undefined;
}
function compatible(a: ContactPoint, b: ContactPoint) {
  return a.every((n, i) => Math.abs(n - b[i]) < 1.5);
}
function reset(node: Group) {
  node.position.set(0, 0, 0);
  node.rotation.set(0, 0, 0);
  node.scale.setScalar(1);
}
export function useCombatContacts({
  layout,
  size,
  artFor,
  rig,
  driver,
}: Scene & {
  rig: Rig;
  driver?: RefObject<CombatContactDriver | null>;
}) {
  const invalidate = useThree((s) => s.invalidate);
  const canvas = useThree((s) => s.gl.domElement);
  const world = useRef<Scene>({ layout, size, artFor });
  const running = useRef(new Map<string, Flight>());
  const last = useRef(0);
  const counter = useRef(0);
  const posed = useRef(new Set<Group>());
  const covered = useRef(new Set<HTMLElement>());
  const tucked = useRef(new Set<HTMLElement>());
  const labels = useRef<{ element: HTMLElement; x: number; z: number; width: number; length: number }[]>([]);

  function settleFrame() {
    for (const node of posed.current) reset(node);
    posed.current.clear();
    for (const label of covered.current) label.removeAttribute("data-contact-under");
    covered.current.clear();
    for (const el of tucked.current) el.removeAttribute("data-card-near");
    tucked.current.clear();
  }
  function conceal(el: HTMLElement) {
    if (covered.current.has(el)) return;
    el.setAttribute("data-contact-under", "");
    covered.current.add(el);
  }
  const owner = canvas.ownerDocument.defaultView!;
  const field = () => canvas.closest<HTMLElement>("[data-testid=meridian-field]");
  useLayoutEffect(() => {
    world.current = { layout, size, artFor };
  }, [layout, size, artFor]);
  useLayoutEffect(() => {
    if (!driver) return;
    const tracks = running.current;
    const doc = canvas.ownerDocument,
      media = reducedMotionQuery(owner);
    const stop = () => {
      tracks.clear();
      settleFrame();
      labels.current = [];
      last.current = 0;
      delete canvas.dataset.cardStrike;
      canvas.dispatchEvent(new CustomEvent("meridian-strike-reset"));
      invalidate();
    };
    const input = (e: Event) => {
      const element = e.target;
      if (!(element instanceof Element) || !tracks.size) return;
      let source = element.closest("[data-card-ref]")?.getAttribute("data-card-ref");
      if (!source && element === canvas && e instanceof PointerEvent) {
        // WebGL owns pointer picking. Its stationary HTML counterpart
        // remains the keyboard and geometry reference during the rush.
        for (const active of tracks.values()) {
          const box = active.anchor.getBoundingClientRect();
          if (e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom) {
            source = active.source;
            break;
          }
        }
      }
      if (!source) return;
      for (const [key, item] of tracks)
        if (item.source === source || item.cue.recipient.ref === source) {
          if (!item.touched) item.arrived();
          tracks.delete(key);
        }
      if (!tracks.size) stop();
      else invalidate();
    };
    const root = field();
    doc.addEventListener("visibilitychange", stop);
    media.addEventListener("change", stop);
    owner.addEventListener("resize", stop);
    root?.addEventListener("pointerdown", input, true);
    root?.addEventListener("keydown", input, true);
    driver.current = {
      launch(cue, timing, arrived) {
        if (doc.hidden || media.matches || tracks.size >= 12 || tracks.has(cue.key) || cue.source?.kind !== "card")
          return false;
        const model = world.current;
        const source = cue.source.ref;
        const row = object(model.layout, source),
          attacker = rig.cards.get(source);
        const art = row && model.artFor(row);
        if (!row || !art || !attacker) return false;
        const from = center(row, model.size),
          target = point(model, cue.recipient, from);
        const receiver =
          cue.recipient.kind === "seat" ? rig.avatars.get(cue.recipient.ref) : rig.cards.get(cue.recipient.ref);
        if (!target || !receiver || receiver === attacker) return false;
        const tapped = Boolean(row.card?.tapped);
        const width = (tapped ? row.height / Math.cos(pitch) : row.width) - 3;
        const length = (tapped ? row.width : row.height / Math.cos(pitch)) - 3;
        if (Math.hypot(from[0] - target[0], from[2] - target[2]) < length * 0.55) return false;
        const anchor = root?.querySelector<HTMLElement>(
          '[data-scene-key][data-card-ref="' + CSS.escape(source) + '"]:not([data-zone-well])',
        );
        if (!anchor) return false;
        let wait = timing.stagger;
        for (const other of tracks.values()) {
          if (other.source !== source) continue;
          if (other.cue.step >= cue.step || other.cue.event >= cue.event) return false;
          wait = Math.max(wait, other.wait + (contactLength - other.time) / other.speed + 34);
        }
        if (!tracks.size) {
          last.current = owner.performance.now();
          labels.current = model.layout.cards.flatMap((well) => {
            if (!well.zone) return [];
            const element = root?.querySelector<HTMLElement>('[data-scene-key="' + CSS.escape(well.key) + '"]');
            const [x, , z] = center(well, model.size);
            return element ? [{ element, x, z, width: well.width, length: well.height / Math.cos(pitch) }] : [];
          });
        }
        const readout =
          cue.recipient.kind === "seat"
            ? root?.querySelector<HTMLElement>(
                '[data-meridian-plinth][data-player-ref="' + CSS.escape(cue.recipient.ref) + '"]',
              )
            : undefined;
        tracks.set(cue.key, {
          cue,
          key: cue.key,
          source,
          art,
          from,
          target,
          readout,
          rest: attacker,
          width,
          length,
          tapped,
          wait,
          speed: timing.speed,
          time: 0,
          touched: false,
          arrived,
          anchor,
        });
        invalidate();
        return true;
      },
      cancel(key) {
        if (!tracks.delete(key)) return;
        if (!tracks.size) stop();
        else invalidate();
      },
    };
    return () => {
      driver.current = null;
      stop();
      doc.removeEventListener("visibilitychange", stop);
      media.removeEventListener("change", stop);
      owner.removeEventListener("resize", stop);
      root?.removeEventListener("pointerdown", input, true);
      root?.removeEventListener("keydown", input, true);
    };
  }, [driver, rig, invalidate, owner, canvas]);
  useFrame(() => {
    settleFrame();
    const tracks = running.current;
    if (!tracks.size) return;
    const model = world.current;
    const now = owner.performance.now();
    const elapsed = now - last.current;
    last.current = now;
    const dt = Math.min(64, Math.max(0, elapsed));
    const moving = new Set<string>();
    let stage = "";
    for (const item of tracks.values()) {
      const { source, cue, rest, art, anchor } = item;
      const row = object(model.layout, source);
      // A pass through attackers and damage can arrive in one update.
      // The R3F layout may still be untapped at launch. Rebase only the
      // same visible slab during windup, then let its parent finish tapping.
      if (row && !item.tapped && row.card?.tapped && item.time < 105 &&
          rig.cards.get(source) === rest && model.artFor(row) === art) {
        item.tapped = true;
        item.from = center(row, model.size);
        item.width = row.height / Math.cos(pitch) - 3;
        item.length = row.width - 3;
        item.target = point(model, cue.recipient, item.from) ?? item.target;
        item.time = 0;
      }
      const { from, target, width, length, tapped } = item;
      const current = point(model, cue.recipient, from);
      const receiver =
        cue.recipient.kind === "seat" ? rig.avatars.get(cue.recipient.ref) : rig.cards.get(cue.recipient.ref);
      if (
        !row ||
        !current ||
        elapsed > lateContactLimit ||
        !compatible(target, current) ||
        !compatible(from, center(row, model.size)) ||
        rig.cards.get(source) !== rest ||
        !receiver ||
        model.artFor(row) !== art ||
        !anchor.isConnected ||
        Boolean(row.card?.tapped) !== tapped
      ) {
        if (!item.touched) item.arrived();
        tracks.delete(item.key);
        continue;
      }
      if (!item.time && tapped && canvas.dataset.turning && rest.parent &&
          (Math.abs(rest.parent.rotation.y) > .001 || rest.parent.position.lengthSq() > .01)) continue;
      const waiting = item.wait;
      item.wait = Math.max(0, waiting - dt);
      if (item.wait > 0) continue;
      item.time += Math.max(0, dt - waiting) * item.speed;
      if (item.time >= contactLength) {
        tracks.delete(item.key);
        continue;
      }
      if (moving.has(source)) continue;
      moving.add(source);
      // Ensure a real frame at contact even if a slow frame crossed it.
      const impact = !item.touched && item.time >= contactArrival;
      const age = impact ? contactArrival : item.time;
      const pose = strikeTransform(from, target, width, length, tapped, age);
      const [x, y, z] = pose.point;
      rest.position.set(x - from[0], y - from[1], z - from[2]);
      rest.rotation.set(0, pose.yaw, pose.bank);
      rest.scale.set(pose.compression, 1, pose.compression);
      posed.current.add(rest);
      conceal(anchor);
      for (const well of labels.current) {
        if (
          Math.abs(well.x - x) < well.width * 0.5 + length * 0.49 &&
          Math.abs(well.z - z) < well.length * 0.5 + length * 0.49
        )
          conceal(well.element);
      }
      if (
        item.readout &&
        from[2] > target[2] &&
        Math.abs(z - target[2]) < length * 1.24 &&
        Math.abs(x - target[0]) < length * 0.95
      ) {
        tucked.current.add(item.readout);
        item.readout.setAttribute("data-card-near", "");
      }
      if (impact) {
        item.touched = true;
        item.arrived();
        const seat = cue.recipient.kind === "seat" ? cue.recipient.ref : undefined;
        const angle = Math.atan2(target[2] - from[2], target[0] - from[0]);
        const id = ++counter.current;
        if (seat) {
          canvas.dispatchEvent(
            new CustomEvent("meridian-card-contact", {
              detail: {
                id,
                seat,
                step: cue.step,
                source,
                speed: item.speed,
                direction: Math.sign(Math.cos(angle)),
                contact: target,
              },
            }),
          );
        }
        // Sample the actual printed tip, including parent transforms. This
        // also lets the renderer check alignment after the tap animation.
        const tip = rest.localToWorld(
          new Vector3(tapped ? -length / 2 : 0, placementFace(row), tapped ? 0 : -length / 2),
        );
        const error = Math.hypot(tip.x - target[0], tip.y - target[1], tip.z - target[2]);
        canvas.dispatchEvent(
          new CustomEvent("meridian-impact-sparks", {
            detail: {
              key: cue.key,
              point: target,
              angle,
              width,
              id,
              seat,
              error,
              ref: cue.recipient.ref,
              source,
              step: cue.step,
            },
          }),
        );
      }
      const force = contactRecoil(age);
      if (force && !("head" in receiver) && !moving.has(cue.recipient.ref)) {
        receiver.position.y = -3.8 * force;
        receiver.rotation.x = ((5.1 * Math.PI) / 180) * force;
        posed.current.add(receiver);
      }
      const moment = age < contactArrival ? "advance" : age < contactArrival + 82 ? "contact" : "return";
      if (!stage || moment === "contact") stage = moment;
    }
    if (!tracks.size) labels.current = [];
    const phase = stage || (tracks.size ? "windup" : "settled");
    if (canvas.dataset.cardStrike !== phase) canvas.dataset.cardStrike = phase;
    if (tracks.size) invalidate();
  });
  return <ContactSparks />;
}
