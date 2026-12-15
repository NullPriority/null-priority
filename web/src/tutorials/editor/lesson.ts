import type { EditableDeckEntry } from "../../api";
import { captain, details, krenkoDeck } from "./krenko.ts";

export const steps = ["Commander", "Search", "Roles", "Game plan", "Repair", "Opening hand", "Review"] as const;
export type Step = typeof steps[number];
export const examples = [
  ["Sol Ring", "Adds two colorless mana."],
  ["Lightning Bolt", "Deals three damage to any target."],
  ["Thrill of Possibility", "Discard a card and draw two."],
  ["Goblin Instigator", "Brings a second Goblin to the fight."],
] as const;

export function starter(step: Step, deck: EditableDeckEntry[]) {
  if (step === "Search" || step === "Commander") return [];
  const full = krenkoDeck();
  if (step === "Roles") return [
    ...examples.map(([name]) => ({ ...full.find(row => row.name === name)!, tags: [] })),
    ...deck,
  ];
  if (step === "Repair") {
    // Expand the tagged core and plant two mistakes that offset in the total.
    const rest = full.filter(row => !deck.some(core => core.name === row.name));
    return [...deck, ...rest].map(row => row.name === "Mountain" ? { ...row, quantity: 35 }
      : row.name === "Lightning Bolt" ? { ...row, quantity: 2 } : row);
  }
  return deck;
}

export function checkExercise(step: Step, rows: EditableDeckEntry[]) {
  const required = krenkoDeck().filter(({ board, name }) => step === "Repair" || board === "commander" ||
    (step === "Roles" && examples.some(([example]) => example === name)));
  if (!rows.length && step === "Search") return "";
  if (step === "Search" && !rows.some(row => row.name === captain)) {
    return "That’s a different card. Remove it and look for the version named Mob Boss.";
  }
  if (rows.length !== required.length) return "The cards changed. Remove extra rows or reset this step to restore the exercise.";
  for (const target of required) {
    const row = rows.find(card => card.name === target.name);
    if (!row) return "A name changed. Restore " + target.name + " or reset this step.";
    if (row.board !== target.board) return "Select " + row.name + " and change Board to " +
      (target.board === "commander" ? "Commander." : "Mainboard.");
    if (row.name !== "Mountain" && row.quantity !== 1) return "Set " + row.name + " to one copy. Most cards are limited to one per name.";
    if (target.tags.length !== row.tags.length || target.tags[0]?.toLowerCase() !== row.tags[0]?.trim().toLowerCase()) {
      if (!target.tags.length) return "Clear Krenko’s Tags field. His board already marks him as commander.";
      if (step === "Repair") return "Restore the " + target.tags[0] + " tag on " + row.name + " or reset this step.";
      if (target.tags[0] === "Threat") return "Select Goblin Instigator. Two attackers put pressure on opponents. Type Threat in Tags.";
      if (!row.tags.length) return "Select " + row.name + " and choose its main job in Quick tags.";
      const clue = target.tags[0] === "Interaction" ? "can remove a blocker."
        : target.tags[0] === "Ramp" ? "lets you cast spells earlier." : "helps you find more cards.";
      return row.name + " " + clue + " Toggle off the extra tag and pick one job.";
    }
  }
  if (step === "Repair" && rows.find(row => row.name === "Mountain")?.quantity !== 36) {
    return "Basic lands can repeat. Set Mountain to 36 to bring the deck to 100.";
  }
  return null;
}

export function handAdvice(hand: EditableDeckEntry[]) {
  const lands = hand.filter(card => card.name === "Mountain").length;
  const cheap = hand.filter(card => card.name !== "Mountain" && details[card.name].mana_value <= 2).length;
  if (lands < 2) return "A risky start. Even Sol Ring can’t pay Krenko’s two red mana. Consider a mulligan.";
  if (lands > 4) return "Plenty of mana, few plays. Look for a source of cards or consider a mulligan.";
  if (!cheap) return "Mana looks promising, but you may miss your first two turns. Try another hand with an early play.";
  return "You have red mana and an early play. Plan your first two turns, then look for four mana to cast Krenko.";
}
