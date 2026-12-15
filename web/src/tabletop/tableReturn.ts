import { parseLobbyRoute } from "../lobbyRoutes.ts";
import { rendererPath } from "./tabletopRoute.ts";
import type { TableRenderer } from "../table/session/tablePort";

const lifetime = 10 * 60 * 1000;

export type TableReturn = Readonly<{
  version: 1;
  renderer: TableRenderer;
  hash: string;
  createdAt: number;
  attempt: string;
}>;

function validatedHash(hash: string): string | null {
  if (!hash) return "";
  if (hash.length > 630 || /[\u0000-\u0020\\]/.test(hash)) return null;
  const route = parseLobbyRoute(hash);
  if (route.kind === "lobby") return null;
  if (route.kind !== "replay-playlists") return hash;
  if (!route.chapterLink) return "#/replay-playlists";
  if (parseLobbyRoute(route.chapterLink).kind !== "replay-chapter") return null;
  return "#/replay-playlists?" + new URLSearchParams({ chapter: route.chapterLink });
}

export function makeTableReturn(renderer: TableRenderer, hash: string, now: number, attempt: string): TableReturn {
  return { version: 1, renderer, hash: validatedHash(hash) ?? "", createdAt: now, attempt };
}

export function parseTableReturn(raw: string | null, now: number): TableReturn | null {
  if (!raw) return null;
  try {
    const value: Partial<TableReturn> | null = JSON.parse(raw);
    if (!value || value.version !== 1 || (value.renderer !== "classic" && value.renderer !== "tabletop")
      || typeof value.createdAt !== "number" || !Number.isFinite(value.createdAt)
      || value.createdAt > now || now - value.createdAt > lifetime
      || typeof value.hash !== "string" || typeof value.attempt !== "string"
      || !/^[a-f0-9-]{36}$/i.test(value.attempt)) return null;
    const hash = validatedHash(value.hash);
    if (hash === null) return null;
    return { version: 1, renderer: value.renderer, hash, createdAt: value.createdAt, attempt: value.attempt };
  } catch {
    return null;
  }
}

export function resolveTableReturn(
  pending: TableReturn | null,
  landing: Readonly<{ pathname: string; hash: string; search: string }>,
  result: "linked" | "failure" | "unverified",
  tabletopEnabled: boolean,
): string | null {
  if (!pending || landing.pathname !== "/" || validatedHash(landing.hash) || result === "unverified") return null;
  const renderer = tabletopEnabled ? pending.renderer : "classic";
  return rendererPath(renderer) + landing.search + pending.hash;
}
