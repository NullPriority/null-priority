import { useEffect, useRef, useState } from "react";
import { artworkPreviewSource, readArtworkPreview, type ArtworkPixels } from "./artworkPreview";
import { api, request, type CatalogDeckCard } from "./api";
import type { ArtworkFace } from "./ArtworkCardFace";
import { DeckCardSearch } from "./DeckCardSearch";
import { ArtworkBaseControls, ArtworkSourceImage, artworkInputPrinting, studioPrintingSource } from "./ArtworkBaseSource";
import { DeckTypography, TypographyResult } from "./DeckTypography";
import { ArtworkLetteringSlider } from "./ArtworkLetteringSlider";
import { ArtworkTemplateRecipe } from "./ArtworkTemplateRecipe";
import {
  adminTemplatesPath, customizeArtworkTemplate, defaultTemplateSource, templateImage, templateSources, jobLabels,
  type ManagedTemplate, type TemplateIngredients, type TemplateJobState, type TemplateSource,
} from "./artworkGalleryManagement";
import type { selectableArtworkRecipes } from "./artworkCuratedRecipes";
import { artworkCreativeDistances, artworkTemplateGroups, artworkTemplates, combineArtworkBrief, recipeDirections, specialtyArtworkIngredients } from "./artworkTemplates";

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

function sourceImage(source: TemplateSource, name: string) {
  // Use the same printing UUID as the renderer, even when set coordinates are also available.
  return studioPrintingSource(name, source.oracle, source.face, { scryfall_id: source.printing.scryfall_id });
}

function printingLabel(source: TemplateSource) {
  const { set_code, collector_number, language, scryfall_id } = source.printing;
  return [set_code?.toUpperCase(), collector_number, language].filter(Boolean).join(" ") || scryfall_id;
}

