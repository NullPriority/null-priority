import { useState } from "react";

const preferenceKey = "null-priority-meridian-arrival-style";

export const arrivalStyles = ["neutral", "shatter", "frost"] as const;
export type ArrivalStyle = typeof arrivalStyles[number];

export function useArrivalAppearance() {
  const [style, setStyle] = useState<ArrivalStyle>(() => {
    try {
      const saved = window.localStorage.getItem(preferenceKey);
      return arrivalStyles.find(option => option === saved) ?? "neutral";
    } catch { return "neutral"; }
  });
  return {
    style,
    select(next: ArrivalStyle) {
      setStyle(next);
      try { window.localStorage.setItem(preferenceKey, next); } catch { /* Presentation can stay local to this tab. */ }
    },
  };
}
