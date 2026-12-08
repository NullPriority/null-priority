import { useEffect, useRef, useState } from "react";
import { api, request, type CatalogDeckCard } from "./api";
import type { ArtworkFace } from "./ArtworkCardFace";
import { DeckCardSearch } from "./DeckCardSearch";
import { ArtworkBaseControls, ArtworkSourceImage, artworkInputPrinting, studioPrintingSource } from "./ArtworkBaseSource";
import { normalizeRecipeSearch, selectableArtworkRecipes } from "./artworkCuratedRecipes";
import {
  adminTemplatesPath, customizeArtworkTemplate, defaultTemplateSource, templateImage, templateSources,
  type ManagedTemplate, type ManagedTemplateCatalog, type TemplateIngredients, type TemplateJobState,
  type TemplateRun, type TemplateSource,
} from "./artworkGalleryManagement";
import { artworkCreativeDistances, artworkTemplateGroups, artworkTemplates, combineArtworkBrief, recipeDirections, specialtyArtworkIngredients } from "./artworkTemplates";
import "./artwork-template-management.css";

type Preset = typeof selectableArtworkRecipes[number];

function pngFile(file: File) {
  return new Promise<string>((resolve, reject) => {
    if (file.size > 5 * 1024 * 1024) {
      reject(new Error("Choose a PNG under 5 MiB."));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string"
      ? resolve(reader.result.slice(reader.result.indexOf(",") + 1))
      : reject(new Error("Couldn’t read the preview."));
    reader.onerror = () => reject(new Error("Couldn’t read the preview."));
    reader.readAsDataURL(file);
  });
}

function downloadTemplates(presets: readonly Preset[], rows: ReadonlyMap<string, ManagedTemplate>) {
  const templates = presets.map(preset => {
    const row = rows.get(preset.id);
    const current = customizeArtworkTemplate(preset, row);
    return {
      id: preset.id, name: current.name, collection: preset.family, example: row?.settings.source?.card_name ?? preset.card,
      source: row?.settings.source ?? defaultTemplateSource(preset),
      recipe: combineArtworkBrief("", current.recipe),
    };
  });
  const file = new Blob([JSON.stringify({ schema_version: 1, templates }, null, 2) + "\n"], {type:"application/json"});
  const href = URL.createObjectURL(file);
  const download = document.createElement("a");
  download.href = href;
  download.download = presets.length === 1 ? presets[0].id + ".json" : "artwork-templates.json";
  download.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

const jobLabels: Record<TemplateJobState, string> = {
  waiting: "Queued", working: "Generating", ready: "Draft generated", failed: "Generation failed",
  cancelled: "Cancelled", superseded: "Template changed during generation",
};

function sourceImage(source: TemplateSource, name: string) {
  // Use the same printing UUID as the renderer, even when set coordinates are also available.
  return studioPrintingSource(name, source.oracle, source.face, { scryfall_id: source.printing.scryfall_id });
}

function printingLabel(source: TemplateSource) {
  const { set_code, collector_number, language, scryfall_id } = source.printing;
  return [set_code?.toUpperCase(), collector_number, language].filter(Boolean).join(" ") || scryfall_id;
}

export default function ArtworkTemplateManagement() {
  const [rows, setRows] = useState<Map<string, ManagedTemplate>>();
  const [run, setRun] = useState<TemplateRun | null>(null);
  const [available, setAvailable] = useState(false);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState(selectableArtworkRecipes[0].id);
  const [error, setError] = useState("");
  const [dispatching, setDispatching] = useState(false);
  const [approved, setApproved] = useState(0);
  const changes = useRef(0);
  const refreshNeeded = useRef(false);
  const active = Boolean(run?.active || run?.stopping);
  useEffect(() => {
    const control = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      const revision = changes.current;
      try {
        const result = await request<ManagedTemplateCatalog>(adminTemplatesPath, {signal:control.signal, cache:"no-store"});
        if (control.signal.aborted || revision !== changes.current) return;
        setRows(new Map(result.templates.map(row => [row.template, row])));
        setRun(result.run);
        setAvailable(result.generation_available);
        refreshNeeded.current = false;
      } catch (caught) {
        if (!control.signal.aborted && !active) setError(caught instanceof Error ? caught.message : "Couldn’t load templates.");
      } finally {
        if (!control.signal.aborted && (active || refreshNeeded.current)) timer = setTimeout(refresh, 1200);
      }
    }
    void refresh();
    return () => { control.abort(); clearTimeout(timer); };
  }, [active]);

  function saveRow(next: ManagedTemplate) {
    changes.current += 1;
    setRows(current => new Map(current).set(next.template, next));
  }

  async function dispatch(presets?: readonly Preset[], collection = false) {
    if (!rows || dispatching) return;
    setDispatching(true);
    setError("");
    changes.current += 1;
    try {
      const templates = presets?.map(preset => {
        const row = rows.get(preset.id);
        return {
          template: preset.id, version: row?.version ?? 0,
          source: row?.settings.source ?? defaultTemplateSource(preset),
          recipe: combineArtworkBrief("", customizeArtworkTemplate(preset, row).recipe),
        };
      });
      const result = await request<{run: TemplateRun | null}>(adminTemplatesPath + "/queue" + (templates ? "" : "/stop"),
        { method: "POST", body: templates ? JSON.stringify({templates, collection}) : undefined });
      changes.current += 1;
      refreshNeeded.current = true;
      setRun(result.run);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t update the draft queue.");
    } finally {
      setDispatching(false);
    }
  }

  const pendingApproval = [...(rows?.values() ?? [])].flatMap(row =>
    row.draft && row.version === row.draft_version
      ? [{template: row.template, digest: row.draft, version: row.version, reviewed: true}] : [],
  );

  async function approveAllDrafts() {
    setDispatching(true);
    setError("");
    setApproved(0);
    try {
      const result = await request<{templates: ManagedTemplate[]}>(adminTemplatesPath + "/approve", {
        method: "POST", body: JSON.stringify({templates: pendingApproval}),
      });
      changes.current += 1;
      setRows(current => new Map([...(current ?? []), ...result.templates.map(row => [row.template, row] as const)]));
      setApproved(result.templates.length);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t approve the drafts.");
    } finally {
      setDispatching(false);
    }
  }

  const query = normalizeRecipeSearch(filter.trim());
  const visible = selectableArtworkRecipes.filter(preset => customizeArtworkTemplate(preset, rows?.get(preset.id)).searchText.includes(query));
  const preset = visible.find(item => item.id === selected) ?? visible[0];
  const states = new Map(run?.templates.map(item => [item.template, item.state]));
  const finished = run ? run.templates.length - (run.counts.waiting ?? 0) - (run.counts.working ?? 0) : 0;
  return <section className="admin-panel artwork-template-management" aria-label="Artwork templates">
    <div className="admin-panel-heading">
      <h2>Artwork templates</h2>
      <button type="button" className="secondary-button" disabled={!rows}
        onClick={() => rows && downloadTemplates(selectableArtworkRecipes, rows)}>Download all template JSON</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!error && !rows && <p role="status">Loading templates…</p>}
    {rows && <>
      <div className="admin-actions">
        <button type="button" disabled={!available || active || dispatching}
          onClick={() => void dispatch(selectableArtworkRecipes, true)}>Generate all drafts</button>
        {active && <button type="button" className="secondary-button" disabled={dispatching || run?.stopping}
          onClick={() => void dispatch()}>Cancel generation</button>}
        {pendingApproval.length > 0 && <button type="button" className="secondary-button" disabled={active || dispatching}
          onClick={() => void approveAllDrafts()}>Approve all drafts ({pendingApproval.length})</button>}
      </div>
      {approved > 0 && <p role="status">{approved} previews published.</p>}
      {!available && <p>Draft generation is unavailable. You can upload a preview PNG.</p>}
      {run && <div className="artwork-template-progress" role="status">
        <progress aria-label="Template draft progress" value={finished} max={run.templates.length} />
        <span>{finished} of {run.templates.length} processed
          {Object.entries(run.counts).map(([state, amount]) => " · " + amount + " " + jobLabels[state as TemplateJobState].toLowerCase()).join("")}
          {run.stopping && " · Cancelling…"}</span>
      </div>}
      <div className="artwork-template-management-picker">
        <label>Find a template<input type="search" value={filter} onChange={event => setFilter(event.currentTarget.value)} /></label>
        <label>Template<select value={preset?.id ?? ""} onChange={event => setSelected(event.currentTarget.value)}>
          {!preset && <option value="">No matching templates</option>}
          {visible.map(item => {
            const row = rows.get(item.id);
            const job = states.get(item.id);
            return <option key={item.id} value={item.id}>{customizeArtworkTemplate(item, row).name}
              {" · " + (row?.settings.source?.card_name ?? item.card)}{job && " · " + jobLabels[job]}</option>;
          })}
        </select></label>
      </div>
      {preset && <TemplateEditor key={preset.id + "/" + (rows.get(preset.id)?.version ?? 0)} preset={preset} row={rows.get(preset.id)}
        job={states.get(preset.id)} canGenerate={available && !run?.stopping && !dispatching}
        onGenerate={() => void dispatch([preset])} onSave={saveRow}
        onExport={() => downloadTemplates([preset], rows)} />}
    </>}
  </section>;
}

