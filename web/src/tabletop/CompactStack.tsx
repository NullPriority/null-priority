import type { CSSProperties } from "react";
import type { JsonValue } from "../generated/protocol";
import { list, record } from "../choices";
import type { SceneSeat } from "./scene/boardLayout";
import styles from "./compactStack.module.css";

export type StackOverview = { items: readonly JsonValue[]; shown: boolean; reveal: () => void };

type Entry = { name: string; seat?: SceneSeat; board?: boolean };
function itemName(value: JsonValue) {
  const item = record(value);
  if (item.fd || item.face_down || item.n === "?") return "Face-down spell";
  if (typeof item.label === "string" && item.label.trim()) return item.label;
  if (typeof item.n === "string" && item.n.trim()) return item.n;
  return item.kind === "spell" ? "Spell" : "Ability";
}

// Look only at the public board and stack presented to this viewer. Never
// infer a seat from a reference prefix or use an unrevealed card as a label.
function targetFor(ref: unknown, seats: readonly SceneSeat[], stack: readonly JsonValue[]): Entry {
  if (typeof ref === "string") {
    for (const seat of seats) {
      if (seat.id === ref) return { seat, name: "Seat " + seat.id, board: true };
      for (const lane of Object.values(seat.lanes))
        for (const card of lane) {
          const found = card.id === ref ? card : card.related?.find((link) => link.card.id === ref)?.card;
          if (found) return { seat, name: found.faceDown ? "Face-down card" : found.name, board: true };
        }
    }
    const target = stack.find((value) => record(value).id === ref);
    if (target) return { name: itemName(target), seat: seats.find((s) => s.id === record(target).ctl) };
  }
  return { name: "See targets" };
}

function badge(seat?: SceneSeat) {
  return seat && <b style={{ "--accent": seat.accent } as CSSProperties}>{seat.id}</b>;
}

export function CompactStack({
  seats,
  overview,
  open,
  onStack,
  onSeat,
  hand,
}: {
  seats: readonly SceneSeat[];
  overview: StackOverview;
  open: boolean;
  hand: boolean;
  onStack: (trigger: HTMLButtonElement) => void;
  onSeat: (id: string) => void;
}) {
  const items = overview.items;
  if (!items.length) return null;
  const top = record(items[0]);
  const who = seats.find((seat) => seat.id === top.ctl);
  const name = itemName(top);
  const refs = list(top.targets);
  const target = refs.length ? targetFor(refs[0], seats, items) : undefined;
  const jump = target?.board && target.seat;
  const extra = refs.length > 1 ? " +" + (refs.length - 1) : "";
  function show(trigger: HTMLButtonElement) {
    overview.reveal();
    onStack(trigger);
  }
  return (
    <div
      className={styles.bar}
      data-compact-stack={items.length}
      data-with-hand={hand || undefined}
      role="group"
      aria-label="Next to resolve"
      data-fan-occluder
    >
      <button
        type="button"
        data-compact-stack-source={typeof top.id === "string" ? top.id : undefined}
        aria-label={"Show stack, " + items.length + " pending. Next " + name + (who ? " from Seat " + who.id : "")}
        aria-expanded={open}
        aria-controls="meridian-table-panel"
        onClick={(event) => show(event.currentTarget)}
      >
        <span className={styles.count}>
          <svg
            width="14"
            height="14"
            viewBox="0 0 20 20"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.7"
          >
            <path d="M2 6 10 2 18 6 10 10Z M2 10 10 14 18 10 M2 14 10 18 18 14" />
          </svg>
          {items.length}
        </span>
        {badge(who)}
        <span className={styles.name}>{name}</span>
      </button>
      {target && (
        <button
          type="button"
          className={styles.target}
          onClick={(event) => (jump ? onSeat(jump.id) : show(event.currentTarget))}
          aria-label={
            jump
              ? "View target " + target.name + " on Seat " + jump.id + extra
              : "View stack targets, " + target.name + extra
          }
        >
          <span className={styles.arrow} aria-hidden="true">
            →
          </span>
          {badge(target.seat)}
          <span className={styles.name}>{target.name}</span>
          {extra && <span>{extra}</span>}
        </button>
      )}
    </div>
  );
}
