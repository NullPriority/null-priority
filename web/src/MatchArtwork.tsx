import { createContext, type ReactNode, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { request } from "./api";
import { readArtworkPreview, type ArtworkPixels, type ArtworkPreviewWidth } from "./artworkPreview";
import type { ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkCrop, ArtworkFrameSpec } from "./artwork-frame";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { localCastOrigin, spellPrintDestination, tableauSpells } from "./tabletop/motion/cardTravel";
import { planStackCues } from "./tabletop/motion/planStackMotion";
import { queueArtwork } from "./cardArtworkPreload";

type Status = {
  active: boolean; epoch: number; owner_revision?: string; public_version?: string;
  saved_version?: string; approved_seats?: string[];
};
type Choice = { deck: string; id: string; name: string };
type OwnChoices = { choices: Choice[]; selected: string | null; default_revision?: string | null; original?: boolean };
const SAVED_ARTWORK = "saved";
type Asset = { width: ArtworkPreviewWidth; asset: string; src: string; card: ArtworkFace; frame?: ArtworkFrameSpec };
// null permits the ordinary print. An expired reference or failed read
// makes no such statement about the underlying card.
type PrintRead = Asset | null | "unconfirmed";
type CachedAsset = { image: Asset; readOrder: number; face: VisibleFace };
type VisibleFace = { face: number; seat: string; oracle: string; token?: string; fromPack?: boolean; publicTop?: boolean; ownHand?: boolean; sourceRef?: string; printing?: string; exposure?: number };
type PreloadFace = { seat: string; oracle: string; face: number; asset: string; path: string; token_key?: string; preview_width?: ArtworkPreviewWidth };
type Preload = { version: string | null; faces: PreloadFace[]; originals: string[] };
type PackedArtwork = {
  faces: Map<string, PreloadFace>;
  images: Map<string, Asset>;
  byAsset: Map<string, Asset>;
  pending: Map<string, Promise<void>>;
  prioritize?: (key: string) => void;
};
type ImagePayload = ArtworkPixels & {
  asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop; missing?: boolean;
};
type ReadScope = {
  path: string;
  active: boolean;
  epoch: number;
  revision: number;
  viewer: string;
  tabletop: boolean;
  stream: number;
  visibleFaces: ReadonlyMap<string, VisibleFace>;
  previousPrint: (reference: string, width: ArtworkPreviewWidth) => Asset | null | undefined;
  ownerRevision?: string;
  publicVersion?: string;
  savedVersion?: string;
  approvedSeats: readonly string[];
  checkingStatus: boolean;
  manifestReady: boolean;
  packed: (face: VisibleFace) => Asset | undefined;
  loaded: (identity: string, cacheKey: string, width?: ArtworkPreviewWidth) => Asset | undefined;
  load: (reference: string, face: VisibleFace, identity: string, cacheKey: string,
    version: string, width?: ArtworkPreviewWidth) => Promise<PrintRead>;
  update: (status: Status) => void;
};

const ArtworkContext = createContext<ReadScope | null>(null);
const NO_ARTWORK: Status = { active: false, epoch: 0 };

function sameArtworkStatus(current: Status, incoming: Status) {
  const before = current.approved_seats ?? [];
  const after = incoming.approved_seats ?? [];
  return current.active === incoming.active && current.epoch === incoming.epoch
    && current.owner_revision === incoming.owner_revision && current.public_version === incoming.public_version
    && current.saved_version === incoming.saved_version
    && before.length === after.length && before.every((seat, index) => seat === after[index]);
}
export type BoardPrint = Pick<Asset, "asset" | "src"> & { pending?: false }
  | { pending: true; withheld?: true; asset?: never; src?: never };
const NO_BOARD_ARTWORK = new Map<string, BoardPrint>();

function record(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function preloadKey(seat: string, oracle: string, face: number, token?: string) {
  return JSON.stringify([seat, token ?? oracle.slice(0, 8), face]);
}

function previewAsset(image: ImagePayload, asset?: string, width: ArtworkPreviewWidth = 488): Asset | null {
  const src = image.webp ? "data:image/webp;base64," + image.webp : undefined;
  const identity = image.asset ?? asset;
  return src && identity && image.card
    ? { width, asset: identity, src, card: { ...image.card, crop: image.crop }, frame: image.frame } : null;
}

// Keep warmup compressed. Decode only a print in use, once even when the
// board, the lifted card and the reader all acquire it in the same frame.
// Release the transient Image after decoding. Never pin the entire pack's
// uncompressed pixels to a match-long cache.
const decoding = new WeakMap<Asset, Promise<void>>();
const decoded = new WeakSet<Asset>();
async function preparePrint(asset: Asset) {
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
const keyFor = (face: PreloadFace) => JSON.stringify([face.path, face.asset, face.preview_width ?? 488]);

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

export function MatchArtworkProvider({ gameId, view, children, tabletop = false }: {
  gameId: string; view: ProjectedView; children: ReactNode; tabletop?: boolean;
}) {
  const path = "/api/v1/games/" + encodeURIComponent(gameId) + "/artwork";
  const [status, update] = useState<Status>(NO_ARTWORK);
  const [checkingStatus, setCheckingStatus] = useState(true);
  const assets = useRef(new Map<string, CachedAsset>());
  const readOrder = useRef(0);
  const bytes = useRef(0);
  const reads = useRef(new Map<string, Promise<PrintRead>>());
  const checked = useRef(new Map<string, string | null>());
  const authorized = useRef(new Map<string, string | null>());
  const packed = useRef<PackedArtwork>({ faces: new Map(), images: new Map(), byAsset: new Map(), pending: new Map() });
  const [manifestVersion, setManifestVersion] = useState("");
  const manifestReady = manifestVersion === (status.saved_version ?? "");
  const originalUrls = useRef<readonly string[]>([]);
  const [, updatePacked] = useState(0);
  const last = useRef<{ view: ProjectedView; stream: number; visible: ReadonlyMap<string, VisibleFace> }>(undefined);
  const before = last.current;
  const reset = before && before.view !== view && (view.fullSnapshot || view.timeline !== before.view.timeline
    || view.principal !== before.view.principal || view.viewRevision < before.view.viewRevision);
  const stream = (before?.stream ?? 0) + (reset ? 1 : 0);
  const visibleFaces = useMemo(() => {
    const result = new Map<string, VisibleFace>();
    const field = new Set<string>();
    const ownSeat = view.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : null;
    function add(card: Record<string, JsonValue>, seat: string, options: Pick<VisibleFace, "fromPack" | "publicTop" | "ownHand"> = {}) {
      if (typeof card.id !== "string" || typeof card.cid !== "string" || card.n === "?" || card.fd || card.phased_out) return;
      const token = card.tok ? view.tokenArt?.[card.id] : undefined;
      const prior = !reset ? before?.visible.get(card.id) : undefined;
      const printing = card.printing ? JSON.stringify(card.printing) : undefined;
      if (!card.tok || token) result.set(card.id, {
        face: Number(card.face ?? 0), seat: typeof card.owner === "string" ? card.owner : seat,
        oracle: card.cid, token, printing, ...options,
        exposure: prior?.oracle === card.cid && prior.face === Number(card.face ?? 0) && prior.printing === printing
          ? prior.exposure : view.packetNumber,
      });
    }
    for (const [seat, player] of Object.entries(record(view.state.players))) {
      const seats = record(player);
      for (const zone of [seats.bf, seats.cmd, seats.gy, seats.ex, ...(seat === ownSeat ? [seats.hand] : [])]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) {
          const card = record(value);
          add(card, seat, { ownHand: zone === seats.hand });
          if (zone === seats.bf && typeof card.id === "string" && result.has(card.id)) field.add(card.id);
        }
      }
      for (const zone of [seats.known_top, seats.known_hand]) {
        if (!Array.isArray(zone)) continue;
        for (const [index, value] of zone.entries()) {
          const card = record(value);
          if (typeof card.id === "string" && !result.has(card.id)) add(card, seat, {
            fromPack: zone === seats.known_top,
            publicTop: zone === seats.known_top && index === 0 && seats.public_top === true,
          });
        }
      }
    }
    if (Array.isArray(view.state.stack)) for (const value of view.state.stack) {
      const card = record(value);
      if (typeof card.ctl === "string") add(card, card.ctl);
      // A public ability's portrait is its still-visible source. Never look
      // up a card by label or infer a private source from the deck manifest.
      if (typeof card.id !== "string" || !result.has(card.id)
          || (card.kind !== "triggered_ability" && card.kind !== "activated_ability")) continue;
      const trace = record(card.trace);
      const ref = record(trace.source).ref;
      if (typeof ref !== "string" || !field.has(ref) || trace.copied) continue;
      const source = result.get(ref);
      if (source && source.oracle === card.cid && source.face === Number(card.face ?? 0)) {
        result.set(card.id, { ...source, sourceRef: ref });
      }
    }
    if (Array.isArray(view.decision?.ctx.preview_cards)) for (const value of view.decision.ctx.preview_cards) {
      const card = record(value);
      if (typeof card.artwork_seat === "string" && typeof card.id === "string" && !result.has(card.id)) {
        add(card, card.artwork_seat, { fromPack: true });
      }
    }
    return result;
  }, [stream, view.principal, view.state.players, view.state.stack, view.tokenArt, view.decision?.ctx.preview_cards]);
  useLayoutEffect(() => {
    last.current = { view, stream, visible: visibleFaces };
  }, [view, stream, visibleFaces]);

  useEffect(() => {
    let active = true;
    function check() {
      void request<Status>(path + "/status").then((next) => {
        if (active) update((current) => next.epoch >= current.epoch && !sameArtworkStatus(current, next) ? next : current);
      }).catch(() => {
        // A failed poll should leave artwork from the last successful status visible.
      }).finally(() => { if (active) setCheckingStatus(false); });
    }
    check();
    const timer = window.setInterval(check, 5_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [path]);

  useEffect(() => {
    if (checkingStatus) return;
    const controller = new AbortController();
    const version = status.saved_version ?? "";
    const cache: PackedArtwork = { faces: new Map(), images: new Map(), byAsset: new Map(), pending: new Map() };
    let cancelOriginals: (() => void) | undefined;
    void request<Preload>(path + "/preload", { signal: controller.signal }).then(async (manifest) => {
      if (controller.signal.aborted || (manifest.version ?? "") !== version) return;
      originalUrls.current = manifest.originals;
      cancelOriginals = queueArtwork(manifest.originals);
      for (const face of manifest.faces) cache.faces.set(preloadKey(face.seat, face.oracle, face.face, face.token_key), face);
      const visibleKeys = new Set([...visibleFaces.values()].map((card) =>
        preloadKey(card.seat, card.oracle, card.face, card.token)));
      const previous = packed.current.images;
      // Carry previews still authorized by the new manifest for the exact face.
      const faces = manifest.faces.filter((face) => {
        const key = preloadKey(face.seat, face.oracle, face.face, face.token_key);
        const asset = lobbyPrints.get(keyFor(face)) ?? previous.get(key);
        if (!asset || asset.asset !== face.asset || asset.width < (face.preview_width ?? 488)) return true;
        lobbyPrints.delete(keyFor(face));
        cache.images.set(key, asset);
        cache.byAsset.set(asset.asset, asset);
        return false;
      });
      faces.sort((a, b) =>
        Number(visibleKeys.has(preloadKey(b.seat, b.oracle, b.face, b.token_key))) -
        Number(visibleKeys.has(preloadKey(a.seat, a.oracle, a.face, a.token_key))));
      let next = 0;
      // A reveal can arrive while the rest of the deck is still warming.
      // Promote the exact queued face without starting a second download.
      cache.prioritize = key => {
        const at = faces.findIndex((f, i) => i >= next && preloadKey(f.seat, f.oracle, f.face, f.token_key) === key);
        if (at > next) faces.splice(next, 0, ...faces.splice(at, 1));
      };
      const waiting = new Map(faces.map((face) => {
        const key = preloadKey(face.seat, face.oracle, face.face, face.token_key);
        let ready = () => {};
        const pending = new Promise<void>((resolve) => { ready = resolve; });
        cache.pending.set(key, pending);
        return [key, ready];
      }));
      controller.signal.addEventListener("abort", () => waiting.forEach((ready) => ready()), { once: true });
      packed.current = cache;
      setManifestVersion(version);
      const downloads = new Map<string, Promise<Asset | null>>();
      await Promise.all(Array.from({ length: Math.min(faces.length, 8) }, async () => {
        for (let index = next++; index < faces.length && !controller.signal.aborted; index = next++) {
          const face = faces[index];
          const key = preloadKey(face.seat, face.oracle, face.face, face.token_key);
          try {
            let download = downloads.get(face.asset);
            if (!download) {
              const width = face.preview_width ?? 488;
              download = readArtworkPreview<ImagePayload>(face.path, controller.signal, width)
                .then((image) => previewAsset(image, face.asset, width));
              downloads.set(face.asset, download);
            }
            const asset = await download;
            if (asset && asset.asset === face.asset && !controller.signal.aborted) {
              await preparePrint(asset);
              if (controller.signal.aborted) return;
              cache.images.set(key, asset);
              cache.byAsset.set(asset.asset, asset);
              if (visibleKeys.has(key)) updatePacked((value) => value + 1);
            }
          } catch {
            // An on-screen card can retry through its authorized image route.
          } finally {
            cache.pending.delete(key);
            waiting.get(key)?.();
          }
        }
      }));
    }).catch(() => {
      if (!controller.signal.aborted) {
        packed.current = cache;
        setManifestVersion(version);
      }
    });
    return () => { controller.abort(); cancelOriginals?.(); };
  }, [path, status.saved_version, checkingStatus]);

  // The owner may already be looking at the results of a private search.
  // Promote only those exact faces in the server-authorized warmup list.
  useEffect(() => {
    if (!tabletop || !manifestReady || !view.principal.startsWith("pilot:")) return;
    const seat = view.principal.slice(6);
    const choices = [...visibleFaces.values()].filter(face => face.fromPack && face.seat === seat);
    if (!choices.length) return;
    for (const face of choices) packed.current.prioritize?.(preloadKey(seat, face.oracle, face.face, face.token));
    const ids = new Set(choices.map(face => face.oracle.slice(0, 8)));
    return queueArtwork(originalUrls.current.filter(url => ids.has(url.split("/")[4])), "nearby");
  }, [tabletop, manifestReady, view.principal, visibleFaces]);

  function loaded(identity: string, cacheKey: string, width: ArtworkPreviewWidth = 488): Asset | undefined {
    const key = authorized.current.get(identity);
    if (!key) return undefined;
    const cached = assets.current.get(cacheKey)?.image;
    const warmed = manifestReady ? packed.current.byAsset.get(key) : undefined;
    return cached?.asset === key ? cached : warmed && warmed.width >= width ? warmed : undefined;
  }

  function load(reference: string, face: VisibleFace, identity: string, cacheKey: string,
    version: string, width: ArtworkPreviewWidth = 488): Promise<PrintRead> {
    const absenceKey = identity + (face.ownHand ? ":hand" : ":public");
    const context = scope;
    const checkKey = absenceKey + ":" + version;
    const key = preloadKey(face.seat, face.oracle, face.face, face.token);
    const known = loaded(identity, cacheKey, width);
    const confirmed = checked.current.get(checkKey);
    if (confirmed === null || authorized.current.get(absenceKey) === null) return Promise.resolve(null);
    if (known && known.asset === confirmed) return Promise.resolve(known);
    // Do not restart the same visible face during rapid priority updates.
    // The identity changes on loss of visibility, resync and edition changes.
    const latest = reads.current.get(identity);
    if (latest) return latest;
    const order = ++readOrder.current;
    const unconfirmed = tabletop ? "unconfirmed" as const : null;
    const pending = (async (): Promise<PrintRead> => {
      const cache = packed.current;
      const warmed = (cache.faces.get(key)?.preview_width ?? 488) >= width;
      if (warmed && cache.pending.has(key)) {
        cache.prioritize?.(key);
        await cache.pending.get(key);
        // The exact owner manifest may have finished decoding during the
        // reveal. Reuse the same authorization as a fully warmed face.
        if (cache === packed.current) {
          const ready = authorizedPrint(context, face, identity, cacheKey, width);
          if (ready) return ready;
        }
      }
      const published = face.fromPack ? cache.faces.get(key) : undefined;
      if (published && warmed && cache.images.has(key)) return preparePrint(cache.images.get(key)!);
      // A private look can only use the viewer's own pack. A public reveal
      // can also use the current reference, rechecked on the server.
      if (face.fromPack && !published && !face.publicTop) return null;
      const query = new URLSearchParams({ reference, face: String(face.face) });
      // Older bytes can seed the conditional request. The server must still confirm
      // the current viewer can see this exact face before the browser displays them.
      const tile = warmed ? cache.images.get(key) : undefined;
      // A pack thumbnail can identify a matching full preview, but its pixels
      // must never satisfy a 976px request. The reference is still authorized
      // independently, even on a cache hit or a change of zones.
      const expected = width === 976 ? cache.faces.get(key)?.asset : undefined;
      // Resolution assigns the card a new reference. The preceding public
      // print can seed a conditional read of this seat and face. Only an
      // exact appearance-hash response from the new reference permits reuse.
      const reusable = width === 976 && [...assets.current.values()].find(entry => entry.image.width === width
        && (expected ? entry.image.asset === expected
          : entry.face.seat === face.seat && entry.face.oracle === face.oracle && entry.face.face === face.face
            && entry.face.token === face.token && entry.face.printing === face.printing));
      const preloaded = tile ?? assets.current.get(cacheKey)?.image ?? (reusable ? reusable.image : undefined);
      if (preloaded) query.set("known", preloaded.asset);
      const image = await readArtworkPreview<ImagePayload>(published?.path ?? path + "/image?" + query, undefined, width);
      const asset = previewAsset(image, published?.asset, width) ?? (preloaded && image.asset === preloaded.asset ? preloaded : null);
      // A priority pass can retire the stack reference during encoding.
      // The actor then returns {png:null} before the resolving projection
      // arrives. Only an explicit missing result permits ordinary artwork.
      if (!asset && image.missing !== true) return unconfirmed;
      if (asset) await preparePrint(asset);
      if (asset || image.missing) {
        authorized.current.set(asset ? identity : absenceKey, asset?.asset ?? null);
        if (authorized.current.size > 1024) authorized.current.delete(authorized.current.keys().next().value!);
      }
      if (asset) {
        if ((cache.byAsset.get(asset.asset)?.width ?? 0) >= width) return asset;
        const previous = assets.current.get(cacheKey);
        if (previous && previous.readOrder > order) return asset;
        bytes.current -= previous?.image.src.length ?? 0;
        assets.current.delete(cacheKey);
        assets.current.set(cacheKey, { image: asset, readOrder: order, face });
        bytes.current += asset.src.length;
        while (bytes.current > 32 * 1024 * 1024 || assets.current.size > 32) {
          const [oldest, evicted] = assets.current.entries().next().value!;
          bytes.current -= evicted.image.src.length;
          assets.current.delete(oldest);
        }
        return asset;
      }
      return null;
    })().then((asset) => {
      if (asset === "unconfirmed") return asset;
      checked.current.set(checkKey, asset?.asset ?? null);
      if (checked.current.size > 64) checked.current.delete(checked.current.keys().next().value!);
      return asset;
    }).catch(() => unconfirmed).finally(() => { reads.current.delete(identity); });
    reads.current.set(identity, pending);
    return pending;
  }

  // The inspector and the field change references at the same two public
  // boundaries. Bridge only those moves for the exact visible face. Keep
  // doing a fresh read for the destination, including explicit denials.
  const transfers = useMemo(() => {
    const moved = new Map<string, { ref: string; face: VisibleFace }>();
    if (!tabletop || !before || reset || before.view === view) return moved;
    const old = { scope: path, view: before.view };
    const current = { scope: path, view };
    for (const cue of planStackCues(old, current)) {
      const entering = cue.kind === "enter";
      const spell = tableauSpells(entering ? current : old).find(s => s.ref === cue.ref);
      if (!spell) continue;
      const from = entering ? localCastOrigin(old, current, spell) : cue.ref;
      const to = entering ? cue.ref : spellPrintDestination(spell, current, cue)?.ref;
      if (!from || !to) continue;
      const face = before.visible.get(from), next = visibleFaces.get(to);
      if (face && next && face.oracle === next.oracle && face.face === next.face &&
          face.seat === next.seat && !face.token && !next.token && !next.fromPack) {
        moved.set(to, {ref:from, face});
      }
    }
    return moved;
  }, [view, path, tabletop, stream]);
  const scope: ReadScope = {
    previousPrint: (reference, width) => {
      const old = transfers.get(reference);
      if (!old) return;
      const { identity, cacheKey } = artworkIdentity(scope, old.ref, old.face, width);
      const absent = identity + (old.face.ownHand ? ":hand" : ":public");
      return authorized.current.get(absent) === null ? null : loaded(identity, cacheKey, width);
    },
    path, active: status.active, epoch: status.epoch, ownerRevision: status.owner_revision, publicVersion: status.public_version,
    savedVersion: status.saved_version, approvedSeats: status.approved_seats ?? [],
    checkingStatus,
    manifestReady,
    revision: view.viewRevision, viewer: view.principal, visibleFaces, load, update, loaded, stream, tabletop,
    packed: face => {
      if (!manifestReady) return;
      const key = preloadKey(face.seat, face.oracle, face.face, face.token);
      const declared = packed.current.faces.get(key), image = packed.current.images.get(key);
      if (!declared || !image || image.asset !== declared.asset || declared.seat !== face.seat || declared.face !== face.face) return;
      if (!face.token && (face.oracle.length < 8 || !declared.oracle.startsWith(face.oracle))) return;
      return image;
    },
  };
  return <ArtworkContext.Provider value={scope}>{children}</ArtworkContext.Provider>;
}

function artworkIdentity(scope: ReadScope, reference: string, face: VisibleFace, width: ArtworkPreviewWidth = 488) {
  const cacheKey = JSON.stringify([
    scope.path, scope.viewer, face.seat, face.token ? [face.seat, face.token] : reference, face.face, face.oracle, face.printing, !!face.fromPack, !!face.publicTop, !!face.ownHand, width,
  ]);
  return { cacheKey, identity: scope.active
    ? JSON.stringify([cacheKey, scope.stream, face.exposure, scope.epoch, scope.savedVersion, scope.publicVersion]) : "" };
}

function canHavePrint(scope: ReadScope, face: VisibleFace) {
  return scope.checkingStatus || (scope.active && (scope.approvedSeats.includes(face.seat)
    || (Boolean(scope.publicVersion) && !face.ownHand && (!face.fromPack || face.publicTop))));
}

function readyToRead(scope: ReadScope, face: VisibleFace) {
  // Public reveals from a different seat cannot use the viewer's private
  // pack. Start their authorized read even if that manifest is still in flight.
  return scope.manifestReady || (scope.viewer !== "pilot:" + face.seat && (!face.fromPack || face.publicTop));
}

// The current player's own approved deck is known before play. Only reuse
// its exact face once the object itself is visible. Other players' reveals
// still require their own reference-specific response.
function authorizedPrint(scope: ReadScope, face: VisibleFace, identity: string, key: string, width: ArtworkPreviewWidth) {
  const owner = scope.tabletop && width === 976 && !scope.checkingStatus && !face.token && !face.ownHand
    && scope.viewer === "pilot:" + face.seat
    && scope.approvedSeats.includes(face.seat) && scope.manifestReady;
  const pack = face.fromPack || owner || (face.token && width === 488) ? scope.packed(face) : undefined;
  return pack && pack.width >= width && decoded.has(pack) ? pack : scope.loaded(identity, key, width);
}

export function useMatchArtwork(value: JsonValue | undefined, face: number, preloadSeat?: string, requestedWidth:ArtworkPreviewWidth=488): { artwork?: Asset; pending: boolean } {
  const scope = useContext(ArtworkContext);
  const card = record(value);
  const ref = typeof card.id === "string" ? card.id : "";
  const current = scope?.visibleFaces.get(ref);
  const id = current?.sourceRef ?? ref;
  const seat = current?.oracle === card.cid ? current?.seat : preloadSeat;
  const projected = current?.face === face ? current : (seat && typeof card.cid === "string"
    ? { face, seat, oracle: card.cid, fromPack: true } : undefined);
  const visible = projected?.face === face && card.cid === projected.oracle && card.n !== "?" && !card.fd;
  // One full-resolution read per live Meridian face, including source
  // portraits in the stack and the inspector. Private pack lists retain
  // their requested thumbnail widths.
  const width = scope?.tabletop && current && (!current.fromPack || current.publicTop) ? 976 : requestedWidth;
  const { cacheKey, identity } = scope && visible ? artworkIdentity(scope, id, projected, width) : { cacheKey: "", identity: "" };
  const version = scope?.revision ?? -1;
  const [resolved, setResolved] = useState<{ identity: string; image: PrintRead }>();
  const cached = identity && scope && projected
    ? authorizedPrint(scope, projected, identity, cacheKey, width)
    : undefined;

  useLayoutEffect(() => {
    if (!identity || !scope || !projected || cached || !readyToRead(scope, projected)
      || (scope.tabletop && !canHavePrint(scope, projected))) return;
    let current = true;
    void scope.load(id, projected, identity, cacheKey, String(version),width).then((image) => {
      if (current) setResolved((previous) =>
        previous?.identity === identity && previous.image === image ? previous : { identity, image });
    });
    return () => { current = false; };
    // Recheck the authorized face in each projection without clearing a still-current image.
  }, [identity, cacheKey, version, cached, scope?.manifestReady, projected?.ownHand]);

  const result = cached ?? (identity && resolved?.identity === identity ? resolved.image :
    visible && current === projected && !scope?.checkingStatus ? scope?.previousPrint(ref, width) : undefined);
  const artwork = result && result !== "unconfirmed" ? result : undefined;
  // Face-up generated tokens already have public catalog art. An unanswered
  // cosmetic request must never replace that print with an empty rectangle.
  return { artwork, pending: Boolean(visible && !projected?.token && (scope?.checkingStatus ||
    (identity && !artwork && result !== null && scope && canHavePrint(scope, projected)))) };
}

export function useMatchBoardPrints(references: readonly string[]) {
  const scope = useContext(ArtworkContext);
  const width = 976;
  const [resolved, setResolved] = useState<ReadonlyMap<string, PrintRead>>(new Map());
  const candidates = scope && (scope.active || scope.checkingStatus) ? [...new Set(references)].flatMap(reference => {
    const face = scope.visibleFaces.get(reference);
    return face && !face.sourceRef && canHavePrint(scope, face) ? [{ reference, face, ...artworkIdentity(scope, reference, face, width) }] : [];
  }) : [];
  const key = JSON.stringify(candidates.map(({ identity }) => identity));
  const revision = scope?.revision ?? -1;

  useLayoutEffect(() => {
    const retained = new Set(candidates.map(({ identity }) => identity));
    setResolved(previous => [...previous.keys()].every(identity => retained.has(identity)) ? previous
      : new Map([...previous].filter(([identity]) => retained.has(identity))));
    if (!scope?.active || !candidates.length) return;
    let current = true;
    let index = 0;
    async function read() {
      for (; current && index < candidates.length;) {
        const { reference, face, identity, cacheKey } = candidates[index++];
        // A face may still be visible after the shared inspection cache has
        // evicted its entry. Reuse it only for the exact authorized identity.
        const prior = resolved.get(identity);
        if (!readyToRead(scope!, face) || (prior && prior !== "unconfirmed")) continue;
        let asset = authorizedPrint(scope!, face, identity, cacheKey, width) ??
          await scope!.load(reference, face, identity, cacheKey, String(revision), width);
        // One visible token can represent a whole pile. A stale reference
        // during resolution must not leave that pile permanently blank.
        if (current && face.token && asset === "unconfirmed") {
          await new Promise(resolve => setTimeout(resolve, 350));
          if (!current) return;
          asset = await scope!.load(reference, face, identity, cacheKey, String(revision), width);
        }
        if (current) setResolved(previous => previous.get(identity) === asset ? previous : new Map(previous).set(identity, asset));
      }
    }
    for (let reader = 0; reader < Math.min(candidates.length, 4); reader++) void read();
    return () => { current = false; };
  }, [key, revision, scope?.manifestReady]);

  const pending = new Map<string,string>();
  const faces = new Map(candidates.map(c => [c.reference,c.identity]));
  if (!scope?.active) {
    for (const {reference,identity,face} of candidates) if (!face.token) pending.set(reference, identity);
    return { prints: NO_BOARD_ARTWORK, pending, faces, edition: "", playbackEdition: "" };
  }
  // An authoritative loop result can arrive as a full snapshot after all
  // approved seats have been removed. Preserve the edition independently of
  // their presence. Live references still require the new exposure below.
  const playbackEdition = JSON.stringify([scope.path, scope.viewer, scope.epoch, scope.savedVersion, scope.publicVersion]);
  const edition = JSON.stringify([scope.path, scope.viewer, scope.stream, scope.epoch, scope.savedVersion, scope.publicVersion]);
  const prints = new Map<string, BoardPrint>();
  for (const { reference, identity, face, cacheKey } of candidates) {
    const asset = authorizedPrint(scope, face, identity, cacheKey, width) ?? resolved.get(identity);
    if (face.token && (!asset || asset === "unconfirmed")) continue;
    if (asset === "unconfirmed") prints.set(reference, { pending: true, withheld: true });
    else if (asset?.card.artwork_kind === "full_card") prints.set(reference, asset);
    else if (!asset && !resolved.has(identity)) pending.set(reference, identity);
  }
  return { prints: prints.size ? prints : NO_BOARD_ARTWORK, pending, faces, edition, playbackEdition };
}

export function useMatchPreview(): boolean {
  return useContext(ArtworkContext) !== null;
}

export function useOriginalArtworkWarmup() {
  const scope = useContext(ArtworkContext);
  return (value: JsonValue) => {
    const ref = record(value).id;
    const projected = typeof ref === "string" ? scope?.visibleFaces.get(ref) : undefined;
    return !scope || (!scope.checkingStatus && (!projected || !canHavePrint(scope, projected)));
  };
}

export function MatchArtworkMenu() {
  const scope = useContext(ArtworkContext);
  const [opened, setOpened] = useState(false);
  const [own, setOwn] = useState<OwnChoices>();
  const [selected, setSelected] = useState(SAVED_ARTWORK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = scope?.path;
  useEffect(() => {
    if (!opened || !path) return;
    let current = true;
    void request<OwnChoices>(path + "/mine").then((value) => {
      if (current) { setOwn(value); setSelected(value.selected ?? (value.original ? "" : SAVED_ARTWORK)); }
    }).catch((caught) => {
      if (current) setError(caught instanceof Error ? caught.message : "Couldn’t load match artwork.");
    });
    return () => { current = false; };
  }, [opened, path]);

  async function apply() {
    if (!scope || !own) return;
    setBusy(true);
    setError("");
    const choice = own.choices.find((row) => row.id === selected);
    try {
      const status = await request<Status>(scope.path + "/selection", {
        method: "PUT", body: JSON.stringify({ deck: choice?.deck ?? null, revision: choice?.id ?? null,
          use_default: selected === SAVED_ARTWORK }),
      });
      scope.update(status);
      setOwn({ ...own, selected: choice?.id ?? null, original: selected === "" });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t select match artwork.");
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>Match artwork</summary>
    <p>Saved artwork appears on revealed cards. Your hand is visible only to you.</p>
    {error && <p role="alert">{error}</p>}
    {own && (
      <div className="stack-form">
        {own.choices.length === 0 && <p>No approved artwork matches your submitted deck.</p>}
        <label>Artwork revision
          <select aria-label="Match artwork revision" value={selected} disabled={busy}
            onChange={(event) => setSelected(event.target.value)}>
            <option value={SAVED_ARTWORK}>Latest approved deck artwork</option>
            <option value="">Original artwork</option>
            {own.choices.map((choice) => <option key={choice.id} value={choice.id}>{choice.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary-button" disabled={busy || selected === (own.selected ?? (own.original ? "" : SAVED_ARTWORK))}
          onClick={() => void apply()}>Apply artwork to this match</button>
      </div>
    )}
  </details>;
}
