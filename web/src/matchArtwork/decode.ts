import { useLayoutEffect } from "react";
import { previewHeaders, retainPacks } from "./opaquePrints";
import { request } from "../api.ts";
import { readArtworkPreview, type ArtworkPreviewWidth } from "../artworkPreview.ts";
import { queueArtwork } from "../cardArtworkPreload.ts";
import { type Asset, type ImagePayload, type Preload, type ReadScope, type VisibleFace, keyFor, previewAsset } from "./types.ts";

// Keep warmup compressed. Decode only a print in use, once even when the
// board, the lifted card and the reader all acquire it in the same frame.
// Release the transient Image after decoding. Never pin the entire pack's
// uncompressed pixels to a match-long cache.
const decoding = new WeakMap<Asset, Promise<void>>();
export const decoded = new WeakSet<Asset>();
export async function preparePrint(asset: Asset) {
  let pending = decoding.get(asset);
  if (!pending) {
    const image = new Image();
    image.src = asset.src;
    pending = image.decode().then(() => { decoded.add(asset); }, error => {
      decoding.delete(asset);
      throw error;
    });
    decoding.set(asset, pending);
  }
  await pending;
  return asset;
}

// A short-lived handoff from the lobby. Only reuse a face after the game
// returns the same authorized immutable revision path, appearance and width.
const lobbyPrints = new Map<string, Asset>();
let expiry: number | undefined;
let lobbyScope = "";
type Warmup = { scope: string; game?: string; release: () => void };
let warming: Warmup | undefined;

// Claim the same room's work in the layout phase, before the departing
// lobby releases its passive effects. Never infer card visibility here.
export function useLobbyPrintHandoff(room: string, guest: string, game: string, enabled: boolean) {
  useLayoutEffect(() => {
    const job = warming;
    if (!enabled || !job || job.scope !== JSON.stringify([room, guest])) return;
    job.game = game;
    const timeout = window.setTimeout(job.release, 15_000);
    return () => {
      window.clearTimeout(timeout);
      job.release();
    };
  }, [room, guest, game, enabled]);
}

export function takeLobbyPrints(game: string) {
  if (!warming || warming.game !== game) return;
  warming.release();
  const claimed = new Map(lobbyPrints);
  lobbyPrints.clear();
  return claimed;
}

// The room and match return the same authorized list of full prints.
// Classic renders the normal preview. Preserve every face, token key and
// printing coordinate, changing only the image variant and preview width.
export function rendererPreload(manifest: Preload, tabletop: boolean): Preload {
  if (tabletop) return manifest;
  return {
    ...manifest,
    originals: (manifest.originals ?? []).map(url => url.replace("?size=png&", "?size=normal&").replace("&preview_width=976", "")),
    faces: manifest.faces.map(face => ({ ...face, preview_width: 488 })),
  };
}

export function warmLobbyPrints(room: string, guest: string, tabletop = true) {
  const controller = new AbortController();
  const { signal } = controller;
  let cancel: (() => void) | undefined;
  let releasePacks: (() => void) | undefined;
  warming?.release();
  window.clearTimeout(expiry);
  const scope = JSON.stringify([room, guest]);
  const job: Warmup = { scope, release() {
    if (warming !== job) return;
    warming = undefined;
    controller.abort();
    cancel?.();
    releasePacks?.();
    expiry = window.setTimeout(() => lobbyPrints.clear(), 60_000);
  } };
  warming = job;
  if (lobbyScope !== scope) lobbyPrints.clear();
  lobbyScope = scope;
  const path = "/api/v1/rooms/" + encodeURIComponent(room) + "/artwork/preload";
  void request<Preload>(path, { signal, headers: previewHeaders(tabletop) })
    .then(async result => {
      if (signal.aborted) return;
      const manifest = rendererPreload(result, tabletop);
      if (tabletop) releasePacks = retainPacks(path, result.sealed);
      // Queue the exact renderer URLs. A new seat need not download an
      // already-authorized revision again, even when readiness toggles.
      cancel = queueArtwork(manifest.originals);
      const faces = new Map(manifest.faces.map(face => [keyFor(face), face]));
      for (const key of lobbyPrints.keys()) if (!faces.has(key)) lobbyPrints.delete(key);
      const missing = [...faces.values()].filter(face => !lobbyPrints.has(keyFor(face)));
      const limit = 64 * 1024 * 1024;
      let bytes = [...lobbyPrints.values()].reduce((total, asset) => total + asset.src.length, 0);
      let index = 0;
      async function worker() {
        while (!signal.aborted && index < missing.length && bytes < limit) {
          const face = missing[index++];
          const width = face.preview_width ?? 488;
          try {
            const deadline = AbortSignal.any([signal, AbortSignal.timeout(20_000)]);
            const payload = await readArtworkPreview<ImagePayload>(face.path, deadline, width);
            const asset = previewAsset(payload, face.asset, width);
            if (!signal.aborted && asset && asset.asset === face.asset && bytes + asset.src.length <= limit) {
              bytes += asset.src.length;
              await preparePrint(asset);
              if (!signal.aborted) lobbyPrints.set(keyFor(face), asset);
            }
          } catch { /* The match can retry individual faces. */ }
        }
      }
      await Promise.all([worker(), worker()]);
    }).catch(() => { /* Warmup must never prevent a match from starting. */ });
  return () => { if (!job.game) job.release(); };
}

// The current player's own approved deck is known before play. Only reuse
// its exact face once the object itself is visible. Other players' reveals
// still require their own reference-specific response.
export function authorizedPrint(scope: ReadScope, face: VisibleFace, identity: string, key: string, width: ArtworkPreviewWidth) {
  const owner = scope.tabletop && width === 976 && !scope.checkingStatus && !face.token && !face.ownHand
    && scope.viewer === "pilot:" + face.seat
    && scope.approvedSeats.includes(face.seat) && scope.manifestReady;
  const pack = face.fromPack || owner || (face.token && width === 488) ? scope.packed(face) : undefined;
  return pack && pack.width >= width && decoded.has(pack) ? pack : scope.loaded(identity, key, width);
}
