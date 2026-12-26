import type { World } from "../worlds.ts";
import type { TableRelic } from "./relicTypes.ts";
import { frame } from "./waterRelicCraft.ts";
import { pagoda, galleon } from "./waterStructures.ts";
import { moon, turtle } from "./waterRelics/moonAndTurtle.ts";
import { kingfisher } from "./waterRelics/kingfisher.ts";
import { wheel } from "./waterRelics/wheel.ts";
import { wyrm } from "./waterRelics/wyrm.ts";

export function buildWaterRelic(world: World): TableRelic {
  const m = frame(world);
  switch (world) {
    case "reef":
      return turtle(m);
    case "jade":
      return kingfisher(m);
    case "lido":
      return wheel(m);
    case "glacier":
      return wyrm(m);
    case "paper":
      return pagoda(m);
    case "voyage":
      return galleon(m);
    default:
      return moon(m);
  }
}
