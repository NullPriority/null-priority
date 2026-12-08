import { useEffect, useRef, useState } from "react";
import { api, request, type CatalogDeckCard } from "./api";
import { DeckCardSearch } from "./DeckCardSearch";
import { ArtworkBaseControls, ArtworkSourceImage, artworkInputPrinting, studioPrintingSource } from "./ArtworkBaseSource";
import { normalizeRecipeSearch, selectableArtworkRecipes } from "./artworkCuratedRecipes";
import {
  adminTemplatesPath, customizeArtworkTemplate, templateImage, templateSources,
  type ManagedTemplate, type TemplateCatalog, type TemplateIngredients, type TemplateSource,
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
      source: row?.settings.source ?? templateSources[preset.card],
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

export default function ArtworkTemplateManagement() {
  const [rows, setRows] = useState<Map<string, ManagedTemplate>>();
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState(selectableArtworkRecipes[0].id);
  const [error, setError] = useState("");
  useEffect(() => {
    const control = new AbortController();
    void request<TemplateCatalog>(adminTemplatesPath, {signal:control.signal, cache:"no-store"}).then(
      result => setRows(new Map(result.templates.map(row => [row.template, row]))),
      caught => { if (!control.signal.aborted) setError(caught.message); },
    );
    return () => control.abort();
  }, []);
  const query = normalizeRecipeSearch(filter.trim());
  const visible = selectableArtworkRecipes.filter(preset => customizeArtworkTemplate(preset, rows?.get(preset.id)).searchText.includes(query));
  const preset = visible.find(item => item.id === selected) ?? visible[0];
  return <section className="admin-panel artwork-template-management" aria-label="Artwork templates">
    <div className="admin-panel-heading">
      <h2>Artwork templates</h2>
      <button type="button" className="secondary-button" disabled={!rows}
        onClick={() => rows && downloadTemplates(selectableArtworkRecipes, rows)}>Download all template JSON</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!error && !rows && <p role="status">Loading templates…</p>}
    {rows && <>
      <div className="artwork-template-management-picker">
        <label>Find a template<input type="search" value={filter} onChange={event => setFilter(event.currentTarget.value)} /></label>
        <label>Template<select value={preset?.id ?? ""} onChange={event => setSelected(event.currentTarget.value)}>
          {!preset && <option value="">No matching templates</option>}
          {visible.map(item => {
            const row = rows.get(item.id);
            return <option key={item.id} value={item.id}>{customizeArtworkTemplate(item, row).name} · {row?.settings.source?.card_name ?? item.card}</option>;
          })}
        </select></label>
      </div>
      {preset && <TemplateEditor key={preset.id} preset={preset} row={rows.get(preset.id)}
        onSave={next => setRows(current => new Map(current).set(next.template, next))}
        onExport={() => downloadTemplates([preset], rows)} />}
    </>}
  </section>;
}

