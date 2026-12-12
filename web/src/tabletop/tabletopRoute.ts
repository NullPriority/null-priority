import type { TableRenderer } from "../table/session/tablePort";

export const TABLETOP_PATH = "/tabletop";
export type TableRendererMode = "meridian" | "classic" | "dual";

export function tableRendererMode(enabled?: string, dualRenderer?: string): TableRendererMode {
  if (enabled === "0") return "classic";
  return dualRenderer === "1" ? "dual" : "meridian";
}

export function rendererForPath(path: string, mode: TableRendererMode): TableRenderer {
  if (mode === "meridian") return "tabletop";
  return mode === "dual" && (path === TABLETOP_PATH || path === TABLETOP_PATH + "/") ? "tabletop" : "classic";
}

export function rendererPath(renderer: TableRenderer): string {
  return renderer === "tabletop" ? TABLETOP_PATH : "/";
}
