import type { LegalAction } from "../generated/protocol.ts";
import { guideHeight, perspectivePoint, type BoardLayout, type Size } from "./scene/boardLayout.ts";
import { isCardDropAction } from "../tablePresentation.ts";

export function releaseLabel(actions: readonly LegalAction[]) {
  const offers = actions.filter(isCardDropAction);
  if (!offers.length) return undefined;
  if (offers.length > 1) return "Release to choose";
  if (offers[0].action === "play_land") return "Release to play";
  return offers[0].action === "cast" ? "Release to cast" : "Release to activate";
}

// Keep the outline and hit region on the plane occupied by the board guides.
export function dropOutline(layout: BoardLayout, size: Size, perspective: boolean) {
  const local = layout.seats.find(row => row.local && !row.seat.retiring);
  if (!local) return;
  const seats = layout.seats.filter(row => !row.seat.retiring);
  const left = Math.min(...seats.map(row => row.x)) + 3;
  const right = Math.max(...seats.map(row => row.x + row.width)) - 3;
  const top = Math.min(...seats.map(row => row.header.y + row.header.height)) + 3;
  const bottom = local.y + local.height - 3;
  if (right <= left || bottom <= top) return;
  return [[left, top], [right, top], [right, bottom], [left, bottom]].map(([x, y]) => {
    const point = perspective ? perspectivePoint({ x, y }, size, guideHeight) : { x, y };
    return point.x + "," + point.y;
  }).join(" ");
}

// Captured pointer events are addressed to the stationary hand slot. Test the
// current point against the same visible surface for preview and release.
export function overPlayArea(doc: Document, x: number, y: number) {
  const hit = doc.elementFromPoint(x, y);
  if (!hit || hit.closest("[data-fan-occluder], [data-fan-entry], [data-zone-offer], dialog")) return false;
  if (hit.closest("[data-zone-well], [data-seat-target], [data-meridian-plinth], [data-tableau-ref], [data-compact-stack], [data-fan-navigation]")) return false;
  if (hit.closest("button") && !hit.closest("[data-scene-key]:not([data-zone-well])")) return false;
  const surface = hit.closest('[data-testid="meridian-field"]');
  const region = surface?.querySelector<SVGPolygonElement>("[data-hand-drop-region]");
  const screen = region?.getScreenCTM();
  if (!region || !screen) return false;
  // The WebGL canvas may win hit testing inside a transparent zone anchor.
  for (const well of surface!.querySelectorAll("[data-zone-well]")) {
    const rect = well.getBoundingClientRect();
    if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) return false;
  }
  return region.isPointInFill(new DOMPoint(x, y).matrixTransform(screen.inverse()));
}
