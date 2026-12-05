import { createContext, type ReactNode, useContext, useEffect, useMemo, useRef, useState } from "react";
import { request } from "./api";
import type { ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkCrop, ArtworkFrameSpec } from "./artwork-frame";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";

type Status = { active: boolean; epoch: number };
type Choice = { deck: string; id: string; name: string };
type OwnChoices = { choices: Choice[]; selected: string | null };
type Asset = { asset: string; src: string; card: ArtworkFace; frame?: ArtworkFrameSpec };
type ReadScope = {
  path: string;
  active: boolean;
  epoch: number;
  revision: number;
  publicFaces: ReadonlyMap<string, { face: number; signature: string }>;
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
  const publicFaces = useMemo(() => {
    const result = new Map<string, { face: number; signature: string }>();
    for (const player of Object.values(record(view.state.players))) {
      const seats = record(player);
      for (const zone of [seats.bf, seats.cmd]) {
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
    const pending = request<{ png: string | null; asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop }>(
      path + "/image?" + query,
    ).then((image) => {
      if (image.png && image.asset && image.card) {
        const asset = { asset: image.asset, src: "data:image/png;base64," + image.png, card: { ...image.card, crop: image.crop }, frame: image.frame };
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
    path, active: status.active, epoch: status.epoch, revision: view.viewRevision, publicFaces, load, update,
  }}>{children}</ArtworkContext.Provider>;
}

export function useMatchArtwork(value: JsonValue | undefined, face: number): Asset | undefined {
  const scope = useContext(ArtworkContext);
  const card = record(value);
  const id = typeof card.id === "string" ? card.id : "";
  const projected = scope?.publicFaces.get(id);
  const identity = scope?.active && projected?.face === face
    && card.cid && !card.fd && !card.tok && card.n !== "?" && projected.signature === JSON.stringify(card)
    ? JSON.stringify([scope.path, scope.epoch, id, projected.signature]) : "";
  const version = scope?.revision ?? -1;
  const [resolved, setResolved] = useState<{ identity: string; revision: number; image: Asset }>();

  useEffect(() => {
    if (!identity || !scope) { setResolved(undefined); return; }
    let current = true;
    void scope.load(id, face, identity, String(version)).then((image) => {
      if (current) setResolved(image ? { identity, revision: version, image } : undefined);
    });
    return () => { current = false; };
    // Validate every new projection. Keep a confirmed image visible across unrelated changes.
  }, [identity, version]);

  return identity && resolved?.identity === identity && resolved.revision <= version ? resolved.image : undefined;
}

export function useMatchArtworkCrop(value: JsonValue | undefined, face: number): Asset | undefined {
  const artwork = useMatchArtwork(value, face);
  return artwork?.card.artwork_kind === "full_card" ? undefined : artwork;
}

export function MatchArtworkMenu() {
  const scope = useContext(ArtworkContext);
  const [opened, setOpened] = useState(false);
  const [own, setOwn] = useState<OwnChoices>();
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = scope?.path;
  useEffect(() => {
    if (!opened || !path) return;
    let current = true;
    void request<OwnChoices>(path + "/mine").then((value) => {
      if (current) { setOwn(value); setSelected(value.selected ?? ""); }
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
        method: "PUT", body: JSON.stringify({ deck: choice?.deck ?? null, revision: choice?.id ?? null }),
      });
      scope.update(status);
      setOwn({ ...own, selected: choice?.id ?? null });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t select match artwork.");
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>Match artwork</summary>
    <p>Share the approved artwork for this match’s public card faces.</p>
    {error && <p role="alert">{error}</p>}
    {own && (
      <div className="stack-form">
        {own.choices.length === 0 && <p>No approved artwork matches your submitted deck.</p>}
        <label>Artwork revision
          <select aria-label="Match artwork revision" value={selected} disabled={busy}
            onChange={(event) => setSelected(event.target.value)}>
            <option value="">Original artwork</option>
            {own.choices.map((choice) => <option key={choice.id} value={choice.id}>{choice.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary-button" disabled={busy || selected === (own.selected ?? "")}
          onClick={() => void apply()}>Apply artwork to this match</button>
      </div>
    )}
  </details>;
}
