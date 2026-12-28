import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage, request, type SavedDeck } from "./api";
import { artworkPath as deckArtworkRoute } from "./lobbyRoutes";
import { usePersonalModel } from "./PersonalModels";
import { ArtworkTemplateGrid } from "./ArtworkTemplateGallery";
import { SaveVisibilityDialog } from "./SaveVisibilityDialog";
import { CardSearchField } from "./CardSearchFields";
import { artworkPreviewSource, readArtworkPreview, type ArtworkPixels } from "./artworkPreview";
import "./creator-templates.css";

export type CreatorRecipe = { id: string; name: string; brief: string; creator: string; public: boolean; example: string; preview: string };
type Page = { templates: CreatorRecipe[]; has_more: boolean };
const base = "/api/v1/me/artwork/templates";
const gallery = "/api/v1/public/artwork/templates";
const pendingKey = "null-priority:template-selection:";
const message = (error: unknown) => errorMessage(error, "Could not complete the template request.");

// Only the selection crosses routes. Recheck visibility before loading the recipe.
export async function takeTemplate(path: string, signal: AbortSignal) {
  const key = pendingKey + path;
  const pending = sessionStorage.getItem(key);
  if (!pending) return;
  const [source, id] = pending.split("/");
  if (!/^[a-f0-9]{32}$/.test(id)) return;
  const data = await request<Page>((source === "mine" ? base : gallery) + "?template=" + id, { signal, cache: "no-store" });
  if (signal.aborted) return;
  sessionStorage.removeItem(key);
  const template = data.templates.find(t => t.id === id);
  if (!template) throw new Error("This template is no longer available.");
  return template;
}

