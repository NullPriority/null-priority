import { makeTableReturn, parseTableReturn, resolveTableReturn } from "./tableReturn.ts";
import { rendererForPath, tableRendererMode } from "./tabletopRoute.ts";

const key = "quorune:discord-return:v2";
const legacyKey = "quorune:discord-return-route";
const callbackErrors = new Set(["unavailable", "invalid", "expired", "canceled", "provider", "account", "conflict"]);

export function clearDiscordReturn() {
  try {
    sessionStorage.removeItem(key);
    sessionStorage.removeItem(legacyKey);
  } catch {
    // Disabled storage leaves the ordinary entry path available.
  }
}

export function storeDiscordReturn() {
  clearDiscordReturn();
  try {
    const mode = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER);
    const record = makeTableReturn(rendererForPath(window.location.pathname, mode), window.location.hash,
      Date.now(), crypto.randomUUID());
    sessionStorage.setItem(key, JSON.stringify(record));
  } catch {
    // Authentication does not require presentation preferences.
  }
}

export function applyDiscordReturn(linked: boolean, tabletopEnabled: boolean) {
  let raw: string | null = null;
  let legacy: string | null = null;
  try {
    raw = sessionStorage.getItem(key);
    legacy = sessionStorage.getItem(legacyKey);
  } catch {
    return;
  }
  clearDiscordReturn();
  const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
  if (navigation?.type === "back_forward") return;
  const query = new URLSearchParams(window.location.search);
  const error = query.get("discord_error") ?? query.get("auth_error");
  const status = error && callbackErrors.has(error) ? "failure" : linked ? "linked" : "unverified";
  const now = Date.now();
  const pending = parseTableReturn(raw, now)
    ?? (raw === null && legacy ? makeTableReturn("classic", legacy, now, "legacy") : null);
  const route = resolveTableReturn(pending, window.location, status, tabletopEnabled);
  if (route) window.history.replaceState(window.history.state, "", route);
}
