import { useState } from "react";
import type { Landing, Mana } from "./motion/landingWeight";

const preferenceKey = "null-priority-meridian-arrival-style";

export const entries = {
  neutral: { name: "Card colors", line: "Follow the permanent’s visible colors.", tint: "#e9c98f", mana: [] },
  sun: { name: "Daybreak", line: "Golden shafts slip from the edges of the card.", tint: "#ffe6ac", mana: ["W"] },
  river: { name: "Riptide", line: "Silver crests ripple out in blue glass.", tint: "#68dfff", mana: ["U"] },
  night: { name: "Mire", line: "Violet wisps rise from a pool of black water.", tint: "#c999ff", mana: ["B"] },
  cinder: { name: "Firebrand", line: "Hot embers lift from forked flames.", tint: "#ff8245", mana: ["R"] },
  grove: { name: "Wildwood", line: "Ivy unfurls through a spray of bark.", tint: "#9dec79", mana: ["G"] },
  gear: { name: "Clockwork", line: "Brass and steel teeth slide apart.", tint: "#b8e3ff", mana: ["C"] },
  dawn: { name: "Solstice", line: "Firelight cuts through a rising tide.", tint: "#ffcb99", mana: ["R","U","W"] },
  dusk: { name: "Night garden", line: "Vines curl around pools of amethyst.", tint: "#dcafff", mana: ["B","G"] },
  shatter: { name: "Shatter", line: "Amber splinters and ruptured stone.", tint: "#f4a64d", mana: ["R","C"] },
  frost: { name: "Frost", line: "Crystalline shards rise from a frozen wave.", tint: "#9de6ff", mana: ["U","C"] },
} as const;
export type ArrivalStyle = keyof typeof entries;
export const arrivalStyles = Object.keys(entries) as ArrivalStyle[];

// Apply after projection. Leave the permanent's colors, weight and timing
// evidence untouched for the rest of the UI.
export function styleLanding(landing: Landing, style: ArrivalStyle): Landing {
  if (style === "neutral" || landing.kind === "land") return landing;
  const { mana, tint } = entries[style];
  return { ...landing, mana: [...mana] as Mana[], tint };
}

export function useArrivalAppearance(preset?: ArrivalStyle) {
  const [override, setOverride] = useState<ArrivalStyle>();
  const [style, setStyle] = useState<ArrivalStyle>(() => {
    try {
      const saved = window.localStorage.getItem(preferenceKey);
      return arrivalStyles.find(option => option === saved) ?? "neutral";
    } catch { return "neutral"; }
  });
  return {
    style: preset ? override ?? preset : style,
    select(next: ArrivalStyle) {
      if (preset) return setOverride(next);
      setStyle(next);
      try { window.localStorage.setItem(preferenceKey, next); } catch { /* Presentation can stay local to this tab. */ }
    },
  };
}
