import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from "react";
import { request } from "./api";
import { artworkPreviewSource, readArtworkPreview, type ArtworkPixels } from "./artworkPreview";
import type { ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkCrop, ArtworkFrameSpec } from "./artwork-frame";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

type Status = { active: boolean; epoch: number; owner_revision?: string; public_version?: string };
type Choice = { deck: string; id: string; name: string };
type OwnChoices = { choices: Choice[]; selected: string | null; default_revision?: string | null; original?: boolean };
const SAVED_ARTWORK = "saved";
type Asset = { asset: string; src: string; card: ArtworkFace; frame?: ArtworkFrameSpec };
type ReadScope = {
  path: string;
  active: boolean;
  epoch: number;
  revision: number;
  visibleFaces: ReadonlyMap<string, { face: number; signature: string }>;
  ownerRevision?: string;
  publicVersion?: string;
  load: (reference: string, face: number, identity: string, version: string) => Promise<Asset | null>;
  update: (status: Status) => void;
};

const ArtworkContext = createContext<ReadScope | null>(null);
const NO_ARTWORK: Status = { active: false, epoch: 0 };

function record(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

export function MatchArtworkProvider({ gameId, view, children }: {
  gameId: string; view: ProjectedView; children: ReactNode;
}) {
  const path = "/api/v1/games/" + encodeURIComponent(gameId) + "/artwork";
  const [status, update] = useState<Status>(NO_ARTWORK);
  const assets = useRef(new Map<string, Asset>());
  const bytes = useRef(0);
  const reads = useRef(new Map<string, Promise<Asset | null>>());
  const checked = useRef(new Map<string, string | null>());
  const visibleFaces = useMemo(() => {
    const result = new Map<string, { face: number; signature: string }>();
    const ownSeat = view.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : null;
    for (const [seat, player] of Object.entries(record(view.state.players))) {
      const seats = record(player);
      for (const zone of seat === ownSeat ? [seats.bf, seats.cmd, seats.hand] : [seats.bf, seats.cmd]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) {
          const card = record(value);
          if (typeof card.id === "string" && typeof card.cid === "string" && card.n !== "?" && !card.fd && !card.tok) {
            result.set(card.id, { face: Number(card.face ?? 0), signature: JSON.stringify(card) });
          }
        }
      }
    }
    return result;
  }, [view]);

  useEffect(() => {
    let active = true;
    function check() {
      void request<Status>(path + "/status").then((next) => {
        if (active) update((current) => next.epoch >= current.epoch ? next : current);
      }).catch(() => { if (active) update(NO_ARTWORK); });
    }
    check();
    const timer = window.setInterval(check, 5_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [path]);

  function load(reference: string, face: number, identity: string, version: string): Promise<Asset | null> {
    const scope = identity + ":" + version;
    const known = assets.current.get(identity);
    const confirmed = checked.current.get(scope);
    if (confirmed === null) return Promise.resolve(null);
    if (known && known.asset === confirmed) return Promise.resolve(known);
    const latest = reads.current.get(scope);
    if (latest) return latest;
    const query = new URLSearchParams({ reference, face: String(face) });
    if (known) query.set("known", known.asset);
    const pending = readArtworkPreview<ArtworkPixels & { asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop }>(
      path + "/image?" + query,
    ).then((image) => {
      const src = artworkPreviewSource(image);
      if (src && image.asset && image.card) {
        const asset = { asset: image.asset, src, card: { ...image.card, crop: image.crop }, frame: image.frame };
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
      return known && image.asset === known.asset ? known : null;
    }).then((asset) => {
      checked.current.set(scope, asset?.asset ?? null);
      if (checked.current.size > 64) checked.current.delete(checked.current.keys().next().value!);
      return asset;
    }).catch(() => null).finally(() => { reads.current.delete(scope); });
    reads.current.set(scope, pending);
    return pending;
  }

  return <ArtworkContext.Provider value={{
    path, active: status.active, epoch: status.epoch, ownerRevision: status.owner_revision, publicVersion: status.public_version,
    revision: view.viewRevision, visibleFaces, load, update,
  }}>{children}</ArtworkContext.Provider>;
}

export function useMatchArtwork(value: JsonValue | undefined, face: number): Asset | undefined {
  const scope = useContext(ArtworkContext);
  const card = record(value);
  const id = typeof card.id === "string" ? card.id : "";
  const projected = scope?.visibleFaces.get(id);
  const identity = scope?.active && projected?.face === face
    && card.cid && !card.fd && !card.tok && card.n !== "?" && projected.signature === JSON.stringify(card)
    ? JSON.stringify([scope.path, scope.epoch, scope.ownerRevision, scope.publicVersion, id, projected.signature]) : "";
  const version = scope?.revision ?? -1;
  const [resolved, setResolved] = useState<{ identity: string; revision: number; image: Asset }>();

  useEffect(() => {
    if (!identity || !scope) { setResolved(undefined); return; }
    let current = true;
    void scope.load(id, face, identity, String(version)).then((image) => {
      if (current) setResolved(image ? { identity, revision: version, image } : undefined);
    });
    return () => { current = false; };
    // Recheck the authorized face in each projection without clearing a still-current image.
  }, [identity, version]);

  return identity && resolved?.identity === identity && resolved.revision <= version ? resolved.image : undefined;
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
    <p>Your saved artwork is visible to you. Choose a revision to share its public card faces with the table.</p>
    {error && <p role="alert">{error}</p>}
    {own && (
      <div className="stack-form">
        {own.choices.length === 0 && <p>No approved artwork matches your submitted deck.</p>}
        <label>Artwork revision
          <select aria-label="Match artwork revision" value={selected} disabled={busy}
            onChange={(event) => setSelected(event.target.value)}>
            <option value={SAVED_ARTWORK}>Saved deck artwork (only you)</option>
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
