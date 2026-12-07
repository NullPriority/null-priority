import { useEffect, useRef, useState, type Ref } from "react";
import { artworkEffects, artworkTemplateGroups, artworkTemplates, blendTargets,
  defaultArtworkEffect, effectDepths, effectEdges, effectStrengths, emptyArtworkRecipe, generateArtworkRecipe, maxArtworkEffects, recipeDirections,
  type ArtworkBlend, type ArtworkEffect, type ArtworkRecipe, type ArtworkTemplateGroup, type RecipeFocus, type RecipeIngredient } from "./artworkTemplates";

import { normalizeRecipeSearch, recipeFamilies, selectableArtworkRecipes, type RecipeFamily } from "./artworkCuratedRecipes";

import { artworkGalleryImage } from "./artworkGalleryImages";
import { ARTWORK_GALLERY_PATH } from "./lobbyRoutes";
const galleryCollections = ["All templates", ...recipeFamilies, "Thalia studies"] as const;

const thaliaSource = "/api/v1/cards/9b7f1d05-707c-4ed3-9f0e-8ced1232c2ee/image?size=normal&edition=dka&collector=24&language=en";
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
export function ArtworkTemplateLab({ recipe, disabled, canSave, onChange, onSelectPreset, onSaveTheme, sectionRef, savedIngredients = [] }: {
  recipe: ArtworkRecipe; disabled: boolean; canSave: boolean; onChange: (recipe: ArtworkRecipe) => void;
  onSelectPreset: (recipe: ArtworkRecipe) => void; onSaveTheme: () => void; sectionRef?: Ref<HTMLElement>; savedIngredients?: RecipeIngredient[];
}) {
  const [category, setCategory] = useState<ArtworkTemplateGroup>("medium");
  const [query, setQuery] = useState("");
  const [family, setFamily] = useState<RecipeFamily | "all">("all");
  const [recipeQuery, setRecipeQuery] = useState("");
  const [loadedRecipe, setLoadedRecipe] = useState("");
  const [gallery, setGallery] = useState<typeof galleryCollections[number]>("Material studies");
  const builder = useRef<HTMLFieldSetElement>(null);
  const previewShelf = useRef<HTMLDivElement>(null);
  const [focus, setFocus] = useState<RecipeFocus>("character");
  const [pinned, setPinned] = useState<Set<ArtworkTemplateGroup>>(new Set());
  const extras = new Map((recipe.ingredients ?? []).map(item => [item.id, item]));
  for (const item of savedIngredients) extras.set("user-" + item.id, { ...item, id: "user-" + item.id });
  const options = [...artworkTemplates, ...[...extras.values()].map(item => ({
    id: item.id, title: item.name, group: item.category, description: item.direction, direction: item.direction,
  }))];
  const search = query.trim().toLocaleLowerCase();
  const visible = options.filter((template) => search
    ? (template.title + " " + template.description + " " + template.direction).toLocaleLowerCase().includes(search)
    : template.group === category);
  const effects = artworkEffects(recipe);
  const chosen = options.filter((template) => template.group === "overlap"
    ? effects.some(({ id }) => id === template.id) : recipe.choices[template.group] === template.id);
  const directions = recipeDirections(recipe);
  const hasEffect = (id: string) => effects.some((effect) => effect.id === id);
  const recipeSearch = normalizeRecipeSearch(recipeQuery.trim());
  const recipeTerms = recipeSearch ? recipeSearch.split(/\s+/) : [];
  const matchingPresets = selectableArtworkRecipes.filter(preset => (family === "all" || preset.family === family)
    && recipeTerms.every(term => preset.searchText.includes(term)));
  const legacyGallery = gallery === "Thalia studies";
  const galleryPresets = legacyGallery
    ? [...thaliaStudyCaptions.keys()].flatMap(id => selectableArtworkRecipes.filter(preset => preset.id === id))
    : selectableArtworkRecipes.filter(preset => gallery === "All templates" || preset.family === gallery);

  useEffect(() => {
    const shelf = previewShelf.current;
    if (!shelf) return;
    shelf.scrollLeft = 0;

    const scrollShelf = (event: WheelEvent) => {
      if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      const unit = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16
        : event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? shelf.clientWidth : 1;
      const previous = shelf.scrollLeft;
      shelf.scrollLeft += event.deltaY * unit;
      if (shelf.scrollLeft !== previous) event.preventDefault();
    };

    shelf.addEventListener("wheel", scrollShelf, { passive: false });
    return () => shelf.removeEventListener("wheel", scrollShelf);
  }, [gallery]);

  function loadPreset(name: string, focusBuilder = false) {
    const preset = selectableArtworkRecipes.find(row => row.name === name);
    if (!preset) return;
    setLoadedRecipe(preset.name);
    onSelectPreset(preset.recipe);
    if (focusBuilder) builder.current?.focus();
  }

  function choose(group: ArtworkTemplateGroup, id?: string) {
    const ingredient = id ? extras.get(id) : undefined;
    onChange({
      ...recipe, choices: { ...recipe.choices, [group]: id },
      ingredients: ingredient ? [...(recipe.ingredients ?? []).filter(item => item.id !== id), ingredient] : recipe.ingredients,
      ...(group === "medium" && (!id || recipe.blend?.id === id) ? { blend: undefined } : {}),
    });
  }

  function toggleEffect(id: string) {
    const next = hasEffect(id) ? effects.filter((effect) => effect.id !== id)
      : [...effects, defaultArtworkEffect(id)].slice(0, maxArtworkEffects);
    const ingredient = extras.get(id);
    onChange({ ...recipe, choices: { ...recipe.choices, overlap: undefined }, effects: next,
      ingredients: ingredient ? [...(recipe.ingredients ?? []).filter(item => item.id !== id), ingredient] : recipe.ingredients });
  }

  function setEffect(id: string, update: Partial<ArtworkEffect>) {
    onChange({ ...recipe, effects: effects.map((effect) => effect.id === id ? { ...effect, ...update } : effect) });
  }

  return <section className="artwork-template-lab" aria-label="Template library" tabIndex={-1} ref={sectionRef}>
    <div className="artwork-library-heading">
      <h3>Template library</h3>
      <a href={ARTWORK_GALLERY_PATH} target="_blank" rel="noreferrer">Browse the public gallery</a>
      <span>{selectableArtworkRecipes.length} presets · 50,000+ combinations</span>
    </div>
    <fieldset className="artwork-recipe-finder" disabled={disabled}>
      <legend>Find a starting template</legend>
      <div className="artwork-template-finder-fields">
        <label>Search recipes<input type="search" value={recipeQuery} maxLength={100}
          placeholder="Try woven, Veyran, or glass" onChange={event => setRecipeQuery(event.currentTarget.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && matchingPresets.length === 1) {
              event.preventDefault();
              loadPreset(matchingPresets[0].name, true);
            }
          }} /></label>
        <label>Recipe collection<select value={family} onChange={event => setFamily(event.currentTarget.value as RecipeFamily | "all")}>
          <option value="all">All collections</option>
          {recipeFamilies.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <label>Recipe preset<select value={matchingPresets.some(item => item.name === loadedRecipe) ? loadedRecipe : ""}
          disabled={!matchingPresets.length} onChange={event => loadPreset(event.currentTarget.value)}>
          <option value="">{matchingPresets.length ? "Choose a recipe" : "No matching recipes"}</option>
          {recipeFamilies.map(collection => {
            const matches = matchingPresets.filter(item => item.family === collection);
            return matches.length ? <optgroup key={collection} label={collection}>
              {matches.map(item => <option key={item.name}>{item.name}</option>)}
            </optgroup> : null;
          })}
        </select></label>
      </div>
      {recipeSearch && <p role="status">{matchingPresets.length} matching {matchingPresets.length === 1 ? "recipe" : "recipes"}</p>}
    </fieldset>
    <label className="artwork-gallery-collection">Preview collection
      <select value={gallery} onChange={event => setGallery(event.currentTarget.value as typeof galleryCollections[number])}>
        {galleryCollections.map(collection => <option key={collection}>{collection}</option>)}
      </select>
    </label>
    <div className="artwork-gallery-heading">
      <h4>{legacyGallery ? "One card, ten directions" : gallery}</h4>
      <p>Use a recipe to load its ingredients, then adjust them before generating a draft.</p>
    </div>
    <div ref={previewShelf} className="artwork-recipe-gallery"
      aria-label={legacyGallery ? "Thalia source and generated cards" : gallery + " card previews"}
      tabIndex={0}>
      {legacyGallery && <figure>
        <a href={thaliaSource} target="_blank" rel="noreferrer"><img src={thaliaSource} loading="lazy"
          alt="Dark Ascension printing of Thalia, Guardian of Thraben" /></a>
        <figcaption><strong>Source printing</strong><small>Dark Ascension</small></figcaption>
      </figure>}
      {galleryPresets.map(preset => {
        const image = artworkGalleryImage(preset.id);
        return <figure key={preset.id}>
          <a href={image} target="_blank" rel="noreferrer"><img src={image} loading="lazy"
            alt={preset.card + " rendered as " + preset.name} /></a>
          <figcaption><strong>{preset.name}</strong><small>{preset.caption ?? thaliaStudyCaptions.get(preset.id) ?? preset.card}</small>
            <button type="button" className="secondary-button" disabled={disabled}
              onClick={() => loadPreset(preset.name, true)}>Use recipe</button>
          </figcaption>
        </figure>;
      })}
    </div>
    <fieldset disabled={disabled} className="artwork-prompt-combine" ref={builder} tabIndex={-1}>
      <legend>Build a recipe</legend>
      {loadedRecipe && <p className="artwork-recipe-loaded" role="status">Started from {loadedRecipe}</p>}
      <div className="artwork-remix-controls">
        <label>Recipe focus<select value={focus} onChange={event => setFocus(event.currentTarget.value as RecipeFocus)}>
          <option value="character">Character</option><option value="landscape">Landscape</option>
          <option value="spell">Spell</option><option value="artifact">Artifact</option>
        </select></label>
        <button type="button" className="secondary-button" onClick={() => {
          onChange(generateArtworkRecipe(recipe, focus, pinned));
          setLoadedRecipe("");
        }}>Remix recipe</button>
      </div>
      <div className="artwork-ingredient-pickers">
        {artworkTemplateGroups.filter(([group]) => group !== "overlap").map(([group, label]) =>
          <label key={group}>{label}
            <select aria-label={label + " ingredient"} value={recipe.choices[group] ?? ""}
              onChange={event => choose(group, event.currentTarget.value || undefined)}>
              <option value="">Default</option>
              {options.filter(item => item.group === group).map(item =>
                <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          </label>)}
        <label>Overart effects
          <select aria-label="Add overart effect" value="" disabled={effects.length >= maxArtworkEffects}
            onChange={event => { if (event.currentTarget.value) toggleEffect(event.currentTarget.value); }}>
            <option value="">{effects.length >= maxArtworkEffects ? "Effect stack full" : "Add an effect"}</option>
            {options.filter(item => item.group === "overlap" && !hasEffect(item.id)).map(item =>
              <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>
      </div>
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
            {options.filter((template) => template.group === "medium" && template.id !== recipe.choices.medium)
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
        <button type="button" className="secondary-button" disabled={!canSave} onClick={onSaveTheme}>Save recipe as deck theme</button>
        <button type="button" className="quiet-button" disabled={!directions.length} onClick={() => {
          setLoadedRecipe("");
          onChange(emptyArtworkRecipe);
        }}>Clear recipe</button>
      </div>
    </fieldset>
  </section>;
}
