import { warmScore } from "./audio/scorePreload";
import { useEffect } from "react";
import type { World } from "./scene/worlds";
import { materialWidth, requestPigment } from "./scene/terrainPigment";

// Start these when the table is joined, while the server is still preparing
// the first projection. None of the work reads cards or issues a game action.
export function useTableArrival(active: boolean, scene: boolean, world: World | undefined) {
  useEffect(() => {
    if (!active) return;
    warmScore(world);
    void import("./MeridianFrame").catch(() => {});
    void import("./TabletopView").catch(() => {});
    if (!scene || window.matchMedia("(forced-colors: active)").matches) return;
    void import("./scene/BoardCanvas").catch(() => {});
    if (!world) return;
    const width = window.innerWidth;
    const available = width < 980 ? width : width - Math.max(240, Math.min(576, width * .1735));
    return requestPigment(world, materialWidth(available), () => {});
  }, [active, scene, world]);
}
