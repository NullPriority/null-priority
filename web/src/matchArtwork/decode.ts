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
export const lobbyPrints = new Map<string, Asset>();
let expiry: number | undefined;

export function warmLobbyPrints(room: string) {
  const controller = new AbortController();
  const { signal } = controller;
  let cancel: (() => void) | undefined;
  window.clearTimeout(expiry);
  lobbyPrints.clear();
  void request<Preload>("/api/v1/rooms/" + encodeURIComponent(room) + "/artwork/preload", { signal })
    .then(async manifest => {
      if (signal.aborted) return;
      cancel = queueArtwork(manifest.originals);
      let index = 0;
      let bytes = 0;
      async function worker() {
        while (!signal.aborted && index < manifest.faces.length && bytes < 64 * 1024 * 1024) {
          const face = manifest.faces[index++];
          const width = face.preview_width ?? 488;
          try {
            const payload = await readArtworkPreview<ImagePayload>(face.path, signal, width);
            const asset = previewAsset(payload, face.asset, width);
            if (!signal.aborted && asset && asset.asset === face.asset) {
              bytes += asset.src.length;
              await preparePrint(asset);
              if (!signal.aborted) lobbyPrints.set(keyFor(face), asset);
            }
          } catch { /* The match can retry individual faces. */ }
        }
      }
      await Promise.all([worker(), worker()]);
    }).catch(() => { /* Warmup must never prevent a match from starting. */ });
  return () => {
    controller.abort();
    cancel?.();
    expiry = window.setTimeout(() => lobbyPrints.clear(), 60_000);
  };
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