function TemplateEditor({preset, row, onSave, onExport}: {
  preset: Preset; row?: ManagedTemplate; onSave: (row: ManagedTemplate) => void; onExport: () => void;
}) {
  const current = customizeArtworkTemplate(preset, row);
  const initial = {
    name: current.name, direction: current.recipe.override, distance: current.recipe.creativeDistance ?? "new-scene",
    source: row?.settings.source, ingredients: row?.settings.ingredients ?? {},
  };
  const [name, setName] = useState(initial.name);
  const [direction, setDirection] = useState(initial.direction);
  const [distance, setDistance] = useState(initial.distance);
  const [alternate, setAlternate] = useState<TemplateSource | undefined>(initial.source);
  const [ingredients, setIngredients] = useState<TemplateIngredients>(initial.ingredients);
  const [draftImage, setDraftImage] = useState<{digest: string; src: string}>();
  const [reviewedDigest, setReviewedDigest] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{error: boolean; text: string}>();
  const locked = useRef(false);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const source = alternate ?? templateSources[preset.card];
  const sourceName = source?.card_name ?? preset.card;
  const publishedName = row?.published_card ?? preset.card;
  const endpoint = adminTemplatesPath + "/" + preset.id;
  const version = row?.version ?? 0;
  const draft = row?.draft;
  const dirty = name.trim() !== initial.name || direction.trim() !== initial.direction || distance !== initial.distance
    || alternate?.oracle !== initial.source?.oracle || alternate?.printing.scryfall_id !== initial.source?.printing.scryfall_id
    || artworkTemplateGroups.some(([group]) => group !== "overlap" && ingredients[group] !== initial.ingredients[group]);
  const draftCurrent = row?.draft_version === version;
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

  async function update(method: string, suffix: string, body: () => unknown | Promise<unknown>, text: string) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setMessage(undefined);
    try {
      const next = await request<ManagedTemplate>(endpoint + suffix, {method, body:JSON.stringify(await body())});
      onSave(next);
      if (suffix === "") setAlternate(next.settings.source);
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
        setAlternate({...pinned, card_name:card.name});
      } else {
        const result = await api.deckPrintings(card.name, 1, false);
        const printing = artworkInputPrinting(result.printings.find(option => option.printing.scryfall_id)?.printing);
        if (!printing?.scryfall_id || !result.cid.startsWith(card.cid)) {
          throw new Error("No verified source printing was found for this card.");
        }
        setAlternate({oracle:card.cid, face:0, printing, card_name:result.name});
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
      void update("PUT", "", () => ({version,name,direction,creative_distance:distance,source:alternate,ingredients}), "Template saved.");
    }}>
      <label>Template name<input value={name} maxLength={120} required disabled={busy}
        onChange={event => setName(event.currentTarget.value)} /></label>
      <label>Creative distance<select value={distance} disabled={busy}
        onChange={event => setDistance(event.currentTarget.value as typeof distance)}>
        {artworkCreativeDistances.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
      </select></label>
      <label>Visual direction<textarea rows={4} value={direction} maxLength={1800} disabled={busy}
        onChange={event => setDirection(event.currentTarget.value)} /></label>
      <p>Source card · {sourceName}{source?.printing.set_code && " · " + source.printing.set_code.toUpperCase()
        + " " + source.printing.collector_number}</p>
      <details><summary>Change source card</summary>
        <DeckCardSearch onChoose={card => void chooseSourceCard(card)} disabled={busy} />
      </details>
      {source && <div className="artwork-template-management-source">
        <ArtworkSourceImage label="Source printing" name={sourceName}
          src={studioPrintingSource(sourceName, source.oracle, source.face, source.printing)} />
        <ArtworkBaseControls key={source.oracle} name={sourceName} oracle={source.oracle} face={source.face}
          printing={source.printing} busy={busy}
          onChoose={printing => {
            const input = artworkInputPrinting(printing);
            if (printing && !input?.scryfall_id) {
              setMessage({error:true,text:"Choose a printing with a verified identifier."});
              return;
            }
            setAlternate(input ? {...source, printing:input} : undefined);
          }} onReset={alternate ? () => setAlternate(undefined) : undefined} />
      </div>}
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
        <button type="button" className="secondary-button" disabled={busy || dirty} onClick={onExport}>Download this template JSON</button>
      </div>
    </form>
    <section className="artwork-template-management-review" aria-label="Preview approval">
      <h3 ref={reviewHeading} tabIndex={-1}>Preview approval</h3>
      <div className="artwork-template-management-comparison">
        <ArtworkSourceImage label="Public preview" name={current.name + " on " + publishedName} src={templateImage(preset.id,row?.published)} />
        {draft && <ArtworkSourceImage label="Pending preview" name={current.name + " on " + sourceName} src={visibleDraft} />}
      </div>
      <label>{draft ? "Replace draft with PNG" : "Upload preview PNG"}<input type="file" accept="image/png" disabled={busy || dirty}
        onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void update("PUT","/draft",async () => ({version,png:await pngFile(file)}),"Draft ready for review.");
        }} /></label>
      {dirty && <p>Save the recipe before changing its preview.</p>}
      {draft && !draftCurrent && <p>The recipe has changed since this draft was added. Upload a new version to review.</p>}
      {draft && draftCurrent && <>
        <label className="artwork-template-review-check"><input type="checkbox" disabled={busy || dirty || !visibleDraft}
          checked={reviewedDigest === draft} onChange={event => setReviewedDigest(event.currentTarget.checked ? draft : "")} />
          I reviewed this exact preview against the intended template and card.</label>
        <button type="button" disabled={busy || dirty || !visibleDraft || reviewedDigest !== draft}
          onClick={() => void update("POST","/approve",() => ({version,digest:draft,reviewed:true}),"Preview published.")}>
          Approve and publish preview
        </button>
      </>}
    </section>
    {message && <p role={message.error ? "alert" : "status"}>{message.text}</p>}
  </>;
}
