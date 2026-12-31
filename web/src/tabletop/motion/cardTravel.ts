import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import { consecutiveMotion, type BoardMotion } from "./planCues.ts";
import type { StackCue } from "./planStackMotion.ts";

export const landContact = 620;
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

// A public pile may belong to a different seat than the caster. Only use
// a unique visible departure corroborated by the public spell trace. A
// transforming Siege keeps its printed id, even if its face has changed.
export function pileCastOrigin(previous: BoardMotion, current: BoardMotion, spell: Spell) {
  const origin = record(spell.card.trace).origin;
  const zone = origin === "command" ? "cmd" : origin === "exile" ? "ex" : origin === "graveyard" ? "gy"
    : origin === "library" ? "known_top" : undefined;
  if (!zone || !consecutiveMotion(previous, current) || spell.card.kind !== "spell" || !spell.card.cid
    || spell.card.fd || spell.card.phased_out || !spell.card.n || spell.card.n === "?") return;
  const after = record(current.view.state.players);
  const lost = Object.entries(record(previous.view.state.players)).flatMap(([seat, value]) => {
    const old = record(value), live = record(after[seat]);
    if (!after[seat] || old.in === 0 || old.in === false || live.in === 0 || live.in === false) return [];
    if (zone === "known_top" && (old.public_top !== true || typeof old.lib_n !== "number" || live.lib_n !== old.lib_n - 1)) return [];
    const kept = new Set(list(live[zone]).map(item => record(item).id));
    const source = zone === "known_top" ? list(old[zone]).slice(0, 1) : list(old[zone]);
    return source.map(record).flatMap(card =>
      typeof card.id === "string" && card.cid === spell.card.cid && card.n && card.n !== "?"
        && !card.fd && !card.phased_out && !kept.has(card.id)
        ? [{ seat, zone: zone === "known_top" ? "lib" : zone }] : []);
  });
  return lost.length === 1 ? lost[0] : undefined;
}

function sameFace(a: Row, b: Row) {
  return !a.fd && !b.fd && !b.phased_out && a.n === b.n && a.cid === b.cid
    && Number(a.face ?? 0) === Number(b.face ?? 0);
}

// A priority pass may arrive before the stack print decodes. Carry geometry
// only while the same public cast and its verified origin are still displayed.
export function continuesCast(previous: Spell, live: Spell) {
  const origin = record(previous.card.trace).origin;
  return previous.ref === live.ref && previous.seat === live.seat
    && previous.card.kind === "spell" && live.card.kind === "spell"
    && (origin === "hand" || origin === "command") && record(live.card.trace).origin === origin
    && Boolean(previous.card.cid) && sameFace(previous.card, live.card);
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

// A visible spell moving to a public pile can retain its approved face
// while the destination reference is loading. A counter or exile is never
// a battlefield landing. Require the verified public arrival and face.
export function spellPrintDestination(spell: Spell, current: BoardMotion, cue: StackCue) {
  const to = cue.arrival;
  if (spell.card.kind !== "spell" || cue.kind === "enter" || cue.ref !== spell.ref ||
      !to || !spell.card.cid || spell.card.phased_out || spell.card.n === "?") return;
  if (to.zone === "bf" && cue.kind !== "resolve") return;
  const card = list(record(record(current.view.state.players)[to.seat])[to.zone]).map(record)
    .find(c => c.id === to.ref);
  if (card && sameFace(spell.card, card)) return to;
}

export function spellLanding(spell: Spell, current: BoardMotion, cue: StackCue) {
  if (cue.arrival?.zone === "bf") return spellPrintDestination(spell, current, cue);
}

type Box = { x: number; y: number; width: number; height: number };

// Try empty space near the centre of the board first. Never park on a
// playable card or its label. The interactive rail remains the fallback.
export function tableauSpace(width: number, height: number, obstacles: Box[], depth: number, seat?: Box): Box | undefined {
  // In a compact spectator grid, free space in another player's station
  // must never suggest that player cast the spell.
  const area = seat ?? { x: 0, y: 0, width, height };
  const scale = seat ? Math.min(area.width * .42, area.height * .32, 144) : Math.min(width * .151, height * .218);
  // The compact toolbar already names the controller and next spell.
  // No second caption has to fit below this card.
  const columns = seat ? [.67, .60, .53, .44, .74, .37] : [.74, .79, .70, .83, .29, .24, .65, .36, .55];
  for (const factor of [1, .83, .68, .52]) {
    const w = seat ? Math.max(44, scale * factor) : scale * factor, h = w * 1.396;
    if (w < 44) break;
    const extra = w * .205 * depth;
    const margin = seat ? 4 : 8;
    const top = seat ? Math.max(4, seat.y + 22) : 28;
    const bottom = seat ? Math.min(seat.y + seat.height - 4, height - 4) : height * .86 - 18;
    for (const cy of [.50, .44, .57, .35, .65, .26, .71]) {
      for (const cx of columns) {
        const x = area.x + area.width * cx - w / 2;
        const y = area.y + area.height * cy - h / 2;
        if (x - extra < Math.max(area.x,0) + margin || x + w + margin > Math.min(width, area.x + area.width)
          || y < top || y + h > bottom) continue;
        if (obstacles.every(b => b.x + b.width < x - extra - margin || b.x > x + w + margin
          || b.y + b.height < y - (seat ? 2 : 18) || b.y > y + h + (seat ? 2 : 22))) return { x, y, width: w, height: h };
      }
    }
    // On the shortest landscape screens the gap below the name can be
    // only a few pixels taller than the card. Fit directly to its edges.
    if (seat && w === 44) {
      const xs = new Set(columns.map(cx => seat.x + seat.width * cx - w / 2));
      for (const box of obstacles) {
        xs.add(box.x + box.width + margin + extra + 1);
        xs.add(box.x - w - margin - 1);
      }
      const verticallySorted = [...obstacles].sort((a,b) => a.y - b.y);
      for (const x of xs) {
        if (x - extra < Math.max(seat.x,0) + margin || x + w + margin > Math.min(width, seat.x + seat.width)) continue;
        let y = top;
        for (const b of verticallySorted) {
          if (b.x + b.width < x - extra - margin || b.x > x + w + margin) continue;
          if (b.y >= y + h + 1) break;
          y = Math.max(y, b.y + b.height + 1);
        }
        if (y + h <= bottom) return { x, y, width: w, height: h };
      }
      break;
    }
  }
}
