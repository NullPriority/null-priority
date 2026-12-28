import { elemental } from "./elemental.ts";
import { allied } from "./allied.ts";
import { enemy } from "./enemy.ts";
import { shards } from "./shards.ts";
import { wedges } from "./wedges.ts";
import { confluence } from "./confluence.ts";
import { water } from "./water.ts";
import { wood } from "./wood.ts";
import { light } from "./light.ts";
import { steel } from "./steel.ts";
import { shatter } from "./shatter.ts";
import { gardens } from "./gardens.ts";
import { frost } from "./frost.ts";
import { EntryMesh, type Motif } from "./mesh.ts";

export const motifs: Readonly<Record<string, Motif>> = {
  ...elemental, ...allied, ...enemy, ...shards, ...wedges, ...confluence, ...water, ...wood, ...light, ...steel, ...shatter, ...frost, ...gardens,
};

// Deck presets can list the same colors in a different order from a face.
// Generic costs and colorless mana do not add a colored identity.
export function manaSignature(mana: readonly string[]) {
  return ["W","U","B","R","G"].filter(color => mana.includes(color)).join("") || "C";
}

export function buildEntry(signature: string, seed: number, aspect: number) {
  const motif = motifs[signature];
  if (!motif || !Object.hasOwn(motifs, signature)) return;
  const b = new EntryMesh(seed, aspect);
  motif(b);
  return b.finish();
}

// Share the space between simultaneous arrivals. Move the energy that
// would intersect the neighboring print up and along the shared seam.
type Footprint = { key?: string; x: number; y: number; width: number; height: number };
export function freeEdges(row: Footprint, others: readonly { row: Footprint }[]) {
  let left = 1, right = 1;
  for (const { row: other } of others) {
    if (other === row || (row.key && other.key === row.key)) continue;
    const dy = Math.abs(row.y + row.height/2 - other.y - other.height/2);
    if (dy > (row.height + other.height) * .58) continue;
    const dx = other.x + other.width/2 - row.x - row.width/2;
    const gap = (Math.abs(dx) - (row.width + other.width)/2) / Math.max(1,row.width);
    const room = Math.min(1, .19 + Math.max(0,gap) * .76);
    if (dx < 0) left = Math.min(left,room);
    if (dx > 0) right = Math.min(right,room);
  }
  return [left,right] as const;
}
