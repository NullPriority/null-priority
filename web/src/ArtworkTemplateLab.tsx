import { useState, type Ref } from "react";
import { artworkEffects, artworkStartingRecipes, artworkTemplateGroups, artworkTemplates, blendTargets,
  defaultArtworkEffect, effectDepths, effectEdges, effectStrengths, emptyArtworkRecipe, maxArtworkEffects, recipeDirections,
  type ArtworkBlend, type ArtworkEffect, type ArtworkRecipe, type ArtworkTemplateGroup } from "./artworkTemplates";

const thaliaSource = "https://media.wizards.com/images/magic/tcg/products/dka/jum72rexlj_en.jpg";
const samples = [
  { title: "Cathedral oil", recipe: { medium: "cathedral-oil", frame: "carved-metal", panel: "ivory" },
    image: new URL("./assets/thalia-cathedral-oil.webp", import.meta.url).href },
  { title: "Ink and ember", recipe: { medium: "ink-and-ember", frame: "inked-rails", panel: "ivory" },
    image: new URL("./assets/thalia-ink-and-ember.webp", import.meta.url).href },
  { title: "Stained glass dawn", recipe: { medium: "stained-glass", frame: "mosaic", panel: "ivory" },
    image: new URL("./assets/thalia-stained-glass-dawn.webp", import.meta.url).href },
] satisfies { title: string; recipe: ArtworkRecipe["choices"]; image: string }[];

const studioExamples = [
  {
    title: "Aster Vale, Gatewarden", source: "Thalia, Guardian of Thraben",
    description: "An original science-fantasy duelist with a rapier crossing the brass rail.",
    image: new URL("./assets/thalia-aster-vale.webp", import.meta.url).href,
    choices: { medium: "ink-and-ember", composition: "duel", frame: "carved-metal", panel: "ivory", overlap: "sword-weave" },
  },
  {
    title: "The Midnight Spark", source: "Vivi Ornitier",
    description: "A gouache mage with a light arc in front of the side rail.",
    image: new URL("./assets/vivi-midnight-spark.webp", import.meta.url).href,
    proof: new URL("./assets/vivi-layered-composite.webp", import.meta.url).href,
    choices: { medium: "gouache", frame: "archival", panel: "frosted-glass", overlap: "light-ribbons", palette: "sunset" },
  },
] satisfies { title: string; source: string; description: string; image: string; proof?: string;
  choices: ArtworkRecipe["choices"] }[];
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
export function ArtworkTemplateLab({ recipe, disabled, canSave, onChange, onSaveTheme, sectionRef }: {
  recipe: ArtworkRecipe; disabled: boolean; canSave: boolean; onChange: (recipe: ArtworkRecipe) => void;
  onSaveTheme: () => void; sectionRef?: Ref<HTMLDetailsElement>;
}) {
  const [category, setCategory] = useState<ArtworkTemplateGroup>("medium");
  const [query, setQuery] = useState("");
  const search = query.trim().toLocaleLowerCase();
  const visible = artworkTemplates.filter((template) => search
    ? (template.title + " " + template.description + " " + template.direction).toLocaleLowerCase().includes(search)
    : template.group === category);
  const effects = artworkEffects(recipe);
  const chosen = artworkTemplates.filter((template) => template.group === "overlap"
    ? effects.some(({ id }) => id === template.id) : recipe.choices[template.group] === template.id);
  const directions = recipeDirections(recipe);
  const hasEffect = (id: string) => effects.some((effect) => effect.id === id);

  function choose(group: ArtworkTemplateGroup, id?: string) {
    onChange({
      ...recipe, choices: { ...recipe.choices, [group]: id },
      ...(group === "medium" && (!id || recipe.blend?.id === id) ? { blend: undefined } : {}),
    });
  }

  function toggleEffect(id: string) {
    const next = hasEffect(id) ? effects.filter((effect) => effect.id !== id)
      : [...effects, defaultArtworkEffect(id)].slice(0, maxArtworkEffects);
    onChange({ ...recipe, choices: { ...recipe.choices, overlap: undefined }, effects: next });
  }

  function setEffect(id: string, update: Partial<ArtworkEffect>) {
    onChange({ ...recipe, effects: effects.map((effect) => effect.id === id ? { ...effect, ...update } : effect) });
  }

  return <details className="artwork-template-lab" ref={sectionRef}>
    <summary>Template library <span>{artworkTemplates.length} templates</span></summary>
    <p>Combine an illustration, layout, frame, text treatment, and effects. Keep the same recipe as you move between cards.</p>
    <fieldset disabled={disabled} className="artwork-prompt-combine">
      <legend>Build a recipe</legend>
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
      {chosen.length > 0 && <ul className="artwork-template-selection" aria-label="Recipe templates">
        {chosen.map((item) => <li key={item.id}>
          <button type="button" className="quiet-button" aria-label={"Remove " + item.title}
            onClick={() => item.group === "overlap" ? toggleEffect(item.id) : choose(item.group)}>{item.title} <span aria-hidden="true">×</span></button>
        </li>)}
      </ul>}
      {recipe.choices.medium && <div className="artwork-style-blend">
        <label>Blend with a second style
          <select value={recipe.blend?.id ?? ""} onChange={(event) => onChange({ ...recipe,
            blend: event.target.value ? { id: event.target.value, target: recipe.blend?.target ?? "background" } : undefined,
          })}>
            <option value="">Single style</option>
            {artworkTemplates.filter((template) => template.group === "medium" && template.id !== recipe.choices.medium)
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
          <legend>{artworkTemplates.find(({ id }) => id === effect.id)?.title}</legend>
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
    <details className="artwork-template-examples">
      <summary>See the same card in three styles</summary>
      <div className="artwork-template-samples" aria-label="Thalia source and generated cards">
        <figure>
          <a href={thaliaSource} target="_blank" rel="noreferrer">
            <img src={thaliaSource} loading="lazy" alt="Dark Ascension printing of Thalia, Guardian of Thraben" />
          </a>
          <figcaption><strong>Thalia</strong><small>Dark Ascension printing</small></figcaption>
        </figure>
        {samples.map((sample) => <figure key={sample.title}>
          <a href={sample.image} target="_blank" rel="noreferrer">
            <img src={sample.image} loading="lazy" alt={"Thalia rendered in " + sample.title + " style"} />
          </a>
          <figcaption><strong>{sample.title}</strong>
            <button type="button" className="secondary-button" disabled={disabled}
              onClick={() => onChange({ choices: sample.recipe, override: "" })}>Use recipe</button>
          </figcaption>
        </figure>)}
      </div>
    </details>
    <details className="artwork-template-examples">
      <summary>Finished studio examples</summary>
      <div className="artwork-template-samples artwork-studio-examples" aria-label="Finished studio examples">
        {studioExamples.map((example) => <figure key={example.title}>
          <a href={example.image} target="_blank" rel="noreferrer">
            <img src={example.image} loading="lazy" alt={example.title + " artwork for " + example.source} />
          </a>
          <figcaption>
            <strong>{example.title}</strong>
            <small>{example.source}. {example.description}</small>
            {example.proof && <a href={example.proof} target="_blank" rel="noreferrer">View composite before lettering</a>}
            <button type="button" className="secondary-button" disabled={disabled}
              onClick={() => onChange({ choices: example.choices, override: "" })}>Use this recipe</button>
          </figcaption>
        </figure>)}
      </div>
    </details>
  </details>;
}