export function CreatorGallery({ mine, onUse, onClose }: {
  mine: boolean; onUse?: (value: CreatorRecipe) => void; onClose?: () => void;
}) {
  const [search, setSearch] = useState("");
  const { artwork } = usePersonalModel();
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState<Page>();
  const [active, setActive] = useState<CreatorRecipe>();
  const [decks, setDecks] = useState<SavedDeck[]>();
  const [deck, setDeck] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [removing, setRemoving] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    setData(undefined); setError("");
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ q: search, offset: String(offset) });
      request<Page>((mine ? base : gallery) + "?" + params, { signal: controller.signal, cache: "no-store" })
        .then(result => { if (!controller.signal.aborted) setData(result); })
        .catch(err => { if (!controller.signal.aborted) setError(message(err)); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [search, offset, reload, mine]);
  useEffect(() => {
    if (!active) return;
    dialog.current?.showModal();
    if (onUse || !artwork) return;
    const controller = new AbortController();
    api.savedDecks(controller.signal).then(result => {
      if (!controller.signal.aborted) setDecks(result.decks.filter(row => !row.archived));
    }).catch(() => { if (!controller.signal.aborted) setDecks([]); });
    return () => controller.abort();
  }, [active, onUse, artwork]);
  async function change(visibility?: boolean) {
    if (!active || busy) return;
    setConfirm(false); setBusy(true); setError("");
    try {
      await request(base + "/" + active.id, visibility === undefined ? { method: "DELETE" }
        : { method: "PUT", body: JSON.stringify({ public: visibility }) });
      dialog.current?.close();
      setOffset(0); setReload(v => v + 1);
    } catch (err) { setError(message(err)); } finally { setBusy(false); }
  }
  const image = (item: CreatorRecipe) => <img src={"data:image/webp;base64," + item.preview} alt={item.example + " in " + item.name} loading="lazy" />;
  return <section className="creator-templates">
    <h2>{mine ? "My templates" : "Community templates"}</h2>
    <p>{mine ? "Save a recipe and sample card in a deck’s Artwork tab. Only you can see private templates."
      : "Explore styles shared by other creators. Try one on your own cards without changing the original."}</p>
    <div className="workbench-toolbar">
      <CardSearchField label="Search creator templates" placeholder="Template, creator or card" value={search}
        onQueryChange={q => { setOffset(0); setSearch(q.slice(0, 100)); }} />
      {onClose && <button type="button" className="secondary-button" onClick={onClose}>Back to card</button>}
    </div>
    {!active && error && <p role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading templates…</p>}
    {data && !data.templates.length && <p role="status">{search ? "No matching templates." : mine ? "No saved templates yet." : "No public templates yet."}</p>}
    {data && <ArtworkTemplateGrid tiles={data.templates.map(t => ({ id: t.id, name: t.name, image: image(t),
      example: t.example + " · by " + t.creator, status: mine ? <small>{t.public ? "Public" : "Private"}</small> : undefined }))}
      onOpen={id => setActive(data.templates.find(t => t.id === id))} />}
    <div className="workbench-toolbar">
      {offset > 0 && <button type="button" onClick={() => setOffset(v => v - 12)}>Previous page</button>}
      {data?.has_more && <button type="button" onClick={() => setOffset(v => v + 12)}>Next page</button>}
    </div>
    <dialog ref={dialog} aria-label="Creator template" onClose={e => {
      if (e.target !== e.currentTarget) return;
      setActive(undefined); setDecks(undefined); setDeck(""); setRemoving(false); setConfirm(false); setError("");
    }}>
      {active && <div className="public-artwork-detail">
        {image(active)}
        <div>
          <h2>{active.name}</h2>
          <p>{active.example} · by {active.creator} · {active.public ? "Public" : "Private"}</p>
          <details><summary>View recipe</summary><p className="creator-brief">{active.brief}</p></details>
          {artwork && !onUse && (decks?.length ? <label>Try on a deck<select value={deck} onChange={e => setDeck(e.target.value)}>
            <option value="">Choose one of your decks</option>
            {decks.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
          </select></label> : <p>{decks ? "Sign in and save a deck to try this recipe." : "Loading decks…"}</p>)}
          {error && <p role="alert">{error}</p>}
          <div className="workbench-toolbar">
            {artwork && <button type="button" disabled={busy || (!onUse && !deck)} onClick={() => {
              if (onUse) { dialog.current?.close(); onUse(active); return; }
              try {
                sessionStorage.setItem(pendingKey + "/api/v1/me/decks/" + deck + "/artwork", (mine ? "mine/" : "public/") + active.id);
                window.location.assign("/" + deckArtworkRoute(deck));
              } catch (err) { setError(message(err)); }
            }}>Use this template</button>}
            {mine && <button type="button" className="secondary-button" disabled={busy}
              onClick={() => active.public ? void change(false) : setConfirm(true)}>{active.public ? "Make private" : "Make public"}</button>}
            {mine && <button type="button" className="secondary-button" disabled={busy}
              onClick={() => removing ? void change() : setRemoving(true)}>{removing ? "Confirm deletion" : "Delete template"}</button>}
            <button type="button" className="quiet-button" disabled={busy} onClick={() => dialog.current?.close()}>Close</button>
          </div>
          {confirm && <SaveVisibilityDialog kind="template" onCancel={() => setConfirm(false)} onSave={value => void change(value)} />}
        </div>
      </div>}
    </dialog>
  </section>;
}

export type Sample = { label: string; url: string; oracle: string; face: number; candidate?: string; revision?: string; copy_number?: number };
export type RenderOption = { key: string; label: string; pending: boolean; failed?: string; ready?: Sample };

export function SaveCreatorTemplate({ path, digest, brief, samples, targets, start, disabled, onClose }: {
  path: string; digest: string; brief: string; samples: Sample[]; targets: RenderOption[]; start: (key: string) => boolean;
  disabled: boolean; onClose: (saved?: string) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState("");
  const [publish, setPublish] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [choice, setChoice] = useState(samples[0]?.url ?? "");
  const [target, setTarget] = useState(targets[0]?.key ?? "");
  const [rendered, setRendered] = useState("");
  const [applied, setApplied] = useState("");
  const [preview, setPreview] = useState<ArtworkPixels & { image_sha256: string; url: string }>();
  const card = targets.find(t => t.key === target);
  const selected = choice ? samples.find(s => s.url === choice) : rendered === target ? card?.ready : undefined;
  const url = selected?.url;
  const image = preview?.url === url ? preview : undefined;
  useEffect(() => { const node = ref.current!; node.showModal(); return () => node.close(); }, []);
  useEffect(() => {
    setApplied(""); setPreview(undefined); setError("");
    if (!url) return;
    const controller = new AbortController();
    readArtworkPreview<ArtworkPixels & { image_sha256: string }>(url, controller.signal, 488)
      .then(value => { if (!controller.signal.aborted) setPreview({ ...value, url }); })
      .catch(err => { if (!controller.signal.aborted) setError(message(err)); });
    return () => controller.abort();
  }, [url]);
  async function save(isPublic: boolean) {
    if (!selected || !image || busy || applied !== image.image_sha256) return;
    setBusy(true); setConfirm(false); setError("");
    const { oracle, face, copy_number, candidate, revision } = selected;
    try {
      await request(path + "/templates", { method: "POST", body: JSON.stringify({
        name: name.trim(), public: isPublic, brief, deck_revision: digest, image_sha256: image.image_sha256,
        oracle, face, copy_number, candidate, revision,
      }) });
      onClose(isPublic ? "Published to Community and saved in My templates." : "Saved privately in My templates.");
    } catch (err) { setError(message(err)); setBusy(false); }
  }
  return createPortal(<dialog className="creator-save" ref={ref} aria-labelledby="creator-heading"
    onCancel={e => { e.preventDefault(); if (!busy) onClose(); }}>
    <h2 id="creator-heading">Save template</h2>
    <p>Show how your recipe looks on a card. This won’t replace any deck artwork.</p>
    <label>Template name<input maxLength={80} value={name} onChange={e => setName(e.target.value)} /></label>
    <label>Sample image<select value={choice} onChange={e => { setChoice(e.target.value); setRendered(""); }}>
      {samples.map(s => <option key={s.url} value={s.url}>{s.label}</option>)}
      <option value="">Generate a new sample</option>
    </select></label>
    {!choice && <>
      <label>Example card<select value={target} onChange={e => { setTarget(e.target.value); setRendered(""); }}>
        {targets.map(t => <option key={t.key} value={t.key}>{t.label}</option>)}
      </select></label>
      {disabled && <small>Sample generation needs an available render slot and artwork access. You can still use a matching saved sample.</small>}
      <button type="button" disabled={disabled || !card || card.pending} onClick={() => {
        if (start(target)) setRendered(target);
        else setError("This card can’t start a render right now. Check the card settings.");
      }}>{card?.pending ? "Rendering…" : "Generate sample"}</button>
      {rendered === target && card?.failed && <p role="alert">{card.failed}</p>}
    </>}
    {image && artworkPreviewSource(image) && <div className="creator-sample">
      <img src={artworkPreviewSource(image)} alt={selected?.label} />
      <button type="button" className="secondary-button" aria-pressed={applied === image.image_sha256}
        onClick={() => setApplied(image.image_sha256)}>{applied ? "Sample selected" : "Use this sample"}</button>
    </div>}
    <details><summary>Review recipe</summary><p className="creator-brief">{brief}</p></details>
    <label className="creator-visibility"><input type="checkbox" checked={publish} onChange={e => setPublish(e.target.checked)} />
      Public · Let other creators discover and use this template</label>
    <small>A public template shares your display name, this sample and the complete recipe, including written directions.</small>
    {error && <p role="alert">{error}</p>}
    <div className="workbench-toolbar">
      <button type="button" disabled={busy || !name.trim() || !applied || applied !== image?.image_sha256}
        onClick={() => publish ? setConfirm(true) : void save(false)}>Save template</button>
      <button type="button" className="secondary-button" disabled={busy} onClick={() => onClose()}>Cancel</button>
    </div>
    {confirm && <SaveVisibilityDialog kind="template" onSave={value => void save(value)} onCancel={() => setConfirm(false)} />}
  </dialog>, document.body);
}
