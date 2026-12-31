import { Group } from "three";
import { Sculpt, enamel } from "../characters/sculpt.ts";
import type { World } from "../worlds.ts";
import type { TableRelic } from "./relicTypes.ts";
import type { Pose } from "./canopyRelics/craft.ts";
import { seedLantern } from "./canopyRelics/seedLantern.ts";
import { honeybee } from "./canopyRelics/honeybee.ts";
import { crane } from "./canopyRelics/crane.ts";
import { scarab } from "./canopyRelics/scarab.ts";
import { glasswing } from "./canopyRelics/glasswing.ts";
import { mooncaps } from "./canopyRelics/mooncaps.ts";

export function buildCanopyRelic(world: World): TableRelic {
  const root = new Group();
  root.name = "canopy-" + world;
  const m = new Sculpt(root, enamel());
  const settings: Partial<Record<World, [model: (surface: Sculpt) => Pose, anchor: [number, number], radius: number]>> = {
    grove: [seedLantern, [1423, 646], 69],
    hive: [honeybee, [1403, 648], 66],
    sakura: [crane, [1415, 625], 68],
    dune: [scarab, [1384, 637], 70],
    rose: [glasswing, [1441, 635], 70],
    fen: [mooncaps, [1434, 637], 67],
  };
  const spec = settings[world];
  if (!spec) throw Error("A woodland relic is not registered for " + world);
  const [make, anchor, radius] = spec;
  const pose = make(m);
  m.close("pediment");
  pose(0, 0);
  return { root, pose, anchor, radius };
}
