import type { World } from "../worlds.ts";
import type { TableRelic } from "./relicTypes.ts";
import { storm, forge } from "./skyRelics/stormAndForge.ts";
import { orrery, eclipse } from "./skyRelics/orreryAndEclipse.ts";
import { transit, clock } from "./skyRelics/transitAndClock.ts";
import { crypt, library } from "./skyRelics/cryptAndLibrary.ts";

export { gear } from "./skyRelics/craft.ts";

export function buildSkyRelic(world: World): TableRelic {
  switch (world) {
    case "storm": return storm();
    case "forge": return forge();
    case "orrery": return orrery();
    case "eclipse": return eclipse();
    case "transit": return transit();
    case "clock": return clock();
    case "crypt": return crypt();
    case "library": return library();
    default: throw new RangeError("No sky relic for " + world);
  }
}
