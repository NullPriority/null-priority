import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from "react";
import { request } from "./api";
import { artworkPreviewSource, readArtworkPreview, type ArtworkPixels } from "./artworkPreview";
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
type VisibleFace = { face: number; seat: string; oracle: string; token?: string; fromPack?: boolean };
type PreloadFace = { seat: string; oracle: string; face: number; asset: string; path: string; token_key?: string };
type Preload = { version: string | null; faces: PreloadFace[]; originals: string[] };
type ImagePayload = ArtworkPixels & { asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop };
type ReadScope = {
  path: string;
  active: boolean;
  epoch: number;
  revision: number;
  visibleFaces: ReadonlyMap<string, VisibleFace>;
  ownerRevision?: string;
  publicVersion?: string;
  savedVersion?: string;
  approvedSeats: readonly string[];
  checkingStatus: boolean;
  manifestReady: boolean;
  packed: (face: VisibleFace) => Asset | undefined;
  loaded: (identity: string) => Asset | undefined;
  load: (reference: string, face: VisibleFace, identity: string, version: string) => Promise<Asset | null>;
  update: (status: Status) => void;
};

const ArtworkContext = createContext<ReadScope | null>(null);
const NO_ARTWORK: Status = { active: false, epoch: 0 };

function record(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function preloadKey(seat: string, oracle: string, face: number, token?: string) {
  return JSON.stringify([seat, token ?? oracle.slice(0, 8), face]);
}

function previewAsset(image: ImagePayload, asset?: string): Asset | null {
  const src = artworkPreviewSource(image);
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
  const assets = useRef(new Map<string, Asset>());
  const bytes = useRef(0);
  const reads = useRef(new Map<string, Promise<Asset | null>>());
  const checked = useRef(new Map<string, string | null>());
  const authorized = useRef(new Map<string, string>());
  const packed = useRef({ images: new Map<string, Asset>(), byAsset: new Map<string, Asset>(), pending: new Map<string, Promise<void>>() });
  const [manifestVersion, setManifestVersion] = useState("");
  const [, updatePacked] = useState(0);
  const visibleFaces = useMemo(() => {
    const result = new Map<string, VisibleFace>();
    const ownSeat = view.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : null;
    function add(card: Record<string, JsonValue>, seat: string, fromPack = false) {
      if (typeof card.id !== "string" || typeof card.cid !== "string" || card.n === "?" || card.fd) return;
      const token = card.tok ? view.tokenArt?.[card.id] : undefined;
      if (!card.tok || token) result.set(card.id, {
        face: Number(card.face ?? 0), seat: token && typeof card.owner === "string" ? card.owner : seat,
        oracle: card.cid, token, fromPack,
      });
    }
    for (const [seat, player] of Object.entries(record(view.state.players))) {
      const seats = record(player);
      for (const zone of [seats.bf, seats.cmd, seats.gy, seats.ex, ...(seat === ownSeat ? [seats.hand] : [])]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) add(record(value), seat);
      }
      if (Array.isArray(seats.known_top)) for (const value of seats.known_top) add(record(value), seat, true);
    }
    if (Array.isArray(view.state.stack)) for (const value of view.state.stack) {
      const card = record(value);
      if (typeof card.ctl === "string") add(card, card.ctl);
    }
    if (Array.isArray(view.decision?.ctx.preview_cards)) for (const value of view.decision.ctx.preview_cards) {
      const card = record(value);
      if (typeof card.artwork_seat === "string" && typeof card.id === "string" && !result.has(card.id)) {
        add(card, card.artwork_seat, true);
      }
    }
    return result;
  }, [view.principal, view.state.players, view.state.stack, view.tokenArt, view.decision?.ctx.preview_cards]);

  useEffect(() => {
    let active = true;
    function check() {
      void request<Status>(path + "/status").then((next) => {
        if (active) update((current) => next.epoch >= current.epoch ? next : current);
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
    const cache = { images: new Map<string, Asset>(), byAsset: new Map<string, Asset>(), pending: new Map<string, Promise<void>>() };
    packed.current = cache;
    let cancelOriginals: (() => void) | undefined;
    void request<Preload>(path + "/preload", { signal: controller.signal }).then(async (manifest) => {
      if (controller.signal.aborted || (manifest.version ?? "") !== version) return;
      cancelOriginals = queueArtwork(manifest.originals);
      const visibleKeys = new Set([...visibleFaces.values()].map((card) =>
        preloadKey(card.seat, card.oracle, card.face, card.token)));
      const faces = [...manifest.faces].sort((a, b) =>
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
    }).catch(() => { if (!controller.signal.aborted) setManifestVersion(version); });
    return () => { controller.abort(); cancelOriginals?.(); };
  }, [path, status.saved_version, checkingStatus]);

  function loaded(identity: string): Asset | undefined {
    const key = authorized.current.get(identity);
    return assets.current.get(identity) ?? (key ? packed.current.byAsset.get(key) : undefined);
  }

  function load(reference: string, face: VisibleFace, identity: string, version: string): Promise<Asset | null> {
    const scope = identity + ":" + version;
    const key = preloadKey(face.seat, face.oracle, face.face, face.token);
    const known = loaded(identity);
    const confirmed = checked.current.get(scope);
    if (confirmed === null) return Promise.resolve(null);
    if (known && known.asset === confirmed) return Promise.resolve(known);
    const latest = reads.current.get(scope);
    if (latest) return latest;
    const pending = (async () => {
      const cache = packed.current;
      if (face.fromPack) {
        await cache.pending.get(key);
        return cache.images.get(key) ?? null;
      }
      await cache.pending.get(key);
      const query = new URLSearchParams({ reference, face: String(face.face) });
      const preloaded = assets.current.get(identity) ?? cache.images.get(key);
      if (preloaded) query.set("known", preloaded.asset);
      const image = await readArtworkPreview<ImagePayload>(path + "/image?" + query, undefined, 488);
      const asset = previewAsset(image) ?? (preloaded && image.asset === preloaded.asset ? preloaded : null);
      if (asset) {
        authorized.current.set(identity, asset.asset);
        if (authorized.current.size > 1024) authorized.current.delete(authorized.current.keys().next().value!);
        if (cache.byAsset.has(asset.asset)) return asset;
        bytes.current -= assets.current.get(identity)?.src.length ?? 0;
        assets.current.delete(identity);
        assets.current.set(identity, asset);
        bytes.current += asset.src.length;
        while (bytes.current > 32 * 1024 * 1024 || assets.current.size > 32) {
          const [oldest, evicted] = assets.current.entries().next().value!;
          bytes.current -= evicted.src.length;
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
    manifestReady: manifestVersion === (status.saved_version ?? ""),
    revision: view.viewRevision, visibleFaces, load, update, loaded,
    packed: (face) => packed.current.images.get(preloadKey(face.seat, face.oracle, face.face, face.token)),
  }}>{children}</ArtworkContext.Provider>;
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
  const identity = scope?.active && visible
    ? JSON.stringify([
      scope.path, scope.epoch, scope.savedVersion, scope.publicVersion,
      projected.token ? [projected.seat, projected.token] : id, face, projected.oracle, projected.fromPack,
    ]) : "";
  const version = scope?.revision ?? -1;
  const [resolved, setResolved] = useState<{ identity: string; image: Asset | null }>();
  const packOnly = projected?.fromPack;
  const cached = identity && scope && projected
    ? ((packOnly || projected.token) ? scope.packed(projected) : undefined) ?? scope.loaded(identity)
    : undefined;

  useEffect(() => {
    if (!identity || !scope || !projected || cached || packOnly && !scope.manifestReady) return;
    let current = true;
    void scope.load(id, projected, identity, String(version)).then((image) => {
      if (current) setResolved({ identity, image });
    });
    return () => { current = false; };
    // Recheck the authorized face in each projection without clearing a still-current image.
  }, [identity, version, cached, scope?.manifestReady]);

  const artwork = cached ?? (identity && resolved?.identity === identity ? resolved.image ?? undefined : undefined);
  return { artwork, pending: Boolean(visible && (scope?.checkingStatus ||
    (identity && !artwork && resolved?.identity !== identity && scope?.approvedSeats.includes(projected.seat)))) };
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
