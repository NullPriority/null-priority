import { useState } from "react";
import { MAX_CARD_SIZE, MIN_CARD_SIZE } from "../tablePreferences";

const sceneAvailable = import.meta.env.VITE_TABLETOP_SCENE_ENABLED !== "0";
const motionAvailable = import.meta.env.VITE_TABLETOP_MOTION_ENABLED !== "0";
export const combatHitCuesEnabled = import.meta.env.VITE_TABLETOP_HIT_CUES_ENABLED !== "0";
export const combatContactEnabled = import.meta.env.VITE_TABLETOP_CONTACT_ENABLED === "1";

export type HoverPreviewOptions = Readonly<{ mode: "card-and-text" | "text-first" | "off"; scale: number }>;

type Preferences = { scene: boolean; motion: boolean; globalShortcuts: boolean; hoverPreview: HoverPreviewOptions };
const defaults: Preferences = {
  scene: true, motion: true, globalShortcuts: true,
  hoverPreview: { mode: "card-and-text", scale: 1 },
};

export function useMeridianDeviceOptions(guestId: string) {
  const key = "np:tabletop:v1:" + guestId;
  const [preferences, setPreferences] = useState<Preferences>(() => {
    try {
      const value = JSON.parse(localStorage.getItem(key) ?? "null");
      const mode = value?.hoverPreview?.mode;
      const scale = value?.hoverPreview?.scale;
      return {
        scene: value?.scene !== false,
        motion: value?.motion !== false,
        globalShortcuts: value?.globalShortcuts !== false,
        hoverPreview: {
          mode: mode === "text-first" || mode === "off" ? mode : defaults.hoverPreview.mode,
          scale: typeof scale === "number" && scale >= MIN_CARD_SIZE && scale <= MAX_CARD_SIZE
            ? scale : defaults.hoverPreview.scale,
        },
      };
    } catch {
      return defaults;
    }
  });

  function update<K extends keyof Preferences>(option: K, value: Preferences[K]) {
    const next = { ...preferences, [option]: value };
    setPreferences(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* Keep this tab’s setting. */ }
  }

  return {
    sceneAvailable,
    motionAvailable,
    scene: sceneAvailable && preferences.scene,
    motion: motionAvailable && preferences.motion,
    globalShortcuts: preferences.globalShortcuts,
    hoverPreview: preferences.hoverPreview,
    update,
  };
}
