import { useLayoutEffect } from "react";
import { beginGuestSession, browserTabId, resetEditorSession } from "../api/client.ts";
import type { SessionRestore } from "../api/endpoints.ts";
import { parseLobbyRoute } from "../lobbyRoutes";
import { clearDiscordReturn } from "../tabletop/discordReturn";

const ownerKey = "np:active-profile";
const interruptedOwnerKey = "np:interrupted-profile";
const presence = "np:account-view:";
const sessionPrefixes = [
  "commander-invite:", "quorune:trigger-response:", "quorune:scheduled-concession:",
  "quorune:deck-selection:v1:", "quorune:table-settings-draft:", "null-priority:template-selection:",
  "np:chapter:v6:", "np:lesson:free:", "np:priority:v1:",
];

function clearTab() {
  clearDiscordReturn();
  resetEditorSession();
  for (const key of Object.keys(sessionStorage)) {
    if (key === ownerKey || key === interruptedOwnerKey || key === "commander-room" || sessionPrefixes.some(prefix => key.startsWith(prefix))) {
      sessionStorage.removeItem(key);
    }
  }
}

function clearLocal(owner: string, preserveDrafts = false) {
  const exact = [
    "quorune:codex-deck-advice:", "quorune:open-to-invites:", "quorune-table-colors:",
    "null-priority:hand-width-manual:", "np:analytics:v1:", "np:tabletop:v1:",
    "np:meridian:sleeve:1:", "np:grove-watcher:",
  ].map(prefix => prefix + owner);
  const prefixes = [
    "quorune:muted-table-emotes:", "np:board:v1:", "np:tutorials:1:",
  ].map(prefix => prefix + owner + ":");
  if (!preserveDrafts) prefixes.push("quorune:deck-draft:v1:" + owner + ":");
  prefixes.push("np:meridian:looks:1:[" + JSON.stringify(owner) + ",");
  try {
    for (const key of Object.keys(localStorage)) {
      if (exact.includes(key) || prefixes.some(prefix => key.startsWith(prefix))) localStorage.removeItem(key);
    }
  } catch { /* Storage may be disabled. Never block server logout on a cache. */ }
}

// A rejected boot request doesn't establish a logout or an account change.
// Keep owner-scoped edits off screen until an authenticated response identifies
// the player. Another player in this tab must never inherit them.
export function interruptProfile() {
  const previous = sessionStorage.getItem(ownerKey) ?? sessionStorage.getItem(interruptedOwnerKey);
  clearTab();
  if (previous) {
    clearLocal(previous, true);
    sessionStorage.setItem(interruptedOwnerKey, previous);
  }
}

// A public profile ID scopes cleanup only. Only the HttpOnly cookie authenticates.
export function setProfile(owner?: string) {
  const previous = sessionStorage.getItem(ownerKey) ?? sessionStorage.getItem(interruptedOwnerKey);
  sessionStorage.removeItem(interruptedOwnerKey);
  if (previous && previous !== owner) clearLocal(previous);
  if (!owner || (previous && previous !== owner)) clearTab();
  if (owner) sessionStorage.setItem(ownerKey, owner);
  return Boolean(owner && previous && previous !== owner);
}

function channel() {
  try { return new BroadcastChannel(presence); } catch { return null; }
}

async function openViews(selector: string) {
  if (navigator.locks?.query) {
    try {
      const { held } = await navigator.locks.query();
      const active = held?.filter(lock => lock.name?.startsWith(presence)) ?? [];
      return { active: active.length > 0, duplicate: active.some(lock => lock.name === presence + selector) };
    } catch { /* Fall back to a non-identifying presence message. */ }
  }
  const bus = channel();
  if (!bus) return { active: Boolean(window.opener), duplicate: Boolean(window.opener) };
  const active = await new Promise<boolean>(resolve => {
    bus.onmessage = event => { if (event.data === "open") resolve(true); };
    bus.postMessage("probe");
    window.setTimeout(() => resolve(false), 100);
  });
  bus.close();
  return { active, duplicate: active && Boolean(window.opener) };
}

export const guestReturnEnabled = import.meta.env.VITE_GUEST_RETURN === "1";

// Two new tabs may both observe zero active views before either /me finishes.
// Hold the first opening until its normal account presence takes over.
let releaseOpening: (() => void) | undefined;
export function finishOpening() {
  releaseOpening?.();
  releaseOpening = undefined;
  window.removeEventListener("pagehide", finishOpening);
}

function reserveOpening() {
  if (!navigator.locks?.request) return true;
  return new Promise<boolean>(resolve => {
    void navigator.locks.request("np:account-opening", { ifAvailable: true }, async lock => {
      if (!lock) return resolve(false);
      // A previous opener could have finished while we waited for this callback.
      if ((await openViews(browserTabId())).active) return resolve(false);
      const lifetime = new Promise<void>(release => { releaseOpening = release; });
      window.addEventListener("pagehide", finishOpening, { once: true });
      resolve(true);
      await lifetime;
    }).catch(() => resolve(false));
  });
}

let startup: Promise<SessionRestore> | undefined;
export function restoreOnBoot() {
  // Decide once, before even the public system request creates a tab selector.
  return startup ??= (async (): Promise<SessionRestore> => {
    const existing = sessionStorage.getItem("commander-browser-tab");
    const views = await openViews(browserTabId());
    if (views.duplicate) {
      // A duplicated tab can inherit the source tab's selector and room.
      clearTab();
      beginGuestSession();
    }
    if (existing !== null || views.duplicate) return false;
    // Only a fresh tab may ask the server to check a remembered notice recipient.
    const route = parseLobbyRoute(window.location.hash);
    if (route.kind === "invitation" || route.kind === "friend-request") return `${route.kind}:${route.id}`;
    // A direct solo link should use the same remembered sign-in as a cold
    // launch. The server validates it. Existing/duplicated tabs above remain
    // isolated, and ordinary table tabs can still sign in as different seats.
    if (route.kind === "local-ai" || route.kind === "campaign") return true;
    if (views.active) return false;
    return guestReturnEnabled ? reserveOpening() : true;
  })();
}

export function useAccountView(owner?: string) {
  useLayoutEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) window.location.reload(); };
    window.addEventListener("pageshow", restore);
    if (!owner) return () => window.removeEventListener("pageshow", restore);
    const bus = channel();
    if (bus) bus.onmessage = event => { if (event.data === "probe") bus.postMessage("open"); };
    let release!: () => void;
    const lifetime = new Promise<void>(resolve => { release = resolve; });
    void navigator.locks?.request(presence + browserTabId(), () => {
      finishOpening();
      return lifetime;
    }).catch(finishOpening);
    const close = () => { release(); bus?.close(); };
    window.addEventListener("pagehide", close);
    return () => {
      close();
      window.removeEventListener("pagehide", close);
      window.removeEventListener("pageshow", restore);
    };
  }, [owner]);
}