export default function ArtworkTemplateEditor({preset, row, job, canGenerate, onGenerate, onSave, onExport, onEditingChange}: {
  preset: Preset; row?: ManagedTemplate; job?: TemplateJobState; canGenerate: boolean;
  onGenerate: () => void; onSave: (row: ManagedTemplate, notice: string) => void; onExport: () => void;
  onEditingChange: (state: {dirty: boolean; busy: boolean}) => void;
}) {
  const settings = row?.draft_settings ?? row?.settings;
  const current = customizeArtworkTemplate(preset, row && {...row, settings:settings ?? {}});
  const publishedTemplate = customizeArtworkTemplate(preset, row);
  const initial = {
    name: current.name, direction: current.recipe.override, distance: current.recipe.creativeDistance ?? "new-scene",
    lettering: current.recipe.letteringIntegration, subject: current.recipe.subjectDirection ?? "",
    source: settings?.source ?? defaultTemplateSource(preset), ingredients: settings?.ingredients ?? {},
  };
  const [name, setName] = useState(initial.name);
  const [direction, setDirection] = useState(initial.direction);
  const [distance, setDistance] = useState(initial.distance);
  const [source, setSource] = useState(initial.source);
  const [typography, setTypography] = useState(current.recipe.typography);
  const [lettering, setLettering] = useState(initial.lettering);
  const [subject, setSubject] = useState(initial.subject);
  const [ingredients, setIngredients] = useState<TemplateIngredients>(initial.ingredients);
  const [draftImage, setDraftImage] = useState<{digest: string; src: string}>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const locked = useRef(false);
  const [view, setView] = useState<"preview" | "recipe">("preview");
  const sourceName = source.card_name ?? preset.card;
  const publishedName = row?.published_card ?? preset.card;
  const endpoint = adminTemplatesPath + "/" + preset.id;
  const version = row?.version ?? 0;
  const draft = row?.draft;
  const dirty = JSON.stringify(typography) !== JSON.stringify(current.recipe.typography) || subject.trim() !== initial.subject || name.trim() !== initial.name || direction.trim() !== initial.direction || distance !== initial.distance || lettering !== initial.lettering
    || source.oracle !== initial.source.oracle || source.face !== initial.source.face
    || source.printing.scryfall_id !== initial.source.printing.scryfall_id
    || artworkTemplateGroups.some(([group]) => group !== "overlap" && ingredients[group] !== initial.ingredients[group]);
  const draftCurrent = row?.draft_version === version;
  useEffect(() => { onEditingChange({dirty, busy}); }, [dirty, busy, onEditingChange]);
  useEffect(() => () => onEditingChange({dirty:false, busy:false}), [onEditingChange]);
  const reviewSource = row?.draft_source ?? initial.source;
  const reviewName = reviewSource.card_name ?? preset.card;
  const jobPending = job === "waiting" || job === "working";
  const retry = job === "failed" || job === "interrupted" || job === "cancelled" || job === "superseded";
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
    void readArtworkPreview<ArtworkPixels>(endpoint + "/draft/" + digest, control.signal)
      .then(result => { const src = artworkPreviewSource(result); if (!control.signal.aborted && src) setDraftImage({digest,src}); },
        caught => { if (!control.signal.aborted) setMessage(caught.message); });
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
    setMessage("");
    try {
      const next = await request<ManagedTemplate>(endpoint + suffix, {method, body:JSON.stringify(await body())});
      onSave(next, text);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Template change failed.");
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  async function chooseSourceCard(card: CatalogDeckCard) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setMessage("");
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
      setMessage(caught instanceof Error ? caught.message : "Couldn’t choose the source card.");
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  return <>
    <div className="artwork-template-editor-tabs" role="group" aria-label="Template detail">
      <button type="button" className="secondary-button" aria-pressed={view === "preview"}
        onClick={() => setView("preview")}>Preview and review</button>
      <button type="button" className="secondary-button" aria-pressed={view === "recipe"}
        onClick={() => setView("recipe")}>Edit recipe</button>
    </div>
    <form className="artwork-template-management-settings" hidden={view !== "recipe"} onSubmit={event => {
      event.preventDefault();
      const settings = {name, direction, creative_distance:distance, lettering_integration:lettering,typography, subject_direction:subject, source, ingredients};
      const recipe = combineArtworkBrief("", customizeArtworkTemplate(preset, {template:preset.id,published:null,settings}).recipe);
      if (draft && draftCurrent) {
        void update("PUT", "/draft/recipe", () => ({version, digest:draft, ...settings, recipe}),
          "Recipe saved with this draft. Approval saves it as the template.");
      } else {
        void update("PUT", "", () => ({version, ...settings, recipe}), "Template saved.");
      }
    }}>
      <label>Template name<input value={name} maxLength={120} required disabled={busy}
        onChange={event => setName(event.currentTarget.value)} /></label>
      <label>Creative distance<select value={distance} disabled={busy}
        onChange={event => setDistance(event.currentTarget.value as typeof distance)}>
        {artworkCreativeDistances.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
      </select></label>
      <label>Focal subject<input value={subject} maxLength={800} disabled={busy}
        onChange={event => setSubject(event.currentTarget.value)} /></label>
      <label>Visual direction<textarea rows={4} value={direction} maxLength={1800} disabled={busy}
        onChange={event => setDirection(event.currentTarget.value)} /></label>
      <DeckTypography value={typography} onChange={setTypography} disabled={busy} />
      <ArtworkLetteringSlider value={lettering} disabled={busy} onChange={setLettering} />
      <div className="artwork-template-management-source">
        <ArtworkSourceImage label="Selected printing" name={sourceName} src={sourceImage(source, sourceName)} />
        <div>
          <p className="artwork-template-source-label"><strong>{sourceName}</strong><small>{printingLabel(source)}</small></p>
          <ArtworkBaseControls key={source.oracle} name={sourceName} oracle={source.oracle} face={source.face}
            printing={source.printing} busy={busy}
            onChoose={printing => {
              const input = artworkInputPrinting(printing);
              if (!input?.scryfall_id) {
                setMessage("Choose a printing with a verified identifier.");
                return;
              }
              setSource({...source, printing:input});
            }} resetLabel="Reset to template example" onReset={source.printing.scryfall_id !== defaultTemplateSource(preset).printing.scryfall_id
              ? () => setSource(defaultTemplateSource(preset)) : undefined} />
          <details><summary>Change source card</summary>
            <DeckCardSearch onChoose={card => void chooseSourceCard(card)} disabled={busy} />
          </details>
        </div>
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
          settings:{ingredients,creative_distance:distance,lettering_integration:lettering,typography,subject_direction:subject}}).recipe).map((line,index) => <li key={index}>{line}</li>)}</ul>
      </details>
      <div className="admin-actions">
        <button type="submit" disabled={busy || jobPending || !name.trim() || !dirty}>
          {draft && draftCurrent ? "Save recipe with draft" : "Save recipe"}
        </button>
        <button type="button" className="secondary-button" disabled={busy || dirty} onClick={onExport}>Download this template JSON</button>
      </div>
    </form>
    <section className="artwork-template-management-review" hidden={view !== "preview"} aria-label="Preview approval">
      <div className="artwork-template-review-actions">
        <button type="button" disabled={!canGenerate || busy || dirty || jobPending} onClick={onGenerate}>
          {retry ? "Retry draft" : draft ? "Regenerate draft" : "Generate draft"}
        </button>
        {draft && draftCurrent &&
          <button type="button" disabled={busy || dirty || jobPending || !canonical || loadedDraft !== draft}
            onClick={() => void update("POST","/approve",() => ({version,digest:draft,reviewed:true}),"Preview published.")}>
            Approve and publish preview
          </button>
        }
        {draft && <button type="button" className="secondary-button" disabled={busy || dirty || jobPending}
          onClick={() => void update("POST", "/discard", () => ({version, digest:draft}), "Draft discarded.")}>
          Discard draft
        </button>}
        {job === "interrupted" && <small>Retry checks for a saved image before requesting another render.</small>}
        {(jobPending || retry) && job && <span role="status">{jobLabels[job]}</span>}
      </div>
      {draft && <TypographyResult check={row?.typography_check} />}
      <div className="artwork-template-management-comparison">
        <ArtworkSourceImage label="Public preview" name={publishedTemplate.name + " on " + publishedName} src={templateImage(preset.id,row?.published)} />
        {draft && <ArtworkSourceImage label="Draft preview" name={current.name + " on " + reviewName} src={visibleDraft}
          onLoad={() => setLoadedDraft(draft)} />}
        <div>
          <ArtworkSourceImage label="Source printing" name={reviewName} src={sourceImage(reviewSource, reviewName)} />
          <small>{reviewName} · {printingLabel(reviewSource)}</small>
        </div>
        {draft && draftCurrent && canonical && <CanonicalFields card={canonical} />}
      </div>
      {fieldsError && draft && draftCurrent && <p role="alert">{fieldsError}</p>}
      <label>{draft ? "Replace draft with PNG" : "Upload preview PNG"}<input type="file" accept="image/png" disabled={busy || dirty}
        onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void update("PUT","/draft",async () => ({version,source:initial.source,png:await pngFile(file)}),"Draft ready for review.");
        }} /></label>
      {row?.draft_settings && <p>Approval saves the recipe edits as the template. Regenerate to see how the edits render.</p>}
      {row?.previous_published && <a href={templateImage(preset.id,row.previous_published)} target="_blank" rel="noreferrer">View previous approved preview</a>}
      {dirty && <p>Save the recipe before generating or changing its preview.</p>}
      {!draft && <p className="artwork-template-muted">Generate or upload a draft to compare it with the public preview.</p>}
      {draft && !draftCurrent && <p>The recipe has changed since this draft was added. Generate or upload a new preview to review.</p>}
      <details className="artwork-template-recipe-summary"><summary>View recipe</summary>
        <ArtworkTemplateRecipe template={current} />
      </details>
    </section>
    {message && <p role="alert">{message}</p>}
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
