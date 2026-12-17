import { createContext, useContext, useState, type ReactNode } from "react";
import { request } from "./api";
import { artworkPath, selectedImage, type ArtworkWorkspace } from "./deckArtworkWorkspace";
import { readArtworkPreview, type ArtworkPixels, type ArtworkPreviewWidth } from "./artworkPreview";

// The deck library is keyed to the signed-in guest. No private bytes go to
// storage, or into a cache shared between accounts or public share links.
function createSession() {
  const workspaces = new Map<string, { until: number; value: Promise<ArtworkWorkspace> }>();
  const previews = new Map<string, { value: Promise<ArtworkPixels>; size: number }>();
  let bytes = 0;

  function read(deck: string) {
    const hit = workspaces.get(deck);
    if (hit && hit.until > Date.now()) return hit.value;
    const value = request<ArtworkWorkspace>(artworkPath(deck), { cache: "no-store" });
    workspaces.delete(deck);
    workspaces.set(deck, { value, until: Date.now() + 45000 });
    if (workspaces.size > 4) workspaces.delete(workspaces.keys().next().value!);
    void value.catch(() => { if (workspaces.get(deck)?.value === value) workspaces.delete(deck); });
    return value;
  }

  function preview<T extends ArtworkPixels>(url: string, signal?: AbortSignal, width: ArtworkPreviewWidth = 976): Promise<T> {
    // Only approved, immutable face URLs can be reused. Draft URLs can
    // acquire new pixels and are fetched fresh.
    if (!url.startsWith("/api/v1/me/decks/") || !url.includes("/revisions/")) {
      return readArtworkPreview<T>(url, signal, width);
    }
    const hit = previews.get("976:" + url) ?? previews.get(width + ":" + url);
    if (hit) return hit.value as Promise<T>;
    const key = width + ":" + url;
    const value = readArtworkPreview<T>(url, undefined, width);
    const item = { value, size: 0 };
    previews.set(key, item);
    void value.then(pixels => {
      if (previews.get(key) !== item) return;
      item.size = (pixels.webp ?? pixels.png ?? "").length;
      if (!item.size) { previews.delete(key); return; }
      bytes += item.size;
      while (bytes > 32 * 1024 * 1024 || previews.size > 96) {
        const first = previews.keys().next().value!;
        bytes -= previews.get(first)!.size;
        previews.delete(first);
      }
    }, () => { if (previews.get(key) === item) previews.delete(key); });
    return value;
  }

  async function preload(deck: string) {
    const workspace = await read(deck);
    const active = workspace.revisions.find(r => r.id === workspace.selected_revision);
    if (!active) return;
    for (const face of active.faces.slice(0, 6)) {
      if (!workspaces.has(deck)) break;
      const url = artworkPath(deck) + selectedImage(active.id, face.oracle, face.face);
      await preview(url).catch(() => undefined);
    }
  }
  return { read, preload, preview,
    invalidate(deck: string) { workspaces.delete(deck); },
    remember(deck: string, data: ArtworkWorkspace) {
      workspaces.set(deck, { value: Promise.resolve(data), until: Date.now() + 45000 });
    },
  };
}

const Session = createContext<ReturnType<typeof createSession> | null>(null);
export function ArtworkSession({ children }: { children: ReactNode }) {
  const [value] = useState(createSession);
  return <Session.Provider value={value}>{children}</Session.Provider>;
}
export function useArtworkSession() {
  const shared = useContext(Session);
  const [fallback] = useState(createSession);
  return shared ?? fallback;
}
