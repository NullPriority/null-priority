import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { BoardMotion } from "./planCues.ts";
import type { StackCue } from "./planStackMotion.ts";

export const landContact = 465;
export const spellContact = 594;
export const releaseDuration = 210;
export const riseDuration = 520;

type Row = Record<string, JsonValue>;
export type Spell = { ref: string; seat: string; card: Row; depth: number };

// The public stack is ordered next to resolve first. Never use a private
// hand face, target or ability source as a substitute for a spell. Each
// public copy must carry its own printed identity and a verified copy trace.
export function tableauSpells(motion: BoardMotion): Spell[] {
  return list(motion.view.state.stack).slice(0, 3).flatMap((item, depth) => {
    const card = record(item);
    const copied = card.kind === "spell_copy" && record(card.trace).copied === true && typeof card.cid === "string";
    return (copied || card.kind === "spell" && !record(card.trace).copied) && !card.fd && !card.phased_out
      && typeof card.n === "string" && card.n && card.n !== "?"
      && typeof card.id === "string" && /^S[0-9]{1,23}$/.test(card.id) && typeof card.ctl === "string"
      ? [{ ref: card.id, seat: card.ctl, card, depth }] : [];
  });
}

function sameFace(a: Row, b: Row) {
  return !a.fd && !b.fd && !b.phased_out && a.n === b.n && a.cid === b.cid
    && Number(a.face ?? 0) === Number(b.face ?? 0);
}

// Resolve only the local player's unambiguous departing hand *position*.
// Opponents use the public hand fan as a whole and never a particular slot.
export function localCastOrigin(previous: BoardMotion, current: BoardMotion, spell: Spell) {
  if (spell.card.kind !== "spell" || current.view.principal !== "pilot:" + spell.seat || record(spell.card.trace).origin !== "hand"
    || !spell.card.cid) return;
  const hand = (m: BoardMotion) => list(record(record(m.view.state.players)[spell.seat]).hand).map(record);
  const kept = new Set(hand(current).map(card => card.id));
  const lost = hand(previous).filter(card => sameFace(spell.card, card) && !kept.has(card.id));
  return lost.length === 1 && typeof lost[0].id === "string" ? lost[0].id : undefined;
}

// A disappearance alone is never a landing. planStackCues validates the
// transition, public stack event, exact endpoint, and newly visible card.
export function spellLanding(spell: Spell, current: BoardMotion, cue: StackCue) {
  const to = cue.arrival;
  if (spell.card.kind !== "spell" || cue.kind !== "resolve" || cue.ref !== spell.ref || to?.zone !== "bf") return;
  const card = list(record(record(current.view.state.players)[to.seat]).bf).map(record).find(c => c.id === to.ref);
  if (card && sameFace(spell.card, card)) return to;
}

type Box = { x: number; y: number; width: number; height: number };

// Try empty space near the centre of the board first. Never park on a
// playable card or its label. The interactive rail remains the fallback.
export function tableauSpace(width: number, height: number, obstacles: Box[], depth: number): Box | undefined {
  const scale = Math.min(width * .151, height * .218);
  for (const factor of [1, .83, .68, .52]) {
    const w = scale * factor, h = w * 1.396;
    if (w < 44) break;
    const extra = w * .205 * depth;
    for (const cy of [.50, .44, .57, .35, .65, .26, .71]) {
      for (const cx of [.74, .79, .70, .83, .29, .24, .65, .36, .55]) {
        const x = width * cx - w / 2, y = height * cy - h / 2;
        if (x - extra < 8 || x + w + 8 > width || y < 28 || y + h + 18 > height * .86) continue;
        if (obstacles.every(b => b.x + b.width < x - extra - 8 || b.x > x + w + 8
          || b.y + b.height < y - 18 || b.y > y + h + 22)) return { x, y, width: w, height: h };
      }
    }
  }
}
