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
  publicFaces: ReadonlyMap<string, number>;
  load: (reference: string, face: number, version: string) => Promise<Asset | null>;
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
  const reads = useRef(new Map<string, Promise<Asset | null>>());
  const publicFaces = useMemo(() => {
    const result = new Map<string, number>();
    for (const player of Object.values(record(view.state.players))) {
      const seats = record(player);
      for (const zone of [seats.bf, seats.cmd]) {
        if (!Array.isArray(zone)) continue;
        for (const value of zone) {
          const card = record(value);
          if (typeof card.id === "string" && typeof card.cid === "string" && card.n !== "?" && !card.fd) {
            result.set(card.id, Number(card.face ?? 0));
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

  function load(reference: string, face: number, version: string): Promise<Asset | null> {
    const identity = reference + ":" + face;
    const scope = identity + ":" + version;
    const latest = reads.current.get(scope);
    if (latest) return latest;
    const known = assets.current.get(identity);
    const query = new URLSearchParams({ reference, face: String(face) });
    if (known) query.set("known", known.asset);
    const pending = request<{ png: string | null; asset?: string; card?: ArtworkFace; frame?: ArtworkFrameSpec; crop?: ArtworkCrop }>(
      path + "/image?" + query,
    ).then((image) => {
      if (image.png && image.asset && image.card) {
        const asset = { asset: image.asset, src: "data:image/png;base64," + image.png, card: { ...image.card, crop: image.crop }, frame: image.frame };
        assets.current.set(identity, asset);
        if (assets.current.size > 64) {
          const first = assets.current.keys().next();
          if (!first.done) assets.current.delete(first.value);
        }
        return asset;
      }
      return known && image.asset === known.asset ? known : null;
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
  const visible = Boolean(scope?.active && scope.publicFaces.get(id) === face
    && card.cid && !card.fd && card.n !== "?");
  const version = scope ? scope.epoch + ":" + scope.revision : "";
  const key = visible ? id + ":" + face + ":" + version : "";
  const [resolved, setResolved] = useState<{ key: string; image: Asset }>();

  useEffect(() => {
    if (!key || !scope) return;
    let current = true;
    void scope.load(id, face, version).then((image) => {
      if (current) setResolved(image ? { key, image } : undefined);
    });
    return () => { current = false; };
    // The key includes the authorized public face, view revision and selection epoch.
  }, [key]);

  return key && resolved?.key === key ? resolved.image : undefined;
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
