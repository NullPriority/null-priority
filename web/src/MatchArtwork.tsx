import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from "react";
import { request } from "./api";
import { readArtworkPreview, type ArtworkPixels, type ArtworkPreviewWidth } from "./artworkPreview";
import type { ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkCrop, ArtworkFrameSpec } from "./artwork-frame";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { queueArtwork } from "./cardArtworkPreload";

type Status = {
  active: boolean; epoch: number; owner_revision?: string; public_version?: string;
  saved_version?: string; approved_seats?: string[];
};
type Choice = { deck: string; id: string; name: string };
type OwnChoices = { choices: Choice[]; selected: string | null; default_revision?: string | null; original?: boolean };
const SAVED_ARTWORK = "saved";
type Asset = { asset: string; src: string; card: ArtworkFace; frame?: ArtworkFrameSpec };
type CachedAsset = { image: Asset; readOrder: number };
type VisibleFace = { face: number; seat: string; oracle: string; token?: string; fromPack?: boolean; ownHand?: boolean };
type PreloadFace = { seat: string; oracle: string; face: number; asset: string; path: string; token_key?: string };
type Preload = { version: string | null; faces: PreloadFace[]; originals: string[] };
type PackedArtwork = {
  faces: Map<string, PreloadFace>;
  images: Map<string, Asset>;
  byAsset: Map<string, Asset>;
  pending: Map<string, Promise<void>>;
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
  visibleFaces: ReadonlyMap<string, VisibleFace>;
  ownerRevision?: string;
  publicVersion?: string;
  savedVersion?: string;
  approvedSeats: readonly string[];
  checkingStatus: boolean;
  manifestReady: boolean;
  packed: (face: VisibleFace) => Asset | undefined;
  loaded: (identity: string, cacheKey: string, width?: ArtworkPreviewWidth) => Asset | undefined;
  load: (reference: string, face: VisibleFace, identity: string, cacheKey: string,
    version: string, width?: ArtworkPreviewWidth) => Promise<Asset | null>;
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
type BoardPrint = Pick<Asset, "asset" | "src">;
const NO_BOARD_ARTWORK = new Map<string, BoardPrint>();

function record(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function preloadKey(seat: string, oracle: string, face: number, token?: string) {
  return JSON.stringify([seat, token ?? oracle.slice(0, 8), face]);
}

function previewAsset(image: ImagePayload, asset?: string): Asset | null {
  const src = image.webp ? "data:image/webp;base64," + image.webp : undefined;
  const identity = image.asset ?? asset;
  return src && identity && image.card
    ? { asset: identity, src, card: { ...image.card, crop: image.crop }, frame: image.frame } : null;
}

export function MatchArtworkProvider({ gameId, view, children }: {
  gameId: string; view: ProjectedView; children: ReactNode;
}) {
  const path = "/api/v1/games/" + encodeURIComponent(gameId) + "/artwork";
  const [status, update] = useState<Status>(NO_ARTWORK);
  const [checkingStatus, setCheckingStatus] = useState(true);
  const assets = useRef(new Map<string, CachedAsset>());
  const readOrder = useRef(0);
  const bytes = useRef(0);
  const reads = useRef(new Map<string, Promise<Asset | null>>());
  const checked = useRef(new Map<string, string | null>());
  const authorized = useRef(new Map<string, string | null>());
  const packed = useRef<PackedArtwork>({ faces: new Map(), images: new Map(), byAsset: new Map(), pending: new Map() });
  const [manifestVersion, setManifestVersion] = useState("");
  const manifestReady = manifestVersion === (status.saved_version ?? "");
  const [, updatePacked] = useState(0);
  const visibleFaces = useMemo(() => {
    const result = new Map<string, VisibleFace>();
    const ownSeat = view.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : null;
    function add(card: Record<string, JsonValue>, seat: string, options: Pick<VisibleFace, "fromPack" | "ownHand"> = {}) {
      if (typeof card.id !== "string" || typeof card.cid !== "string" || card.n === "?" || card.fd) return;
      const token = card.tok ? view.tokenArt?.[card.id] : undefined;
      if (!card.tok || token) result.set(card.id, {
        face: Number(card.face ?? 0), seat: token && typeof card.owner === "string" ? card.owner : seat,
        oracle: card.cid, token, ...options,
      });
    }
    for (const [seat, player] of Object.entries(record(view.state.players))) {
      const seats = record(player);
      for (const zone of [seats.bf, seats.cmd, seats.gy, seats.ex, ...(seat === ownSeat ? [seats.hand] : [])]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) add(record(value), seat, { ownHand: zone === seats.hand });
      }
      for (const zone of [seats.known_top, seats.known_hand]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) {
          const card = record(value);
          if (typeof card.id === "string" && !result.has(card.id)) add(card, seat, { fromPack: zone === seats.known_top });
        }
      }
    }
    if (Array.isArray(view.state.stack)) for (const value of view.state.stack) {
      const card = record(value);
      if (typeof card.ctl === "string") add(card, card.ctl);
    }
    if (Array.isArray(view.decision?.ctx.preview_cards)) for (const value of view.decision.ctx.preview_cards) {
      const card = record(value);
      if (typeof card.artwork_seat === "string" && typeof card.id === "string" && !result.has(card.id)) {
        add(card, card.artwork_seat, { fromPack: true });
      }
    }
    return result;
  }, [view.principal, view.state.players, view.state.stack, view.tokenArt, view.decision?.ctx.preview_cards]);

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
      cancelOriginals = queueArtwork(manifest.originals);
      for (const face of manifest.faces) cache.faces.set(preloadKey(face.seat, face.oracle, face.face, face.token_key), face);
      const visibleKeys = new Set([...visibleFaces.values()].map((card) =>
        preloadKey(card.seat, card.oracle, card.face, card.token)));
      const previous = packed.current.images;
      // Carry previews still authorized by the new manifest for the exact face.
      const faces = manifest.faces.filter((face) => {
        const key = preloadKey(face.seat, face.oracle, face.face, face.token_key);
        const asset = previous.get(key);
        if (!asset || asset.asset !== face.asset) return true;
        cache.images.set(key, asset);
        cache.byAsset.set(asset.asset, asset);
        return false;
      });
      faces.sort((a, b) =>
        Number(visibleKeys.has(preloadKey(b.seat, b.oracle, b.face, b.token_key))) -
        Number(visibleKeys.has(preloadKey(a.seat, a.oracle, a.face, a.token_key))));
      let next = 0;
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
              download = readArtworkPreview<ImagePayload>(face.path, controller.signal, 488)
                .then((image) => previewAsset(image, face.asset));
              downloads.set(face.asset, download);
            }
            const asset = await download;
            if (asset && !controller.signal.aborted) {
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

  function loaded(identity: string, cacheKey: string, width: ArtworkPreviewWidth = 488): Asset | undefined {
    const key = authorized.current.get(identity);
    if (!key) return undefined;
    const cached = assets.current.get(cacheKey)?.image;
    return cached?.asset === key ? cached : width === 488 && manifestReady ? packed.current.byAsset.get(key) : undefined;
  }

  function load(reference: string, face: VisibleFace, identity: string, cacheKey: string,
    version: string, width: ArtworkPreviewWidth = 488): Promise<Asset | null> {
    const absenceKey = identity + (face.ownHand ? ":hand" : ":public");
    const scope = absenceKey + ":" + version;
    const key = preloadKey(face.seat, face.oracle, face.face, face.token);
    const known = loaded(identity, cacheKey, width);
    const confirmed = checked.current.get(scope);
    if (confirmed === null || authorized.current.get(absenceKey) === null) return Promise.resolve(null);
    if (known && known.asset === confirmed) return Promise.resolve(known);
    const latest = reads.current.get(scope);
    if (latest) return latest;
    const order = ++readOrder.current;
    const pending = (async () => {
      const cache = packed.current;
      if (face.fromPack && width === 488) {
        await cache.pending.get(key);
        return cache.images.get(key) ?? null;
      }
      if (width === 488) await cache.pending.get(key);
      const published = face.fromPack ? cache.faces.get(key) : undefined;
      if (face.fromPack && !published) return null;
      const query = new URLSearchParams({ reference, face: String(face.face) });
      // Older bytes can seed the conditional request. The server must still confirm
      // the current viewer can see this exact face before the browser displays them.
      const tile = width === 488 ? cache.images.get(key) : undefined;
      const preloaded = tile ?? assets.current.get(cacheKey)?.image;
      if (preloaded) query.set("known", preloaded.asset);
      const image = await readArtworkPreview<ImagePayload>(published?.path ?? path + "/image?" + query, undefined, width);
      const asset = previewAsset(image, published?.asset) ?? (preloaded && image.asset === preloaded.asset ? preloaded : null);
      if (asset || image.missing) {
        authorized.current.set(asset ? identity : absenceKey, asset?.asset ?? null);
        if (authorized.current.size > 1024) authorized.current.delete(authorized.current.keys().next().value!);
      }
      if (asset) {
        if (width === 488 && cache.byAsset.has(asset.asset)) return asset;
        const previous = assets.current.get(cacheKey);
        if (previous && previous.readOrder > order) return asset;
        bytes.current -= previous?.image.src.length ?? 0;
        assets.current.delete(cacheKey);
        assets.current.set(cacheKey, { image: asset, readOrder: order });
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
      checked.current.set(scope, asset?.asset ?? null);
      if (checked.current.size > 64) checked.current.delete(checked.current.keys().next().value!);
      return asset;
    }).catch(() => null).finally(() => { reads.current.delete(scope); });
    reads.current.set(scope, pending);
    return pending;
  }

  return <ArtworkContext.Provider value={{
    path, active: status.active, epoch: status.epoch, ownerRevision: status.owner_revision, publicVersion: status.public_version,
    savedVersion: status.saved_version, approvedSeats: status.approved_seats ?? [],
    checkingStatus,
    manifestReady,
    revision: view.viewRevision, viewer: view.principal, visibleFaces, load, update, loaded,
    packed: (face) => manifestReady ? packed.current.images.get(preloadKey(face.seat, face.oracle, face.face, face.token)) : undefined,
  }}>{children}</ArtworkContext.Provider>;
}

function artworkIdentity(scope: ReadScope, reference: string, face: VisibleFace, width: ArtworkPreviewWidth = 488) {
  const cacheKey = JSON.stringify([
    scope.path, scope.viewer, face.token ? [face.seat, face.token] : reference, face.face, face.oracle, face.fromPack, width,
  ]);
  return { cacheKey, identity: scope.active
    ? JSON.stringify([cacheKey, scope.epoch, scope.savedVersion, scope.publicVersion]) : "" };
}

export function useMatchArtwork(value: JsonValue | undefined, face: number, preloadSeat?: string): { artwork?: Asset; pending: boolean } {
  const scope = useContext(ArtworkContext);
  const card = record(value);
  const id = typeof card.id === "string" ? card.id : "";
  const current = scope?.visibleFaces.get(id);
  const seat = current?.oracle === card.cid ? current?.seat : preloadSeat;
  const projected = current?.face === face ? current : (seat && typeof card.cid === "string"
    ? { face, seat, oracle: card.cid, fromPack: true } : undefined);
  const visible = projected?.face === face && card.cid === projected.oracle && card.n !== "?" && !card.fd;
  const { cacheKey, identity } = scope && visible ? artworkIdentity(scope, id, projected) : { cacheKey: "", identity: "" };
  const version = scope?.revision ?? -1;
  const [resolved, setResolved] = useState<{ identity: string; image: Asset | null }>();
  const packOnly = projected?.fromPack;
  const cached = identity && scope && projected
    ? ((packOnly || projected.token) ? scope.packed(projected) : undefined) ?? scope.loaded(identity, cacheKey)
    : undefined;

  useEffect(() => {
    if (!identity || !scope || !projected || cached || !scope.manifestReady) return;
    let current = true;
    void scope.load(id, projected, identity, cacheKey, String(version)).then((image) => {
      if (current) setResolved((previous) =>
        previous?.identity === identity && previous.image === image ? previous : { identity, image });
    });
    return () => { current = false; };
    // Recheck the authorized face in each projection without clearing a still-current image.
  }, [identity, cacheKey, version, cached, scope?.manifestReady, projected?.ownHand]);

  const artwork = cached ?? (identity && resolved?.identity === identity ? resolved.image ?? undefined : undefined);
  return { artwork, pending: Boolean(visible && (scope?.checkingStatus ||
    (identity && !artwork && resolved?.identity !== identity && scope?.approvedSeats.includes(projected.seat)))) };
}

export function useMatchBoardPrints(references: readonly string[]): ReadonlyMap<string, BoardPrint> {
  const scope = useContext(ArtworkContext);
  const width = 976;
  const [resolved, setResolved] = useState<ReadonlyMap<string, Asset | null>>(new Map());
  const candidates = scope?.active ? [...new Set(references)].sort().flatMap(reference => {
    const face = scope.visibleFaces.get(reference);
    return face && scope.approvedSeats.includes(face.seat) ? [{ reference, face, ...artworkIdentity(scope, reference, face, width) }] : [];
  }) : [];
  const key = JSON.stringify(candidates.map(({ identity }) => identity));
  const revision = scope?.revision ?? -1;

  useEffect(() => {
    const retained = new Set(candidates.map(({ identity }) => identity));
    setResolved(previous => [...previous.keys()].every(identity => retained.has(identity)) ? previous
      : new Map([...previous].filter(([identity]) => retained.has(identity))));
    if (!scope?.manifestReady || !candidates.length) return;
    let current = true;
    let index = 0;
    async function read() {
      for (; current && index < candidates.length;) {
        const { reference, face, identity, cacheKey } = candidates[index++];
        const asset = await scope!.load(reference, face, identity, cacheKey, String(revision), width);
        if (current) setResolved(previous => previous.get(identity) === asset ? previous : new Map(previous).set(identity, asset));
      }
    }
    for (let reader = 0; reader < Math.min(candidates.length, 4); reader++) void read();
    return () => { current = false; };
  }, [key, revision, scope?.manifestReady]);

  if (!scope?.manifestReady || !candidates.length) return NO_BOARD_ARTWORK;
  const prints = new Map<string, BoardPrint>();
  for (const { reference, identity, cacheKey } of candidates) {
    const asset = scope.loaded(identity, cacheKey, width) ?? resolved.get(identity);
    if (asset?.card.artwork_kind === "full_card") prints.set(reference, asset);
  }
  return prints.size ? prints : NO_BOARD_ARTWORK;
}

export function useMatchPreview(): boolean {
  return useContext(ArtworkContext) !== null;
}

export function useOriginalArtworkWarmup() {
  const scope = useContext(ArtworkContext);
  return (value: JsonValue) => {
    const ref = record(value).id;
    const projected = typeof ref === "string" ? scope?.visibleFaces.get(ref) : undefined;
    return !scope || (!scope.checkingStatus && (!projected || !scope.approvedSeats.includes(projected.seat)));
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
