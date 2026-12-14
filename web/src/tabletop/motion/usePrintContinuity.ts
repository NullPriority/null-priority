import { useLayoutEffect, useRef } from "react";
import { list, record } from "../../choices";
import type { BoardPrint } from "../../MatchArtwork";
import { consecutiveMotion, type BoardMotion } from "./planCues";
import { localCastOrigin, spellPrintDestination, tableauSpells } from "./cardTravel";
import { directPermanentDrops } from "./planPermanentArrivals";
import { planStackCues } from "./planStackMotion";

type Selection = {
  edition: string;
  prints: ReadonlyMap<string, BoardPrint>;
  pending: ReadonlyMap<string, string>;
  faces: ReadonlyMap<string, string>;
};

// Keep the existing face on a travelling card while the server authorizes
// its new reference. Never infer a player's hand from an opponent's view.
export function usePrintContinuity({edition, prints, pending, faces}: Selection, motion?: BoardMotion) {
  const last = useRef<Selection & { motion: BoardMotion; ordinary: ReadonlyMap<string,string> }>(undefined);
  const old = last.current;
  let result = prints;
  let unresolved = pending;
  if (old && motion && edition && old.edition === edition && pending.size &&
      (old.motion.view === motion.view || consecutiveMotion(old.motion, motion))) {
    const carry = new Map(prints);
    function retain(from: string | undefined, to: string) {
      const source = from && old?.prints.get(from);
      if (source && !source.pending && pending.has(to)) carry.set(to, source);
    }
    for (const [ref, identity] of pending) {
      if (old.faces.get(ref) !== identity) continue;
      retain(ref, ref);
      // React may commit the same receipt several times before the scene
      // draws. Preserve an already verified ordinary arrival for this exact
      // face only. A fresh request or a different face remains withheld.
      if (old.ordinary.get(ref) === identity && !prints.has(ref)) {
        const rest = new Map(unresolved);
        rest.delete(ref);
        unresolved = rest;
      }
    }
    if (old.motion.view !== motion.view) {
      // Keep the face visible through a draw from the owner's revealed top.
      // Never infer a hidden card by position, name, or an opponent's count.
      const principal = motion.view.principal;
      if (principal.startsWith("pilot:")) {
        const seat = principal.slice(6);
        const prior = record(record(old.motion.view.state.players)[seat]);
        const top = record(list(prior.known_top)[0]);
        const hand = list(record(record(motion.view.state.players)[seat]).hand).map(record);
        if (prior.public_top === true && typeof top.id === "string" && typeof top.cid === "string"
            && !top.fd && top.n !== "?" && hand.some(card => card.id === top.id && card.cid === top.cid
              && !card.fd && card.n === top.n && Number(card.face ?? 0) === Number(top.face ?? 0))) {
          retain(top.id, top.id);
        }
      }
      for (const entry of directPermanentDrops(old.motion, motion)) if (entry.fromHand) retain(entry.ref, entry.ref);
      for (const cue of planStackCues(old.motion, motion)) {
        if (cue.kind === "enter") {
          const spell = tableauSpells(motion).find(item => item.ref === cue.ref);
          if (spell) retain(localCastOrigin(old.motion, motion, spell), spell.ref);
        } else {
          const spell = tableauSpells(old.motion).find(item => item.ref === cue.ref);
          const arrival = spell && spellPrintDestination(spell, motion, cue);
          if (arrival) {
            retain(cue.ref, arrival.ref);
            // An approved deck can mix custom and ordinary printings. A
            // completed lookup with no override means the public spell
            // already showed its ordinary face. Keep exactly that face
            // through resolution, but never lift an unresolved or withheld
            // print. The destination lookup still runs independently.
            if (pending.has(arrival.ref) && !prints.has(arrival.ref) &&
                old.faces.has(cue.ref) && !old.pending.has(cue.ref) && !old.prints.has(cue.ref)) {
              const rest = new Map(unresolved);
              rest.delete(arrival.ref);
              unresolved = rest;
            }
          }
        }
      }
    }
    if (carry.size > prints.size) result = carry;
  }
  useLayoutEffect(() => {
    const ordinary = new Map<string, string>();
    for (const [ref, identity] of pending) if (!unresolved.has(ref)) ordinary.set(ref, identity);
    last.current = motion && edition ? { motion, edition, faces, pending, ordinary, prints: result } : undefined;
  }, [motion, edition, faces, pending, unresolved, result]);
  // Pending is deliberately not an image. A sleeve here used to become an
  // actual travelling face, and even a GPU texture, before the reply arrived.
  if (!unresolved.size) return result;
  const visible = new Map(result);
  for (const ref of unresolved.keys()) if (!visible.has(ref)) {
    visible.set(ref, { pending: true });
  }
  return visible;
}
