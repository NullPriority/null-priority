import type { SystemColors } from "../account/systemColors";
import type { TableColors, TablePreferences } from "../tablePreferences";
import type { CodexDeckInput } from "./types.ts";
import { errorMessage, triggerBlobDownload } from "../browserUtils.ts";

export { errorMessage, triggerBlobDownload };

type AccountPreferences = Partial<TablePreferences> & { systemColors?: SystemColors };

export type TablePreferenceChanges = {
  preferences?: AccountPreferences;
  colors?: TableColors;
};
export type PlayerTableSettings = {
  guest_id: string;
  preferences: AccountPreferences | null;
  colors: TableColors | null;
};

const TAB_STORAGE_KEY = "commander-browser-tab";

function newTabId(): string {
  return crypto.randomUUID().replaceAll("-", "");
}

export function browserTabId(): string {
  const existing = sessionStorage.getItem(TAB_STORAGE_KEY);
  if (existing && /^[0-9a-f]{32}$/.test(existing)) return existing;
  const created = newTabId();
  sessionStorage.setItem(TAB_STORAGE_KEY, created);
  return created;
}

let currentDeckEditorInstance: string | undefined;
export function deckEditorHeaders(): { "X-Deck-Editor-Instance": string } {
  if (!currentDeckEditorInstance) {
    const storageKey = "quorune:deck-editor-instance";
    const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
    // A reload resumes jobs. A newly opened or duplicated tab starts independently.
    const previous = navigation?.type === "reload" ? sessionStorage.getItem(storageKey) : null;
    currentDeckEditorInstance = previous && /^[0-9a-f]{32}$/.test(previous) ? previous : newTabId();
    sessionStorage.setItem(storageKey, currentDeckEditorInstance);
  }
  return { "X-Deck-Editor-Instance": currentDeckEditorInstance };
}

export function resetEditorSession() {
  currentDeckEditorInstance = undefined;
  sessionStorage.removeItem("quorune:deck-editor-instance");
}

export function beginGuestSession(): void {
  resetEditorSession();
  // A duplicated/incognito tab may inherit sessionStorage. Rotating before an
  // explicit login guarantees that this page selects its own HttpOnly cookie.
  sessionStorage.setItem(TAB_STORAGE_KEY, newTabId());
}

function csrfToken(): string {
  const cookies = document.cookie.split(";").map((value) => value.trim());
  const port = window.location.port;
  const scopedCookie = port
    ? cookies.find((value) => value.startsWith("commander_csrf_" + port + "="))
    : undefined;
  const row = scopedCookie ?? cookies.find((value) => value.startsWith("commander_csrf="));
  return row ? decodeURIComponent(row.split("=", 2)[1]) : "";
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(
    message: string,
    status: number,
    detail: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function roomJoinRequestPending(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 409 && error.detail !== null
    && typeof error.detail === "object" && "code" in error.detail && error.detail.code === "room_join_approval_requested";
}

function requestResponse(path: string, init: RequestInit) {
  const method = (init.method ?? "GET").toUpperCase();
  return fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(method !== "GET" ? { "X-CSRF-Token": csrfToken() } : {}),
      "X-Commander-Tab": browserTabId(),
      ...(init.headers ?? {}),
    },
  });
}

export async function requestProfileImage(path: string, signal: AbortSignal): Promise<Blob> {
  const response = await requestResponse(path, { signal, mode: "same-origin", redirect: "error", cache: "no-store" });
  if (!response.ok || response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "image/webp") {
    throw new ApiError("Couldn’t load the profile image.", response.status, null);
  }
  return response.blob();
}

export async function requestSealedPack(path: string, handle: string, signal: AbortSignal) {
  const response = await requestResponse(path + "?bundle=" + encodeURIComponent(handle), {
    signal, mode: "same-origin", redirect: "error", cache: "no-store", priority: "low",
    headers: { "X-Commander-Preload": "sealed-v1" },
  });
  if (!response.ok || response.headers.get("Content-Type") !== "application/octet-stream") {
    throw new ApiError("Preview pack unavailable.", response.status, null);
  }
  return response;
}

export async function requestImage(path: string, signal: AbortSignal): Promise<Blob> {
  const response = await requestResponse(path, { signal, cache: "no-store" });
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith("image/")) {
    throw new ApiError("Couldn’t load the preview.", response.status, null);
  }
  return response.blob();
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await requestResponse(path, init);
  let payload: { detail?: unknown };
  try {
    payload = (await response.json()) as { detail?: unknown };
  } catch {
    throw new ApiError(
      response.ok ? "The server returned an unreadable response." : `Request failed: ${response.status}`,
      response.status, null,
    );
  }
  if (!response.ok) {
    const detail = payload?.detail;
    const message = typeof detail === "string"
      ? detail
      : detail && typeof detail === "object" && "message" in detail
        ? String((detail as { message: unknown }).message)
        : `Request failed: ${response.status}`;
    throw new ApiError(message, response.status, detail);
  }
  return payload as T;
}

export function requestJson<T>(
  path: string, method: "POST" | "PUT" | "PATCH", payload: unknown,
  init: Omit<RequestInit, "method" | "body"> = {},
): Promise<T> {
  return request<T>(path, { method, body: JSON.stringify(payload), ...init });
}

export async function waitForDeckAdvice<T>(jobId: string, signal?: AbortSignal): Promise<T> {
  const path = "/api/v1/me/deck-editor/codex/jobs/" + encodeURIComponent(jobId);
  while (true) {
    signal?.throwIfAborted();
    await new Promise<void>((resolve, reject) => {
      const abort = () => {
        window.clearTimeout(timer);
        reject(signal?.reason);
      };
      const timer = window.setTimeout(() => {
        signal?.removeEventListener("abort", abort);
        resolve();
      }, 1500);
      signal?.addEventListener("abort", abort, { once: true });
    });
    const result = await request<{ status: "pending" } | { status: "complete"; result: T }>(
      path, { signal, cache: "no-store" },
    );
    if (result.status === "complete") return result.result;
  }
}

export async function requestDeckAdvice<T>(purpose: "review" | "primer", draft: CodexDeckInput, signal?: AbortSignal): Promise<T> {
  const response = await requestJson<T | { job_id: string }>(
    "/api/v1/me/deck-editor/codex/" + purpose, "POST", draft, { signal, headers: { ...deckEditorHeaders(), Prefer: "respond-async" } },
  );
  return typeof response === "object" && response !== null && "job_id" in response && typeof response.job_id === "string"
    ? waitForDeckAdvice<T>(response.job_id, signal)
    : response as T;
}

export async function downloadDeckArtworkArchive(path: string) {
  const response = await fetch(path, { credentials: "include", cache: "no-store", headers: { "X-Commander-Tab": browserTabId() } });
  if (!response.ok) throw new ApiError("Could not download this deck’s artwork.", response.status, null);
  const filename = /filename="?(deck-artwork-[0-9a-f]{32}\.zip)/i.exec(response.headers.get("content-disposition") ?? "")?.[1]
    ?? "deck-artwork.zip";
  triggerBlobDownload(await response.blob(), filename, 30_000);
}

export function streamUrl(gameId: string): string {
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${location.host}/api/v1/games/${gameId}/stream`;
}

export function streamProtocols(): string[] {
  return [`commander.tab.${browserTabId()}`];
}
