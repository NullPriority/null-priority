import { warmScore } from "./audio/scorePreload";
import { useEffect, useMemo } from "react";
import { worldFor, worldSetting, type World } from "./scene/worlds";
import { discardOtherTerrain, materialWidth, requestPigment } from "./scene/terrainPigment";
import { subscribeMix } from "./audio/mix";
import { warmLobbyPrints } from "../matchArtwork/decode";

// A concrete host selection needs no seed. For random maps, wait for
// the same public room identifier used by the eventual game.
export function useDuelArrival(active: boolean, guestId?: string, roomId?: string, map?: string, submitted = 0, tabletop = true) {
  const device = useMemo(() => {
    if (!active || !guestId) return;
    try { return JSON.parse(localStorage.getItem("np:tabletop:v1:" + guestId) ?? "null"); }
    catch { return; }
  }, [active, guestId]);
  const environment = worldSetting(map);
  useEffect(() => {
    if (active && roomId && guestId && submitted > 0) return warmLobbyPrints(roomId, guestId, tabletop);
  }, [active, guestId, roomId, submitted, tabletop]);
  useTableArrival(active && tabletop, import.meta.env.VITE_TABLETOP_SCENE_ENABLED !== "0" && device?.scene !== false,
    environment === "random" && !roomId ? undefined : worldFor(roomId ?? "", environment));
}

let currentArrival: symbol | undefined;

// Start these when the table is joined, while the server is still preparing
// the first projection. None of the work reads cards or issues a game action.
export function useTableArrival(active: boolean, scene: boolean, world: World | undefined, loadCode = true) {
  useEffect(() => {
    if (!active || !loadCode) return;
    void import("./MatchStage").catch(() => {});
    void import("./MeridianFrame").catch(() => {});
    void import("./TabletopView").catch(() => {});
    if (!scene || window.matchMedia("(forced-colors: active)").matches) return;
    void import("./scene/BoardCanvas").catch(() => {});
  }, [active, scene, loadCode]);
  useEffect(() => {
    if (!active) return;
    const owner = currentArrival = Symbol();
    const update = () => warmScore(world);
    update();
    const unsubscribe = subscribeMix(update);
    return () => {
      unsubscribe();
      // Preserve the same map across a lobby-to-game commit. A cancelled
      // launch with no replacement should not keep the music or surface.
      queueMicrotask(() => {
        if (currentArrival !== owner) return;
        currentArrival = undefined;
        warmScore(undefined);
        discardOtherTerrain(undefined);
      });
    };
  }, [active, world]);
  useEffect(() => {
    if (!active) return;
    discardOtherTerrain(world);
    if (!world || !scene || window.matchMedia("(forced-colors: active)").matches) return;
    const width = window.innerWidth;
    const available = width < 980 ? width : width - Math.max(240, Math.min(576, width * .1735));
    return requestPigment(world, materialWidth(available), () => {});
  }, [active, scene, world]);
}
