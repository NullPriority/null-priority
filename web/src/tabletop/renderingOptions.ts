import { useState } from "react";
import { readEffects, type Loadout } from "./motion/effectLibrary";
import { worldSetting, type Setting } from "./scene/worlds";
import { usePlayerSleeve } from "./SleevePicker";
import type { DeckLook } from "./deckAppearance";
import { MAX_CARD_SIZE, MIN_CARD_SIZE } from "../tablePreferences";

// Firefox warns on linearly filtered depth comparison textures. Its
// canvases use explicit nearest-depth comparisons via BasicShadowMap.
export function isFirefox() {
  return typeof navigator !== "undefined" && /Firefox\//i.test(navigator.userAgent);
}

const sceneAvailable = import.meta.env.VITE_TABLETOP_SCENE_ENABLED !== "0";
const motionAvailable = import.meta.env.VITE_TABLETOP_MOTION_ENABLED !== "0";
export const combatHitCuesEnabled = import.meta.env.VITE_TABLETOP_HIT_CUES_ENABLED !== "0";
export const combatContactEnabled = import.meta.env.VITE_TABLETOP_CONTACT_ENABLED !== "0";

export type HoverPreviewOptions = Readonly<{ toggleAlt?: boolean; mode: "card-and-text" | "text-first" | "off"; scale: number }>;

export type CombatMotion="impact"|"amount";
export function readCombatMotion(value:unknown):CombatMotion {
  // The former steady-camera mode is now the default for every attack.
  return value==="amount"?"amount":"impact";
}

type Preferences = { combatMotion:CombatMotion; effects: Loadout; environment: Setting; scene: boolean; motion: boolean; globalShortcuts: boolean; hoverPreview: HoverPreviewOptions };
const defaults: Preferences = {
  combatMotion:"impact", effects: {}, environment: "random", scene: true, motion: true, globalShortcuts: true,
  hoverPreview: { mode: "card-and-text", scale: 1 },
};

export function useMeridianDeviceOptions(guestId: string, enabled = true, look?: DeckLook, sharedEnvironment?: Setting) {
  const sleeve = usePlayerSleeve(guestId, enabled);
  const [session, setSession] = useState<Partial<Preferences>>({});
  const key = "np:tabletop:v1:" + guestId;
  const [preferences, setPreferences] = useState<Preferences>(() => {
    try {
      const value = JSON.parse(localStorage.getItem(key) ?? "null");
      const mode = value?.hoverPreview?.mode;
      const scale = value?.hoverPreview?.scale;
      return {
        combatMotion:readCombatMotion(value?.combatMotion),
        effects: readEffects(value?.effects),
        environment: worldSetting(value?.environment),
        scene: value?.scene !== false,
        motion: value?.motion !== false,
        globalShortcuts: value?.globalShortcuts !== false,
        hoverPreview: {
          toggleAlt: value?.hoverPreview?.toggleAlt === true,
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
    if (option === "environment" && sharedEnvironment) return;
    if ((option === "environment" && look?.environment) || (option === "effects" && look?.effects)) {
      setSession(current => ({ ...current, [option]: value }));
      return;
    }
    const next = { ...preferences, [option]: value };
    setPreferences(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* Keep this tab’s setting. */ }
  }

  return {
    sleeve,
    sceneAvailable,
    motionAvailable,
    combatMotion:preferences.combatMotion,
    contactAvailable:combatHitCuesEnabled && combatContactEnabled,
    effects: look?.effects ? session.effects ?? look.effects : preferences.effects,
    sharedMap: sharedEnvironment !== undefined,
    environment: sharedEnvironment ?? (look?.environment ? session.environment ?? look.environment : preferences.environment),
    scene: sceneAvailable && preferences.scene,
    motion: motionAvailable && preferences.motion,
    globalShortcuts: preferences.globalShortcuts,
    hoverPreview: preferences.hoverPreview,
    update,
  };
}
