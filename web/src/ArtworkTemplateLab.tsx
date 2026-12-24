import { DeckTypography, type TypographyDeck } from "./DeckTypography";
import { ArtworkLetteringSlider } from "./ArtworkLetteringSlider";
import { useEffect, useId, useLayoutEffect, useRef, useState, type Ref } from "react";
import { createPortal } from "react-dom";
import { artworkEffects, artworkTemplateGroups, artworkTemplates, blendTargets,
  artworkCreativeDistances, defaultArtworkEffect, effectDepths, effectEdges, effectStrengths, emptyArtworkRecipe,
  generateArtworkRecipe, maxArtworkEffects, recipeDirections, selectArtworkIngredient, specialtyArtworkIngredients,
  type ArtworkBlend, type ArtworkEffect, type ArtworkRecipe, type ArtworkTemplateGroup, type RecipeFocus, type RecipeIngredient } from "./artworkTemplates";

import { findArtworkPreset, normalizeRecipeSearch, recipeFamilies, selectableArtworkRecipes, type RecipeFamily } from "./artworkCuratedRecipes";

import { useTemplatePreviews, useArtworkGalleryCatalog } from "./artworkGalleryManagement";
import { ArtworkIngredientEditor, type SaveArtworkIngredient } from "./ArtworkRecipeShelf";
import ArtworkPublicGallery from "./ArtworkPublicGallery";
import "./artwork-hover-preview.css";
const thaliaStudyCaptions = new Map([
  ["cathedral-oil", "Directional candlelight and a carved brass frame."],
  ["meadow-field-journal", "Borderless watercolor with quiet reading areas."],
  ["warden-of-the-moon-gate", "Rules and lore printed directly on the painted reflection."],
  ["blackwood-engraving", "Carved silhouettes with two printing inks."],
  ["stained-glass-dawn", "Transmitted color through leaded panes."],
  ["cobalt-porcelain", "Ivory relief with cobalt glaze in the recesses."],
  ["paper-shadowbox", "Cut-paper depth and a shallow fiber bevel."],
  ["ink-and-ember", "Flat ink contours and a bold printed rail."],
  ["the-storm-archivist", "Ink over watercolor with a sword crossing the rail."],
  ["brass-gatewarden", "A full-frame portrait with a forward rapier."],
]);
const ingredientPurpose: Record<ArtworkTemplateGroup, string> = {
  medium: "How the scene is drawn or fabricated.",
  composition: "Where the focal point sits and how the scene is arranged.",
  frame: "The treatment at the edges of the card.",
  panel: "The surface behind the rules.",
  lettering: "The visual hierarchy of the name, type, and rules.",
  overlap: "An effect that sits behind, over, or through the frame.",
  palette: "Colors for the illustration and ornaments.",
  lighting: "The direction and character of the scene’s light.",
  surface: "The visible grain or finish of the materials.",
};
const conciseDescriptions: Record<string, string> = {
  "sword-weave": "Thread an existing blade or continuous contour through the frame.",
  "smoked-glass": "Dark translucent rules surface with light ink.",
  "frosted-glass": "Pale translucent rules surface with dark ink.",
  "inked-rails": "Matte angular rails, exposed corners, and one accent.",
  "monoline": "Even, sans-serif title strokes and open rules lettering.",
  "panorama": "Build a wide-feeling vista inside a portrait card.",
  "procession": "Follow a street-level route through figures or architecture.",
  "quiet-portrait": "Isolate a figure, object, or detail of a place.",
  "borderless": "Carry the illustration to trim without drawing outer rails.",
  "light-ribbons": "One connected trail passes in front of and behind the frame.",
};
export function ArtworkTemplateLab({ recipe, disabled, canSave, onChange, onSelectPreset, onSaveTheme, sectionRef, savedIngredients = [], compact = false, presetName,
  typographyDeck, saveIngredient, onApplyIngredient, onCreator }: {
  onCreator: (template: import("./CreatorTemplates").CreatorRecipe) => void;
  typographyDeck: TypographyDeck;
  recipe: ArtworkRecipe; disabled: boolean; canSave: boolean; onChange: (recipe: ArtworkRecipe) => void;
  onSelectPreset: (recipe: ArtworkRecipe, presetId: string) => void; onSaveTheme?: () => void; sectionRef?: Ref<HTMLElement>;
  savedIngredients?: RecipeIngredient[]; compact?: boolean; presetName?: string;
  saveIngredient: SaveArtworkIngredient; onApplyIngredient: (ingredient: RecipeIngredient) => void;
}) {
  const [category, setCategory] = useState<ArtworkTemplateGroup>("medium");
  const [query, setQuery] = useState("");
  const [showSpecialty, setShowSpecialty] = useState(false);
  const distanceHint = useId();
  const ingredientHint = useId();
  const distanceIndex = Math.max(0, artworkCreativeDistances.findIndex(option => option.id === recipe.creativeDistance));
  const distance = artworkCreativeDistances[distanceIndex];
  const [family, setFamily] = useState<RecipeFamily | "all">("all");
  const [recipeQuery, setRecipeQuery] = useState("");
  const [loadedRecipe, setLoadedRecipe] = useState("");
  const chooser = useRef<HTMLDialogElement>(null);
  const [choosing, setChoosing] = useState(false);
  const previewShelf = useRef<HTMLDivElement>(null);
  const popup = useRef<HTMLImageElement>(null);
  const point = useRef({ x: 0, y: 0 });
  const mouseTile = useRef<HTMLButtonElement>(null);
  const [hover, setHover] = useState<string>();
  const previewFor = useTemplatePreviews();
  const { presets, rows } = useArtworkGalleryCatalog();
  // Older saved recipes retain ingredient IDs but no explicit template ID.
  // Infer a source only when several template-specific IDs agree.
  const ids = [...Object.values(recipe.choices), ...artworkEffects(recipe).map(item => item.id)];
  const matches = presets.filter(item => ids.filter(id => id?.startsWith(item.id + "-")).length >= 2);
  const explicit = findArtworkPreset(presetName ?? loadedRecipe);
  const basePreset = explicit ?? (matches.length === 1 ? matches[0] : undefined);
  const zoom = useRef<HTMLDialogElement>(null);
  const selected = presets.find(preset => preset.id === basePreset?.id);
  const sample = selected && previewFor(selected.id, rows.get(selected.id)?.published);
  const [focus, setFocus] = useState<RecipeFocus>("character");
  const [pinned, setPinned] = useState<Set<ArtworkTemplateGroup>>(new Set());
  const extras = new Map((recipe.ingredients ?? []).map(item => [item.id, item]));
  for (const item of savedIngredients) extras.set("user-" + item.id, { ...item, id: "user-" + item.id });
  const options = [...artworkTemplates, ...[...extras.values()].map(item => ({
    id: item.id, title: item.name, group: item.category, description: item.direction, direction: item.direction,
  }))];
  const effects = artworkEffects(recipe);
  const chosenIds = new Set([...Object.values(recipe.choices), recipe.blend?.id, ...effects.map(effect => effect.id)]);
  const reusableOptions = options.filter(option => !specialtyArtworkIngredients.has(option.id) || chosenIds.has(option.id));
  const search = query.trim().toLocaleLowerCase();
  const visible = (showSpecialty || search ? options : reusableOptions).filter((template) => search
    ? (template.title + " " + template.description + " " + template.direction).toLocaleLowerCase().includes(search)
    : template.group === category);
  const chosen = options.filter((template) => template.group === "overlap"
    ? effects.some(({ id }) => id === template.id) : recipe.choices[template.group] === template.id);
  const directions = recipeDirections(recipe);
  const hasEffect = (id: string) => effects.some((effect) => effect.id === id);
  const recipeSearch = normalizeRecipeSearch(recipeQuery.trim());
  const recipeTerms = recipeSearch ? recipeSearch.split(/\s+/) : [];
  const matchingPresets = presets.filter(preset => (family === "all" || preset.family === family)
    && recipeTerms.every(term => preset.searchText.includes(term)));
  function movePreview(x: number, y: number) {
    point.current = { x, y };
    if (!popup.current) return;
    const { offsetWidth: width, offsetHeight: height } = popup.current;
    popup.current.style.left = Math.max(8, Math.min(x + 18 + width <= window.innerWidth ? x + 18 : x - width - 18, window.innerWidth - width - 8)) + "px";
    popup.current.style.top = Math.max(8, Math.min(y + 12, window.innerHeight - height - 8)) + "px";
  }

  useLayoutEffect(() => { if (hover) movePreview(point.current.x, point.current.y); }, [hover]);

  useEffect(() => {
    const shelf = previewShelf.current;
    if (!shelf) return;
    shelf.scrollTop = 0;
    setHover(undefined);
  }, [family, recipeQuery]);

  function loadPreset(id: string) {
    const preset = presets.find(row => row.id === id);
    if (!preset) return;
    setLoadedRecipe(id);
    // Gallery subject notes describe the sample card, not the player’s card.
    onSelectPreset({ ...preset.recipe, subjectDirection: undefined }, id);
    setHover(undefined);
  }

  function choose(group: ArtworkTemplateGroup, id?: string) {
    const ingredient = id ? extras.get(id) : undefined;
    onChange({
      ...selectArtworkIngredient(recipe, group, id),
      ingredients: ingredient ? [...(recipe.ingredients ?? []).filter(item => item.id !== id), ingredient] : recipe.ingredients,
    });
  }

  function toggleEffect(id: string) {
    const next = hasEffect(id) ? effects.filter((effect) => effect.id !== id)
      : [...effects, defaultArtworkEffect(id)].slice(0, maxArtworkEffects);
    const ingredient = extras.get(id);
    onChange({ ...recipe, deckStyle: undefined, choices: { ...recipe.choices, overlap: undefined }, effects: next,
      ingredients: ingredient ? [...(recipe.ingredients ?? []).filter(item => item.id !== id), ingredient] : recipe.ingredients });
  }

  function setEffect(id: string, update: Partial<ArtworkEffect>) {
    onChange({ ...recipe, effects: effects.map((effect) => effect.id === id ? { ...effect, ...update } : effect) });
  }

  return <section className="artwork-template-lab" aria-label="Template library" tabIndex={-1} ref={sectionRef}>
    <div className="recipe-source">
    {selected && sample?.url && <div className="recipe-sample">
      <button type="button" className="quiet-button" aria-label={"Enlarge " + selected.name + " sample"}
        onClick={() => zoom.current?.showModal()}>
        <img src={sample.url} onError={sample.onError} alt={selected.name + " template sample"} />
      </button>
      <dialog ref={zoom} aria-label={selected.name + " template preview"}>
        <img src={sample.url} alt={selected.card} />
        <button type="button" onClick={() => zoom.current?.close()}>Close preview</button>
      </dialog>
    </div>}
    <div className="recipe-source-fields">
    <div className="artwork-library-heading">
      <h3>{selected ? (explicit ? "Template" : "Based on") + " · " + selected.name : "Template library"}</h3>
      <button type="button" className="quiet-button" disabled={disabled} aria-haspopup="dialog"
        onClick={() => { setChoosing(true); chooser.current?.showModal(); }}>Browse gallery</button>
      {createPortal(<dialog ref={chooser} className="studio-gallery-picker" aria-label="Choose a card template" onClose={e => { if (e.target === e.currentTarget) setChoosing(false); }}>
        {choosing && <ArtworkPublicGallery onCreator={template => {
          setLoadedRecipe("");
          onCreator(template);
          chooser.current?.close();
        }} onClose={() => chooser.current?.close()} onChoose={id => {
          setRecipeQuery("");
          setFamily(presets.find(row => row.id === id)?.family ?? "all");
          loadPreset(id);
          chooser.current?.close();
        }} />}
      </dialog>, document.body)}
      {!selected && <span>{selectableArtworkRecipes.length} presets</span>}
    </div>
    <fieldset className="artwork-recipe-finder" disabled={disabled}>
      <legend>Find a starting template</legend>
      <div className="artwork-template-finder-fields">
        <label>Search recipes<input type="search" value={recipeQuery} maxLength={100}
          placeholder="Try woven, Veyran, or glass" onChange={event => setRecipeQuery(event.currentTarget.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && matchingPresets.length === 1) {
              event.preventDefault();
              loadPreset(matchingPresets[0].id);
            }
          }} /></label>
        <label>Recipe collection<select value={family} onChange={event => setFamily(event.currentTarget.value as RecipeFamily | "all")}>
          <option value="all">All collections</option>
          {recipeFamilies.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <label>Recipe preset<select value={selected && matchingPresets.some(item => item.id === selected.id) ? selected.id : ""}
          disabled={!matchingPresets.length} onChange={event => loadPreset(event.currentTarget.value)}>
          <option value="">{!selected && directions.length ? "Custom recipe" : matchingPresets.length ? "Choose a recipe" : "No matching recipes"}</option>
          {recipeFamilies.map(collection => {
            const matches = matchingPresets.filter(item => item.family === collection);
            return matches.length ? <optgroup key={collection} label={collection}>
              {matches.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </optgroup> : null;
          })}
        </select></label>
      </div>
      {recipeSearch && <p role="status">{matchingPresets.length} matching {matchingPresets.length === 1 ? "recipe" : "recipes"}</p>}
    </fieldset>
    </div></div>
    <div ref={previewShelf} className="artwork-recipe-gallery" data-all={family === "all" || undefined}
      aria-label={(family === "all" ? "All templates" : family) + " card previews"} tabIndex={0}
      onScrollCapture={() => {
        if (!mouseTile.current?.contains(document.elementFromPoint(point.current.x, point.current.y))) {
          mouseTile.current = null;
          setHover(undefined);
        }
      }} onKeyDown={event => { if (event.key === "Escape") setHover(undefined); }}>
      {recipeFamilies.map(collection => {
        const presets = matchingPresets.filter(preset => preset.family === collection);
        return presets.length > 0 && <section key={collection} aria-label={collection}>
          <h4>{collection}</h4>
          <div className="artwork-template-rail">{presets.map(preset => {
            const { url: image, onError } = previewFor(preset.id, rows.get(preset.id)?.published);
            return <button type="button" className="artwork-template-tile" key={preset.id} aria-pressed={selected?.id === preset.id}
              disabled={disabled} onClick={() => loadPreset(preset.id)}
              onPointerEnter={event => {
                if (event.pointerType !== "mouse") return;
                mouseTile.current = event.currentTarget;
                movePreview(event.clientX, event.clientY);
                setHover(image);
              }}
              onPointerMove={event => { if (event.pointerType === "mouse") movePreview(event.clientX, event.clientY); }}
              onPointerLeave={() => { mouseTile.current = null; setHover(undefined); }}
              onFocus={event => { const box=event.currentTarget.getBoundingClientRect(); movePreview(box.right,box.top); setHover(image); }}
              onBlur={() => setHover(undefined)}>
              {image ? <img src={image} onError={onError} loading="lazy" alt={preset.card + " rendered as " + preset.name} />
                : <span className="artwork-template-image-pending">Preview pending</span>}
              <strong>{preset.name}</strong>
              {!compact && <small>{preset.caption ?? thaliaStudyCaptions.get(preset.id) ?? "Example: " + preset.card}</small>}
            </button>;
          })}</div>
        </section>;
      })}
    </div>
    {selected && <div className="artwork-recipe-overview" aria-label="Starting template">
      <strong>{selected.name}</strong>
      {compact && recipe.deckStyle && <details><summary>Deck style</summary><p>{recipe.deckStyle}</p></details>}
      <dl hidden={compact}>
        <div><dt>Art and palette</dt><dd>{selected.art}</dd></div>
        <div><dt>Frame and text</dt><dd>{selected.layout}</dd></div>
      </dl>
    </div>}
    <div className="artwork-creative-distance">
      <label>Creative distance
        <input type="range" min={0} max={artworkCreativeDistances.length - 1} step={1} value={distanceIndex}
          disabled={disabled} aria-valuetext={distance.label} aria-describedby={distanceHint}
          onChange={event => onChange({ ...recipe, creativeDistance: artworkCreativeDistances[event.currentTarget.valueAsNumber].id })} />
      </label>
      <p id={distanceHint}><strong>{distance.label}</strong> · {distance.detail}</p>
    </div>
    <ArtworkLetteringSlider value={recipe.letteringIntegration} disabled={disabled}
      onChange={letteringIntegration => onChange({...recipe, letteringIntegration})} />
    {hover && createPortal(<img className="artwork-template-hover" ref={popup} src={hover} alt="" aria-hidden="true" />, document.body)}
    <section className="artwork-ingredient-editor" aria-label="Adjust recipe">
      <fieldset disabled={disabled} className="artwork-prompt-combine">
        <legend>Adjust recipe</legend>
      <div className="artwork-remix-controls">
        <label>Recipe focus<select value={focus} onChange={event => setFocus(event.currentTarget.value as RecipeFocus)}>
          <option value="character">Character</option><option value="landscape">Landscape</option>
          <option value="spell">Spell</option><option value="artifact">Artifact</option>
        </select></label>
        <button type="button" className="secondary-button" onClick={() => {
          onChange(generateArtworkRecipe(recipe, focus, pinned));
          setLoadedRecipe("");
        }}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 20 20" fill="currentColor">
          <rect x="1.5" y="1.5" width="17" height="17" rx="4" fill="none" stroke="currentColor" strokeWidth="1.5"/>
          {[5.5,14.5].flatMap(x => [5.5,14.5].map(y => <circle key={x+"-"+y} cx={x} cy={y} r="1.4"/>))}
          <circle cx="10" cy="10" r="1.4"/></svg>Remix recipe</button>
      </div>
      <div className="artwork-ingredient-pickers">
        {artworkTemplateGroups.filter(([group]) => group !== "overlap").map(([group, label]) => {
          const active = chosen.find(item => item.group === group);
          const hintId = ingredientHint + "-" + group;
          return <div key={group}>
            <label>{label}
              <select aria-label={label + " ingredient"} aria-describedby={hintId} value={recipe.choices[group] ?? ""}
                onChange={event => choose(group, event.currentTarget.value || undefined)}>
                <option value="">Default</option>
                {reusableOptions.filter(item => item.group === group).map(item =>
                  <option key={item.id} value={item.id}>{item.title}</option>)}
              </select>
            </label>
            <small id={hintId}>{active ? conciseDescriptions[active.id] ?? active.description : ingredientPurpose[group]}</small>
          </div>;
        })}
        <div><label>Overart effects
          <select aria-label="Add overart effect" aria-describedby={ingredientHint + "-overlap"} value="" disabled={effects.length >= maxArtworkEffects}
            onChange={event => { if (event.currentTarget.value) toggleEffect(event.currentTarget.value); }}>
            <option value="">{effects.length >= maxArtworkEffects ? "Effect stack full" : "Add an effect"}</option>
            {reusableOptions.filter(item => item.group === "overlap" && !hasEffect(item.id)).map(item =>
              <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>
        <small id={ingredientHint + "-overlap"}>{ingredientPurpose.overlap}</small></div>
      </div>
      <DeckTypography deck={typographyDeck} value={recipe.typography} disabled={disabled}
        onChange={typography => onChange({...recipe, typography})} />
      <ArtworkIngredientEditor saveIngredient={saveIngredient} onApply={onApplyIngredient} disabled={disabled} />
      <details className="artwork-ingredient-browser">
        <summary>Browse ingredient descriptions</summary>
        <div className="artwork-template-filters">
          <label>Template category<select value={category}
            onChange={(event) => { setCategory(event.target.value as ArtworkTemplateGroup); setQuery(""); }}>
            {artworkTemplateGroups.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></label>
          <label>Search ingredients<input type="search" value={query} maxLength={100}
            onChange={(event) => setQuery(event.target.value)} placeholder="Try glass, woodcut, or sword" /></label>
        </div>
        <label className="deck-artwork-check"><input type="checkbox" checked={showSpecialty}
          onChange={event => setShowSpecialty(event.currentTarget.checked)} /> Show specialty ingredients from other recipes</label>
        <div className="artwork-template-choices" aria-label="Matching templates">
          {visible.map((template) => {
            const isEffect = template.group === "overlap";
            const active = isEffect ? hasEffect(template.id) : recipe.choices[template.group] === template.id;
            return <button type="button" key={template.id} className="artwork-template-choice" aria-pressed={active}
              disabled={isEffect && !active && effects.length >= maxArtworkEffects}
              onClick={() => isEffect ? toggleEffect(template.id) : choose(template.group, active ? undefined : template.id)}>
              <strong>{template.title}</strong><span>{conciseDescriptions[template.id] ?? template.description}</span>
            </button>;
          })}
          {visible.length === 0 && <p>No ingredients match this search.</p>}
        </div>
      </details>
      {chosen.length > 0 && <div><p className="artwork-pin-intro">Pin ingredients to keep them when you remix.</p>
        <ul className="artwork-template-selection" aria-label="Recipe templates">
        {chosen.map((item) => <li key={item.id}>
          <button type="button" className="quiet-button" aria-label={"Remove " + item.title}
            onClick={() => item.group === "overlap" ? toggleEffect(item.id) : choose(item.group)}>{item.title} <span aria-hidden="true">×</span></button>
          <button type="button" className="quiet-button artwork-pin" aria-pressed={pinned.has(item.group)}
            aria-label={"Pin " + item.title} onClick={() => setPinned(current => {
              const next = new Set(current);
              if (next.has(item.group)) next.delete(item.group); else next.add(item.group);
              return next;
            })}>{pinned.has(item.group) ? "Pinned" : "Pin"}</button>
        </li>)}
      </ul></div>}
      {recipe.choices.medium && <div className="artwork-style-blend">
        <label>Blend with a second style
          <select value={recipe.blend?.id ?? ""} onChange={(event) => {
            const id = event.target.value;
            const ingredient = extras.get(id);
            onChange({
              ...recipe, blend: id ? { id, target: recipe.blend?.target ?? "background" } : undefined,
              ingredients: ingredient ? [...(recipe.ingredients ?? []).filter(item => item.id !== id), ingredient] : recipe.ingredients,
            });
          }}>
            <option value="">Single style</option>
            {reusableOptions.filter((template) => template.group === "medium" && template.id !== recipe.choices.medium)
              .map((template) => <option key={template.id} value={template.id}>{template.title}</option>)}
          </select>
        </label>
        {recipe.blend && <label>Apply second style to
          <select value={recipe.blend.target} onChange={(event) => onChange({ ...recipe,
            blend: { ...recipe.blend!, target: event.target.value as ArtworkBlend["target"] },
          })}>
            {Object.entries(blendTargets).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>}
      </div>}
      {effects.length > 0 && <div className="artwork-effect-stack" aria-label="Effect stack">
        <strong>Effect stack <small>{effects.length} / {maxArtworkEffects}</small></strong>
        {effects.map((effect) => <fieldset key={effect.id} className="artwork-effect-controls">
          <legend>{options.find(({ id }) => id === effect.id)?.title}</legend>
          <label>Depth<select value={effect.depth} onChange={(event) => setEffect(effect.id, { depth: event.target.value as ArtworkEffect["depth"] })}>
            {Object.entries(effectDepths).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></label>
          <label>Strength<select value={effect.strength} onChange={(event) => setEffect(effect.id, { strength: event.target.value as ArtworkEffect["strength"] })}>
            {Object.entries(effectStrengths).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></label>
          <label>Placement<select value={effect.edge} onChange={(event) => setEffect(effect.id, { edge: event.target.value as ArtworkEffect["edge"] })}>
            {Object.entries(effectEdges).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></label>
        </fieldset>)}
      </div>}
      <label>Override or add direction<textarea value={recipe.override} rows={2} maxLength={350}
        onChange={(event) => onChange({ ...recipe, override: event.target.value })}
        placeholder="Keep the sword guard sharp; use pale brass rails." /></label>
      {directions.length > 0 && <details className="artwork-template-prompt">
        <summary>View combined direction</summary>
        <label>Combined image direction<textarea rows={5} value={directions.join("\n")} readOnly /></label>
      </details>}
      <div className="deck-artwork-actions">
        {onSaveTheme && <button type="button" className="secondary-button" disabled={!canSave} onClick={onSaveTheme}>Save recipe as deck theme</button>}
        <button type="button" className="quiet-button" disabled={!directions.length} onClick={() => {
          setLoadedRecipe("");
          onChange(emptyArtworkRecipe);
        }}>Clear recipe</button>
      </div>
      </fieldset>
    </section>
  </section>;
}
