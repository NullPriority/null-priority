export type ArtworkRulesTreatment = "paper" | "glass" | "over-art";

import type { CSSProperties } from "react";

export type ArtworkCrop = { x: number; y: number; zoom: number };

export const DEFAULT_ARTWORK_CROP: ArtworkCrop = { x: 50, y: 50, zoom: 100 };

export function artworkCropStyle(crop?: ArtworkCrop): CSSProperties | undefined {
  if (!crop) return undefined;
  const position = crop.x + "% " + crop.y + "%";
  const clipped = 1 - 100 / crop.zoom;
  return {
    objectFit: "cover", objectPosition: position, transformOrigin: position, scale: String(crop.zoom / 100),
    clipPath: "inset(" + [crop.y, 100 - crop.x, 100 - crop.y, crop.x]
      .map((edge) => (edge * clipped).toFixed(4) + "%").join(" ") + ")",
  };
}

export type ArtworkFrameSpec = {
  template: "enamel";
  edge: string;
  metal: string;
  inlay: string;
  paper: string;
  rules: ArtworkRulesTreatment;
};

/** Read an optional, portable frame line from a saved artwork brief. */
export function artworkFrameFromBrief(brief: string | null | undefined): ArtworkFrameSpec | undefined {
  const frame = brief?.match(/^Frame template:[ \t]*enamel[ \t]+(#[\da-f]{6})[ \t]+(#[\da-f]{6})[ \t]+(#[\da-f]{6})[ \t]+(#[\da-f]{6})[ \t]*$/im);
  if (!frame) return undefined;
  const [, edge, metal, inlay, paper] = frame;
  const treatment = brief?.match(/^Rules treatment:[ \t]*(paper|glass|over-art)[ \t]*$/im)?.[1]?.toLowerCase();
  const rules = treatment === "glass" || treatment === "over-art" ? treatment : "paper";
  return { template: "enamel", edge, metal, inlay, paper, rules };
}
