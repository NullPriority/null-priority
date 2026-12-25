import { useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import type { BoardMotion } from "./motion/planCues";
import type { SceneSeat } from "./scene/boardLayout";
import { acceptedSeatDepartures } from "./seatDeparture";
import { prefersReducedMotion, reducedMotionQuery } from "../reducedMotion";

type PublicSeat = Pick<SceneSeat, "id" | "name" | "accent">;
type Presented = { motion: BoardMotion; seats: PublicSeat[]; local: string };
const seatDimDuration = 900;

function retiringSeat(seat: PublicSeat): SceneSeat {
  const empty = { count: 0 };
  return { ...seat, retiring: true, life: 0, hand: 0,
    lanes: { creatures: [], support: [], planeswalkers: [], lands: [] },
    zones: { ex: empty, cmd: empty, lib: empty, gy: empty } };
}

export function useSeatDepartures(
  field: RefObject<HTMLDivElement | null>, motion: BoardMotion | undefined, seats: readonly SceneSeat[], local: string,
  motionEnabled: boolean,
) {
  const previous = useRef<Presented>(undefined);
  const lastFocus = useRef<{ seat?: string; privateControls: boolean }>(undefined);
  const expiry = useRef<number | undefined>(undefined);
  const [retiring, setRetiring] = useState<{ seats: PublicSeat[]; order: string[]; local: string }>();

  useLayoutEffect(() => {
    const root = field.current;
    const owner = root?.ownerDocument.defaultView;
    if (!root || !owner) return;
    const document = owner.document;
    const shell = root.closest(".game-shell");
    const media = reducedMotionQuery(owner);
    function rememberFocus(event: FocusEvent) {
      const target = event.target;
      if (!(target instanceof HTMLElement) || !shell?.contains(target)) {
        lastFocus.current = undefined;
        return;
      }
      lastFocus.current = {
        seat: target.closest<HTMLElement>("[data-seat][data-testid^='player-']")?.dataset.seat,
        privateControls: Boolean(target.closest("#meridian-hand, #decision-tray, [data-testid='decision-panel']")),
      };
    }
    function settle() {
      owner!.clearTimeout(expiry.current);
      expiry.current = undefined;
      previous.current = undefined;
      setRetiring(undefined);
    }
    if (!motionEnabled) settle();
    document.addEventListener("focusin", rememberFocus);
    document.addEventListener("visibilitychange", settle);
    media.addEventListener("change", settle);
    return () => {
      document.removeEventListener("focusin", rememberFocus);
      document.removeEventListener("visibilitychange", settle);
      media.removeEventListener("change", settle);
      owner.clearTimeout(expiry.current);
      expiry.current = undefined;
      previous.current = undefined;
    };
  // A flat-to-WebGL handoff keeps the same seat controls. Resetting the
  // cursor there loses an elimination received on the first painted frame.
  }, [field, motionEnabled]);

  useLayoutEffect(() => {
    const root = field.current;
    const owner = root?.ownerDocument.defaultView;
    if (!root || !owner) return;
    const old = previous.current;
    previous.current = motion ? { motion, local, seats: seats.map(({ id, name, accent }) => ({ id, name, accent })) } : undefined;
    if (!motion || !old || owner.document.visibilityState !== "visible") {
      setRetiring(undefined);
      return;
    }
    if (old.motion.view === motion.view) return;

    const exits = acceptedSeatDepartures(old.motion, motion);
    const returned = (seat: PublicSeat) => seats.some(candidate => candidate.id === seat.id);
    const prior = retiring?.seats.filter(seat => !returned(seat)) ?? [];
    const departed = old.seats.filter(seat => exits.has(seat.id) && !returned(seat) && !prior.some(other => other.id === seat.id));
    if (!departed.length) {
      if ((old.motion.scope !== motion.scope || motion.view.fullSnapshot) && retiring) setRetiring(undefined);
      else if (retiring && prior.length !== retiring.seats.length) setRetiring(prior.length ? { ...retiring, seats: prior } : undefined);
      return;
    }

    const focused = lastFocus.current;
    const active = owner.document.activeElement;
    const focusWasLost = active === owner.document.body || active === null;
    if (focusWasLost && focused) {
      const exited = focused.seat ? departed.find(seat => seat.id === focused.seat) : undefined;
      if (exited || (focused.privateControls && motion.view.principal === "spectator")) {
        const next = exited && root.querySelector<HTMLElement>("[data-out-seat='" + CSS.escape(exited.id) + "']");
        (next || root.querySelector<HTMLSelectElement>(".spectator-board-view select") || root).focus({ preventScroll: true });
      }
    }
    if (!motionEnabled || prefersReducedMotion(owner)) return;

    const order = retiring?.order ?? old.seats.map(seat => seat.id);
    setRetiring({ seats: [...prior, ...departed], order, local: retiring?.local ?? old.local });
    owner.clearTimeout(expiry.current);
    expiry.current = owner.setTimeout(() => {
      expiry.current = undefined;
      setRetiring(undefined);
    }, seatDimDuration);
  }, [field, motion, seats, local, motionEnabled, retiring]);

  return useMemo(() => {
    if (!retiring || !motionEnabled) return { seats, local };
    const active = new Set(seats.map(seat => seat.id));
    const all = [...seats, ...retiring.seats.filter(seat => !active.has(seat.id)).map(retiringSeat)];
    const order = new Map(retiring.order.map((seat, index) => [seat, index]));
    all.sort((a, b) => (order.get(a.id) ?? order.size) - (order.get(b.id) ?? order.size));
    return { seats: all, local: retiring.local };
  }, [seats, local, motionEnabled, retiring]);
}
