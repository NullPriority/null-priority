import {list, record} from "../../choices.ts";
import {consecutiveMotion, recentPublicEvents, type BoardMotion} from "./planCues.ts";
import type {LivingCue} from "../scene/atlas/livingTypes.ts";

// Only a new, public resolution can change the scenery. A cast still on the
// stack (or a countered spell) never gets to predict the outcome.
export function resolvedScenery(before: BoardMotion, next: BoardMotion): LivingCue | undefined {
  if (!consecutiveMotion(before, next)) return;
  const events = recentPublicEvents(before, next);
  const stack = list(before.view.state.stack).map(record);
  let wrath = false;
  const arrived = new Set<string>();
  for (const event of events) {
    const facts = record(event.motion);
    if (event.c === "stack.resolve") {
      const source = record(event.source);
      const spell = stack.find(card => facts.ref && card.id === facts.ref);
      const name = source.label ?? spell?.n;
      if (source.kind !== "ability" && spell?.kind !== "ability") {
        if (name === "Blasphemous Act" || /^Resolved (?:S\d+ )?Blasphemous Act\.?$/.test(String(event.s))) return "burn";
        if (name === "Wrath of God" || /^Resolved (?:S\d+ )?Wrath of God\.?$/.test(String(event.s))) wrath = true;
      }
      const landing = record(facts.arrival);
      if (landing.zone === "bf" && typeof landing.ref === "string") arrived.add(landing.ref);
    }
    if (event.c === "effect.permanent.destroy_set" && list(record(event.departure_cues).cards).length >= 3) wrath = true;
    const entries = record(event.entry_cues);
    if (entries.v === 1) for (const item of list(entries.cards)) {
      const ref = record(item).ref;
      if (typeof ref === "string") arrived.add(ref);
    }
  }
  if (wrath) return "wrath";
  if (!arrived.size) return;
  for (const player of Object.values(record(next.view.state.players))) {
    for (const item of list(record(player).bf)) {
      const card = record(item);
      if (typeof card.id !== "string" || !arrived.has(card.id) || card.fd || card.phased_out) continue;
      const def = typeof card.cid === "string" ? next.view.definitions[card.cid] : undefined;
      if (/\bCreature\b/.test(String(card.t ?? def?.t ?? ""))) return "arrival";
    }
  }
}

export function canVisit(motion: BoardMotion) {
  const {principal, state, decision} = motion.view;
  const turn = record(state.turn);
  const seat = principal.startsWith("pilot:") ? principal.slice(6) : undefined;
  return !!seat && typeof turn.active === "string" && turn.active !== seat && turn.priority !== seat &&
    !decision && list(state.stack).length === 0;
}
