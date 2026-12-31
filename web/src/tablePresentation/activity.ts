import type { PublicGameEvent } from "../api";
import { exactStepLabel } from "./turns.ts";

const manaColors: Record<string, string> = {
  W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colorless",
};

type CardTransferVerb = "drew" | "milled";

function publicCardTransfer(
  event: Pick<PublicGameEvent, "code" | "summary">,
): { seat: string; verb: CardTransferVerb; count: number } | undefined {
  const verb = event.code === "card.draw" ? "drew" : event.code === "card.mill" ? "milled" : undefined;
  if (!verb) return undefined;
  const match = /^([ABCD]) (drew|milled) (\d+) card\(s\)\.$/.exec(event.summary);
  if (match?.[2] !== verb) return undefined;
  return { seat: match[1], verb, count: Number(match[3]) };
}

function cardTransferText(verb: CardTransferVerb, count: number): string {
  return `${verb} ${count} ${count === 1 ? "card" : "cards"}`;
}

export function summarizeTableActivity(events: readonly PublicGameEvent[], ownSeat: string) {
  const ownCounts = new Map<CardTransferVerb, number>();
  let latestPublic: PublicGameEvent | undefined;
  for (const event of events) {
    if (!["card.draw", "card.mill", "stack.cast", "land.play", "combat.damage", "player.eliminated"].includes(event.code)) continue;
    const transfer = publicCardTransfer(event);
    if (transfer?.seat === ownSeat && transfer.count > 0) {
      ownCounts.set(transfer.verb, (ownCounts.get(transfer.verb) ?? 0) + transfer.count);
    } else {
      latestPublic = event;
    }
  }
  const transfers = [...ownCounts].map(([verb, count]) => cardTransferText(verb, count));
  return {
    ownText: transfers.length ? `You ${transfers.join(" and ")}.` : "",
    drew: ownCounts.has("drew"),
    milled: ownCounts.has("milled"),
    latestPublic,
  };
}

function hideInternalRefs(summary: string): string {
  return summary.replace(/\b(?:[ABCDST]|DT)\d+(?=[\s:.,!?]|$):?\s*/g, "").replace(/\.\.+$/g, ".");
}

export function visibleObjectLabel(label: string, resolve: (ref: string) => string | undefined): string {
  return label.replace(/\b(?:[ABCDST]|DT)\d+\b/g, (ref) => {
    const name = resolve(ref);
    return name && name !== ref && name !== "Unavailable object" && name !== "?" ? name : "an unavailable card";
  });
}

export function publicEventSummary(
  event: Pick<PublicGameEvent, "code" | "summary">,
  cardLabel?: (ref: string) => string | undefined,
): string {
  if (event.code === "replacement.apply") {
    const change = /^(.*?)\s*replaced the zone change for\s*(.*?)\.?$/i.exec(event.summary.trim());
    if (change) {
      const visibleName = (ref: string) => {
        const name = ref && cardLabel?.(ref)?.trim();
        return name && name !== ref && name !== "?" && name !== "Unavailable object" ? name : undefined;
      };
      const source = visibleName(change[1]);
      const card = visibleName(change[2]);
      return `${source ?? "A replacement effect"} changed where ${card ?? "the card"} moved.`;
    }
  }
  if (event.code === "step.begin") {
    const step = /^(\d+):(\w+)\/(\w+)\.$/.exec(event.summary);
    if (!step) return "The turn advanced.";
    const label = exactStepLabel({ phase: step[2], step: step[3], firstStrikeStep: false, combatDamageStep: 0 });
    return `Turn ${step[1]} · ${label}`;
  }
  if (event.code === "stack.cast" && event.summary) return event.summary.replace(/^[ABCD] cast S\d+ /, "Cast ");
  const transfer = publicCardTransfer(event);
  if (transfer) return `Seat ${transfer.seat} ${cardTransferText(transfer.verb, transfer.count)}.`;
  if (event.code === "land.play" && event.summary) return event.summary.replace(/^[ABCD] played [ABCD]\d+ /, "Played ");
  if (event.code === "mana.ability") {
    const activation = /^[ABCD] activated (\S+) \S+ for mana\.$/.exec(event.summary);
    if (activation) {
      const source = cardLabel?.(activation[1]);
      return source ? `Activated ${source} for mana.` : "Activated a mana ability.";
    }
  }
  if (event.code === "mana.produce") {
    const tap = /^[ABCD] tapped (\S+) for \{(.*)\}\.$/.exec(event.summary);
    if (tap) {
      const [, ref, pool] = tap;
      const source = cardLabel?.(ref) || "a mana source";
      const produced = [...pool.matchAll(/'([WUBRGC])': (\d+)/g)].map(([, color, amount]) => `${amount} ${manaColors[color]}`);
      return `Tapped ${source} for ${produced.length ? produced.join(" and ") + " " : ""}mana.`;
    }
  }
  if (event.code === "mana.undo") {
    const undo = /^[ABCD] undid (\S+)'s mana activation\.$/.exec(event.summary);
    if (undo) {
      const source = cardLabel?.(undo[1]);
      return source ? `Undid mana from ${source}.` : "Undid a mana activation.";
    }
  }
  const legacyCopy = /^\S+ created (\d+) (storm|gravestorm) copy\/copies\.$/.exec(event.summary);
  if (legacyCopy && event.code === `stack.${legacyCopy[2]}.copy`) {
    const [, count, ability] = legacyCopy;
    return `Created ${count} ${count === "1" ? "copy" : "copies"} with ${ability}.`;
  }
  return hideInternalRefs(event.summary || "Game event recorded.");
}
