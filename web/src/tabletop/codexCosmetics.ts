import { availableFigures, defaultFigure, isFigure, type Figure } from "./motion/figureCatalog";
import { sleeveStyles, type SleeveStyle } from "./sleeveArt";

// Cosmetic randomness only. Rank the choices per game and seat so that even
// clients viewing the table from a different side make the same public picks.
function score(key: string) {
  let hash = 2166136261;
  for (let i = 0; i < key.length; i++) hash = Math.imul(hash ^ key.charCodeAt(i), 16777619);
  return hash >>> 0;
}

function assign<T extends string>(game: string, bots: string[], choices: readonly T[], reserved: T[], local?: T) {
  const assigned: Record<string, T> = {};
  const used = new Set(reserved);
  const pick = (seat: string) => {
    const seed = game + ":" + seat + ":";
    const next = choices.filter(id => !used.has(id)).sort((a, b) => score(seed + b) - score(seed + a))[0];
    if (next) {
      used.add(next);
      assigned[seat] = next;
    }
  };
  bots.forEach(pick);
  // A private deck override can only affect the conflicting bot on this device.
  // It is never posted, and the public choices for the other seats stay put.
  if (local) {
    const conflict = bots.find(seat => assigned[seat] === local);
    if (conflict) pick(conflict);
  }
  return assigned;
}

export function codexCosmetics(game: string, seats: string[], roster: string[],
  shared: Record<string, Figure>, localSleeve?: SleeveStyle | "Custom", localFigure?: Figure) {
  const bots = seats.filter(seat => roster.includes(seat)).sort();
  const people = seats.filter(seat => !bots.includes(seat));
  const reserved = people.map(seat => isFigure(shared[seat]) ? shared[seat] : defaultFigure(seat));
  const backs = people.map(seat => sleeveStyles["ABCD".indexOf(seat)] ?? "Meridian");
  return {
    figures: { ...shared, ...assign(game, bots, availableFigures(), reserved, localFigure) },
    sleeves: assign(game, bots, sleeveStyles, backs, localSleeve === "Custom" ? undefined : localSleeve),
  };
}