function TemplateEditor({preset, row, job, canGenerate, onGenerate, onSave, onExport}: {
  preset: Preset; row?: ManagedTemplate; job?: TemplateJobState; canGenerate: boolean;
  onGenerate: () => void; onSave: (row: ManagedTemplate) => void; onExport: () => void;
}) {
  const current = customizeArtworkTemplate(preset, row);
  const initial = {
    name: current.name, direction: current.recipe.override, distance: current.recipe.creativeDistance ?? "new-scene",
    source: row?.settings.source ?? defaultTemplateSource(preset), ingredients: row?.settings.ingredients ?? {},
  };
  const [name, setName] = useState(initial.name);
  const [direction, setDirection] = useState(initial.direction);
  const [distance, setDistance] = useState(initial.distance);
  const [source, setSource] = useState(initial.source);
  const [ingredients, setIngredients] = useState<TemplateIngredients>(initial.ingredients);
  const [draftImage, setDraftImage] = useState<{digest: string; src: string}>();
  const [reviewedDigest, setReviewedDigest] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{error: boolean; text: string}>();
  const locked = useRef(false);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const sourceName = source.card_name ?? preset.card;
  const publishedName = row?.published_card ?? preset.card;
  const endpoint = adminTemplatesPath + "/" + preset.id;
  const version = row?.version ?? 0;
  const draft = row?.draft;
  const dirty = name.trim() !== initial.name || direction.trim() !== initial.direction || distance !== initial.distance
    || source.oracle !== initial.source.oracle || source.face !== initial.source.face
    || source.printing.scryfall_id !== initial.source.printing.scryfall_id
    || artworkTemplateGroups.some(([group]) => group !== "overlap" && ingredients[group] !== initial.ingredients[group]);
  const draftCurrent = row?.draft_version === version;
  const reviewSource = row?.draft_source ?? initial.source;
  const reviewName = reviewSource.card_name ?? preset.card;
  const jobPending = job === "waiting" || job === "working";
  const retry = job === "failed" || job === "cancelled" || job === "superseded";
  const [verifiedFields, setVerifiedFields] = useState<{key: string; card: ArtworkFace}>();
  const [fieldsError, setFieldsError] = useState("");
  const [loadedDraft, setLoadedDraft] = useState("");
  const reviewKey = reviewSource.oracle + "/" + reviewSource.face;
  const canonical = verifiedFields?.key === reviewKey ? verifiedFields.card : undefined;
  const visibleDraft = draftImage?.digest === draft ? draftImage?.src : undefined;

  useEffect(() => {
    if (!draft) return;
    const control = new AbortController();
    const digest = draft;
    void request<{png: string}>(endpoint + "/draft/" + digest, {signal:control.signal,cache:"no-store"})
      .then(result => { if (!control.signal.aborted) setDraftImage({digest,src:"data:image/png;base64,"+result.png}); },
        caught => { if (!control.signal.aborted) setMessage({error:true,text:caught.message}); });
    return () => control.abort();
  }, [draft, endpoint]);

  useEffect(() => {
    if (!draft || !draftCurrent) return;
    const control = new AbortController();
    setFieldsError("");
    void request<{card: ArtworkFace}>(adminTemplatesPath + "/source/" + reviewKey, {signal:control.signal})
      .then(result => { if (!control.signal.aborted) setVerifiedFields({key:reviewKey, card:result.card}); },
        caught => { if (!control.signal.aborted) setFieldsError(caught.message); });
    return () => control.abort();
  }, [draft, draftCurrent, reviewKey]);

  async function update(method: string, suffix: string, body: () => unknown | Promise<unknown>, text: string) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setMessage(undefined);
    try {
      const next = await request<ManagedTemplate>(endpoint + suffix, {method, body:JSON.stringify(await body())});
      onSave(next);
      setReviewedDigest("");
      setMessage({error:false,text});
    } catch (error) {
      setMessage({error:true,text:error instanceof Error ? error.message : "Template change failed."});
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  async function chooseSourceCard(card: CatalogDeckCard) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setMessage(undefined);
    try {
      const pinned = templateSources[card.name];
      if (pinned && pinned.oracle.startsWith(card.cid)) {
        setSource({...pinned, card_name:card.name});
      } else {
        const result = await api.deckPrintings(card.name, 1, false);
        const printing = artworkInputPrinting(result.printings.find(option => option.printing.scryfall_id)?.printing);
        if (!printing?.scryfall_id || !result.cid.startsWith(card.cid)) {
          throw new Error("No verified source printing was found for this card.");
        }
        setSource({oracle:result.cid, face:0, printing, card_name:result.name});
      }
    } catch (caught) {
      setMessage({error:true,text:caught instanceof Error ? caught.message : "Couldn’t choose the source card."});
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  return <>
    <button type="button" className="secondary-button" onClick={() => {
      reviewHeading.current?.scrollIntoView({block:"start"});
      reviewHeading.current?.focus({preventScroll:true});
    }}>Go to preview approval</button>
    <form className="artwork-template-management-settings" onSubmit={event => {
      event.preventDefault();
      const settings = {name, direction, creative_distance:distance, source, ingredients};
      const recipe = combineArtworkBrief("", customizeArtworkTemplate(preset, {template:preset.id,published:null,settings}).recipe);
      void update("PUT", "", () => ({version, ...settings, recipe}), "Template saved.");
    }}>
      <label>Template name<input value={name} maxLength={120} required disabled={busy}
        onChange={event => setName(event.currentTarget.value)} /></label>
      <label>Creative distance<select value={distance} disabled={busy}
        onChange={event => setDistance(event.currentTarget.value as typeof distance)}>
        {artworkCreativeDistances.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
      </select></label>
      <label>Visual direction<textarea rows={4} value={direction} maxLength={1800} disabled={busy}
        onChange={event => setDirection(event.currentTarget.value)} /></label>
      <p>Source card · {sourceName} · {printingLabel(source)}</p>
      <details><summary>Change source card</summary>
        <DeckCardSearch onChoose={card => void chooseSourceCard(card)} disabled={busy} />
      </details>
      <div className="artwork-template-management-source">
        <ArtworkSourceImage label="Selected printing" name={sourceName} src={sourceImage(source, sourceName)} />
        <ArtworkBaseControls key={source.oracle} name={sourceName} oracle={source.oracle} face={source.face}
          printing={source.printing} busy={busy}
          onChoose={printing => {
            const input = artworkInputPrinting(printing);
            if (!input?.scryfall_id) {
              setMessage({error:true,text:"Choose a printing with a verified identifier."});
              return;
            }
            setSource({...source, printing:input});
          }} onReset={source.printing.scryfall_id !== defaultTemplateSource(preset).printing.scryfall_id
            ? () => setSource(defaultTemplateSource(preset)) : undefined} />
      </div>
      <details><summary>Recipe and ingredients</summary>
        <div className="artwork-template-management-picker">
          {artworkTemplateGroups.map(([group, label]) => {
            if (group === "overlap") return null;
            const defaultId = preset.recipe.choices[group];
            const id = ingredients[group] === undefined ? defaultId : ingredients[group];
            const options = artworkTemplates.filter(option => option.group === group
              && (!specialtyArtworkIngredients.has(option.id) || option.id === id || option.id === defaultId));
            return <label key={group}>{label}
              <select value={id ?? ""} disabled={busy} onChange={event => {
                const next = event.currentTarget.value || null;
                setIngredients(old => {
                  const saved = {...old};
                  if ((next ?? undefined) === defaultId) delete saved[group];
                  else saved[group] = next;
                  return saved;
                });
              }}>
                <option value="">No ingredient</option>
                {options.map(option => <option key={option.id} value={option.id}>{option.title}</option>)}
              </select>
            </label>;
          })}
        </div>
        <ul>{recipeDirections(customizeArtworkTemplate(preset, {template:preset.id,published:null,
          settings:{ingredients,creative_distance:distance}}).recipe).map((line,index) => <li key={index}>{line}</li>)}</ul>
      </details>
      <div className="admin-actions">
        <button type="submit" disabled={busy || !name.trim() || !dirty}>Save recipe</button>
        <button type="button" disabled={!canGenerate || busy || dirty || jobPending} onClick={onGenerate}>
          {retry ? "Retry draft" : "Generate draft"}
        </button>
        <button type="button" className="secondary-button" disabled={busy || dirty} onClick={onExport}>Download this template JSON</button>
        {job && <span role="status">{jobLabels[job]}</span>}
      </div>
    </form>
    <section className="artwork-template-management-review" aria-label="Preview approval">
      <h3 ref={reviewHeading} tabIndex={-1}>Preview approval</h3>
      <div className="artwork-template-management-comparison">
        <ArtworkSourceImage label="Public preview" name={current.name + " on " + publishedName} src={templateImage(preset.id,row?.published)} />
        {draft && <ArtworkSourceImage label="Draft preview" name={current.name + " on " + reviewName} src={visibleDraft}
          onLoad={() => setLoadedDraft(draft)} />}
        {draft && draftCurrent && <div>
          <ArtworkSourceImage label="Source printing" name={reviewName} src={sourceImage(reviewSource, reviewName)} />
          <p>{reviewName} · {printingLabel(reviewSource)}</p>
        </div>}
        {draft && draftCurrent && canonical && <CanonicalFields card={canonical} />}
      </div>
      {fieldsError && draft && draftCurrent && <p role="alert">{fieldsError}</p>}
      <label>{draft ? "Replace draft with PNG" : "Upload preview PNG"}<input type="file" accept="image/png" disabled={busy || dirty}
        onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void update("PUT","/draft",async () => ({version,source:initial.source,png:await pngFile(file)}),"Draft ready for review.");
        }} /></label>
      {dirty && <p>Save the recipe before generating or changing its preview.</p>}
      {draft && !draftCurrent && <p>The recipe has changed since this draft was added. Generate or upload a new preview to review.</p>}
      {draft && draftCurrent && <>
        <label className="artwork-template-review-check"><input type="checkbox" disabled={busy || dirty || !canonical || loadedDraft !== draft}
          checked={reviewedDigest === draft} onChange={event => setReviewedDigest(event.currentTarget.checked ? draft : "")} />
          I reviewed this draft against the source printing and canonical card fields.</label>
        <button type="button" disabled={busy || dirty || !canonical || loadedDraft !== draft || reviewedDigest !== draft}
          onClick={() => void update("POST","/approve",() => ({version,digest:draft,reviewed:true}),"Preview published.")}>
          Approve and publish preview
        </button>
      </>}
    </section>
    {message && <p role={message.error ? "alert" : "status"}>{message.text}</p>}
  </>;
}

function CanonicalFields({ card }: { card: ArtworkFace }) {
  const faces = [card, ...(card.shared_print ? card.related_faces ?? [] : [])].sort((a, b) => a.index - b.index);
  return <section className="artwork-template-canonical" aria-label="Canonical card fields">
    <h4>Canonical card fields</h4>
    {faces.map(face => <dl key={face.index}>
      <div><dt>Name</dt><dd>{face.name}</dd></div>
      {face.mana_cost && <div><dt>Mana cost</dt><dd>{face.mana_cost}</dd></div>}
      <div><dt>Type</dt><dd>{face.type_line}</dd></div>
      {face.oracle_text && <div><dt>Rules text</dt><dd>{face.oracle_text}</dd></div>}
      {face.power != null && face.toughness != null && <div><dt>Power / toughness</dt><dd>{face.power}/{face.toughness}</dd></div>}
      {face.loyalty != null && <div><dt>Loyalty</dt><dd>{face.loyalty}</dd></div>}
      {face.defense != null && <div><dt>Defense</dt><dd>{face.defense}</dd></div>}
    </dl>)}
  </section>;
}
