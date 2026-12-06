import { useState, type Ref } from "react";
import { artworkEffects, artworkStartingRecipes, artworkTemplateGroups, artworkTemplates, blendTargets,
  defaultArtworkEffect, effectDepths, effectEdges, effectStrengths, emptyArtworkRecipe, generateArtworkRecipe, maxArtworkEffects, recipeDirections,
  type ArtworkBlend, type ArtworkEffect, type ArtworkRecipe, type ArtworkTemplateGroup, type RecipeFocus, type RecipeIngredient } from "./artworkTemplates";

import { curatedArtworkRecipes, recipeFamilies, type RecipeFamily } from "./artworkCuratedRecipes";

const thaliaSource = "/api/v1/cards/9b7f1d05-707c-4ed3-9f0e-8ced1232c2ee/image?size=normal&edition=dka&collector=24&language=en";
const examples = [
  { title: "Warden of the Moon Gate", caption: "Rules and lore printed directly on the painted reflection.", image: new URL("./assets/thalia-moon-gate.webp", import.meta.url).href },
  { title: "Cathedral oil", caption: "Directional candlelight and a carved brass frame.", image: new URL("./assets/thalia-cathedral-oil.webp", import.meta.url).href },
  { title: "Ink and ember", caption: "Flat ink contours and a bold printed rail.", image: new URL("./assets/thalia-ink-and-ember.webp", import.meta.url).href },
  { title: "Stained glass dawn", caption: "Transmitted color through leaded panes.", image: new URL("./assets/thalia-stained-glass-dawn.webp", import.meta.url).href },
  { title: "Blackwood engraving", caption: "Carved silhouettes with two printing inks.", image: new URL("./assets/thalia-blackwood.webp", import.meta.url).href },
  { title: "Cobalt porcelain", caption: "Ivory relief with cobalt glaze in the recesses.", image: new URL("./assets/thalia-porcelain.webp", import.meta.url).href },
  { title: "Paper shadowbox", caption: "Cut-paper depth and a shallow fiber bevel.", image: new URL("./assets/thalia-paper-cut.webp", import.meta.url).href },
  { title: "Meadow field journal", caption: "Borderless watercolor with quiet reading areas.", image: new URL("./assets/thalia-meadow-wash.webp", import.meta.url).href },
  { title: "The storm archivist", caption: "Ink over watercolor with a sword crossing the rail.", image: new URL("./assets/thalia-storm-archivist.webp", import.meta.url).href },
  { title: "Brass gatewarden", caption: "A full-frame portrait with a forward rapier.", image: new URL("./assets/thalia-aster-vale.webp", import.meta.url).href },
];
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
export function ArtworkTemplateLab({ recipe, disabled, canSave, onChange, onSaveTheme, sectionRef, savedIngredients = [] }: {
  recipe: ArtworkRecipe; disabled: boolean; canSave: boolean; onChange: (recipe: ArtworkRecipe) => void;
  onSaveTheme: () => void; sectionRef?: Ref<HTMLElement>; savedIngredients?: RecipeIngredient[];
}) {
  const [category, setCategory] = useState<ArtworkTemplateGroup>("medium");
  const [query, setQuery] = useState("");
  const [family, setFamily] = useState<RecipeFamily>("Painted scenes");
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
      <h3>Template library</h3><span>{curatedArtworkRecipes.length} recipes · 50,000+ combinations</span>
    </div>
    <div className="artwork-gallery-heading">
      <div><h4>One card, ten directions</h4><p>Start from a rendered Thalia recipe, or build your own below.</p></div>
    </div>
    <div className="artwork-recipe-gallery" aria-label="Thalia source and generated cards" tabIndex={0}>
      <figure>
        <a href={thaliaSource} target="_blank" rel="noreferrer"><img src={thaliaSource} loading="lazy"
          alt="Dark Ascension printing of Thalia, Guardian of Thraben" /></a>
        <figcaption><strong>Source printing</strong><small>Dark Ascension</small></figcaption>
      </figure>
      {examples.map(example => <figure key={example.title}>
        <a href={example.image} target="_blank" rel="noreferrer"><img src={example.image} loading="lazy"
          alt={"Thalia rendered as " + example.title} /></a>
        <figcaption><strong>{example.title}</strong><small>{example.caption}</small>
          <button type="button" className="secondary-button" disabled={disabled} onClick={() => {
            const selected = curatedArtworkRecipes.find(row => row.name === example.title);
            if (selected) onChange(selected.recipe);
          }}>Use recipe</button>
        </figcaption>
      </figure>)}
    </div>
    <fieldset disabled={disabled} className="artwork-prompt-combine">
      <legend>Build a recipe</legend>
      <div className="artwork-remix-controls">
        <label>Recipe focus<select value={focus} onChange={event => setFocus(event.currentTarget.value as RecipeFocus)}>
          <option value="character">Character</option><option value="landscape">Landscape</option>
          <option value="spell">Spell</option><option value="artifact">Artifact</option>
        </select></label>
        <button type="button" onClick={() => onChange(generateArtworkRecipe(recipe, focus, pinned))}>Remix recipe</button>
        <label>Recipe collection<select value={family} onChange={event => setFamily(event.currentTarget.value as RecipeFamily)}>
          {recipeFamilies.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <label>Curated recipe<select value="" onChange={event => {
          const choice = curatedArtworkRecipes.find(item => item.name === event.currentTarget.value);
          if (choice) onChange(choice.recipe);
        }}><option value="">Choose one of this collection’s recipes</option>
          {curatedArtworkRecipes.filter(item => item.family === family).map(item => <option key={item.name}>{item.name}</option>)}
        </select></label>
      </div>
      <div className="deck-artwork-actions artwork-template-starters" aria-label="Starting recipes">
        {artworkStartingRecipes.map((preset) => <button type="button" className="secondary-button" key={preset.title}
          onClick={() => onChange({ choices: preset.choices, override: "" })}>{preset.title}</button>)}
      </div>
      <div className="artwork-template-filters">
        <label>Template category<select value={category}
          onChange={(event) => { setCategory(event.target.value as ArtworkTemplateGroup); setQuery(""); }}>
          {artworkTemplateGroups.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select></label>
        <label>Search all templates<input type="search" value={query} maxLength={100}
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
        {visible.length === 0 && <p>No templates match this search.</p>}
      </div>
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
        <button type="button" className="quiet-button" disabled={!directions.length} onClick={() => onChange(emptyArtworkRecipe)}>Clear recipe</button>
      </div>
    </fieldset>
  </section>;
}
