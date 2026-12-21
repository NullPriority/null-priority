import { readArtworkCatalog, subscribeArtworkCatalog } from "./artworkRecipeCatalog.ts";

export const artworkTemplateGroups = [
  ["medium", "Illustration"],
  ["composition", "Composition"],
  ["frame", "Frame"],
  ["panel", "Rules panel"],
  ["lettering", "Lettering"],
  ["overlap", "Overart effects"],
  ["palette", "Palette"],
  ["lighting", "Lighting"],
  ["surface", "Surface"],
] as const;

export type ArtworkTemplateGroup = typeof artworkTemplateGroups[number][0];
function loadIngredients() {
  return readArtworkCatalog().ingredients.map(item => ({...item, description:item.description ?? item.direction}));
}

export let artworkTemplates = loadIngredients();
export let specialtyArtworkIngredients = new Set(artworkTemplates.filter(item => item.specialty).map(item => item.id));
subscribeArtworkCatalog(() => {
  artworkTemplates = loadIngredients();
  specialtyArtworkIngredients = new Set(artworkTemplates.filter(item => item.specialty).map(item => item.id));
});

export const effectDepths = { behind: "Behind the frame", front: "Over the frame", weave: "Weave through the frame" } as const;
export const effectStrengths = { subtle: "Subtle", balanced: "Balanced", bold: "Bold" } as const;
export const effectEdges = { auto: "Automatic", left: "Left rail", right: "Right rail", top: "Top edge", bottom: "Bottom edge" } as const;
export const blendTargets = { background: "Background", subject: "Focal subject", texture: "Print texture" } as const;
export type ArtworkEffect = { id: string; depth: keyof typeof effectDepths; strength: keyof typeof effectStrengths; edge: keyof typeof effectEdges };
export type ArtworkBlend = { id: string; target: keyof typeof blendTargets };
export const maxArtworkEffects = 3;

export const artworkCreativeDistances = [
  { id: "restyle", label: "Restyle", detail: "Keep the printing’s scene, angle and framing. Change only the style." },
  { id: "recompose", label: "Recompose", detail: "Keep the subject and setting. Change the pose and camera angle." },
  { id: "new-scene", label: "New scene", detail: "Show the same subject in a different place and event." },
  { id: "interpretive", label: "Interpretive", detail: "Replace the scene with a visual metaphor. Keep one recognizable cue." },
] as const;
export type ArtworkCreativeDistance = typeof artworkCreativeDistances[number]["id"];

export type RecipeIngredient = { id: string; name: string; category: ArtworkTemplateGroup; direction: string };
type Profile = import("./DeckTypography").Profile;
export const defaultTypography: Profile = { mode:"auto", family:"serif", title_case:"canonical",
  title_size:72, type_size:48, rules_size:44, stats_size:68, line_height:1.12, weight:600, max_reduction:12 };

function readTypography(line?: string): Profile | undefined {
  if (!line) return;
  try {
    const profile = JSON.parse(line.slice("Typography: ".length));
    if (Object.entries(defaultTypography).every(([key,value]) => typeof profile?.[key] === typeof value))
      return profile;
  } catch { /* Legacy prose is not a profile. */ }
}

export type ArtworkRecipe = {
  typography?: Profile;
  ingredients?: RecipeIngredient[];
  choices: Partial<Record<ArtworkTemplateGroup, string>>;
  override: string;
  creativeDistance?: ArtworkCreativeDistance;
  letteringIntegration?: number;
  subjectDirection?: string;
  deckStyle?: string;
  blend?: ArtworkBlend;
  effects?: ArtworkEffect[];
};

export function artworkUsesIntegratedLettering(recipe: ArtworkRecipe): boolean {
  if (recipe.letteringIntegration !== undefined) return recipe.letteringIntegration >= 75;
  const ingredient = recipe.choices.lettering;
  return Boolean(ingredient?.startsWith("inscribed-") && ingredient.endsWith("-lettering"));
}

export const emptyArtworkRecipe: ArtworkRecipe = { choices: {}, override: "" };
const backgroundEffects = new Set(["ember-depth", "weather", "rim-light", "cast-shadow", "soft-fog"]);
export function defaultArtworkEffect(id: string): ArtworkEffect {
  return { id, depth: backgroundEffects.has(id) ? "behind" : "weave", strength: "balanced", edge: "auto" };
}

export function artworkEffects(recipe: ArtworkRecipe): ArtworkEffect[] {
  return recipe.effects ?? (recipe.choices.overlap ? [defaultArtworkEffect(recipe.choices.overlap)] : []);
}

export function selectArtworkIngredient(recipe: ArtworkRecipe, group: ArtworkTemplateGroup, id?: string): ArtworkRecipe {
  if (recipe.choices[group] === id) return recipe;
  return {
    ...recipe,
    deckStyle: undefined,
    choices: { ...recipe.choices, [group]: id },
    ...(group === "medium" && (!id || recipe.blend?.id === id) ? { blend: undefined } : {}),
  };
}

export function applyArtworkIngredient(recipe: ArtworkRecipe, ingredient: RecipeIngredient): ArtworkRecipe {
  const ingredients = [...(recipe.ingredients ?? []).filter(item => item.id !== ingredient.id), ingredient];
  if (ingredient.category === "overlap") {
    const effects = artworkEffects(recipe).filter(effect => effect.id !== ingredient.id);
    return { ...recipe, deckStyle: undefined, ingredients,
      effects: [...effects, defaultArtworkEffect(ingredient.id)].slice(-maxArtworkEffects) };
  }
  return { ...selectArtworkIngredient(recipe, ingredient.category, ingredient.id), ingredients };
}

const recipeHeading = /(?:^|\n\n)Template recipe:\n/;
const overridePrefix = "Custom direction (takes precedence over template styling): ";

function validOption<T extends string>(value: string | undefined, choices: Record<T, string>, fallback: T): T {
  return value && Object.hasOwn(choices, value) ? value as T : fallback;
}

export function recipeDirections(recipe: ArtworkRecipe, persistIds = false) {
  const heading = (label: string, id: string) => persistIds ? `${label} [${id}]` : label;
  const options = [...artworkTemplates, ...(recipe.ingredients ?? []).map((ingredient) => ({
    id: ingredient.id, group: ingredient.category, direction: ingredient.direction, title: ingredient.name,
    description: ingredient.direction,
  }))];
  const result = artworkTemplateGroups.flatMap(([group, label]) => {
    if (group === "overlap") return [];
    const selected = options.find((template) => template.group === group && template.id === recipe.choices[group]);
    return selected ? [heading(label, selected.id) + ": " + selected.direction] : [];
  });
  const blend = recipe.blend;
  const secondary = options.find((item) => item.group === "medium" && item.id === blend?.id);
  if (blend && secondary && secondary.id !== recipe.choices.medium) {
    const label = heading("Style blend", secondary.id);
    result.push(persistIds ? `${label}: ${blend.target}; ${secondary.direction}`
      : `${label} for ${blendTargets[blend.target].toLowerCase()}: ${secondary.direction}`);
  }
  for (const effect of artworkEffects(recipe)) {
    const template = options.find((item) => item.group === "overlap" && item.id === effect.id);
    if (!template) continue;
    const label = heading("Overart effects", effect.id);
    result.push(persistIds ? `${label}: ${effect.depth}/${effect.strength}/${effect.edge}; ${template.direction}`
      : `${template.title} · ${effectDepths[effect.depth]}, ${effectStrengths[effect.strength]}, ${effectEdges[effect.edge]}: ${template.direction}`);
  }
  if (recipe.subjectDirection?.trim()) result.unshift("Subject direction: " + recipe.subjectDirection.trim());
  if (recipe.deckStyle) result.unshift("Deck style: " + recipe.deckStyle);
  if (recipe.letteringIntegration !== undefined) result.push("Lettering integration: " + recipe.letteringIntegration);
  if (recipe.creativeDistance) {
    const distance = artworkCreativeDistances.find(option => option.id === recipe.creativeDistance);
    if (distance) result.push("Creative distance: " + (persistIds ? distance.id : distance.label));
  }
  const p = recipe.typography;
  if (p) result.push("Typography: " + (persistIds ? JSON.stringify(p, Object.keys(defaultTypography))
    : p.mode + " · " + p.family + " · " + p.title_case.replace("_", " ") + " · " + [p.title_size,p.type_size,p.rules_size,p.stats_size].join("/") + " px"));
  return recipe.override.trim() ? [...result, overridePrefix + recipe.override.trim()] : result;
}

export function readArtworkRecipe(brief: string): ArtworkRecipe {
  const [, recipe] = brief.split(recipeHeading, 2);
  if (!recipe) return emptyArtworkRecipe;
  const overrideStart = recipe.indexOf("\n" + overridePrefix);
  const lines = (overrideStart >= 0 ? recipe.slice(0, overrideStart) : recipe).split("\n");
  const choices: ArtworkRecipe["choices"] = {};
  const ingredients: RecipeIngredient[] = [];
  for (const [group, label] of artworkTemplateGroups) {
    const prefix = label + " [user-";
    for (const line of lines.filter((entry) => entry.startsWith(prefix))) {
      const tail = line.slice(prefix.length);
      const match = /^([a-f0-9]{32})\]: (.+)$/.exec(tail);
      if (!match) continue;
      const direction = group === "overlap" ? match[2].replace(/^[a-z]+\/[a-z]+\/[a-z]+; /, "") : match[2];
      ingredients.push({ id: "user-" + match[1], name: "Custom " + label.toLowerCase(), category: group, direction });
      if (group !== "overlap") choices[group] = "user-" + match[1];
    }
  }
  for (const [group, label] of artworkTemplateGroups) {
    const entry = artworkTemplates.find((item) => item.group === group && lines.some((line) =>
      line.startsWith(`${label} [${item.id}]: `) ||
      line === label + ": " + item.description ||
      line === label + ": " + item.direction,
    ));
    if (entry) choices[group] = entry.id;
  }
  const effects: ArtworkEffect[] = [];
  for (const line of lines) {
    const match = /^Overart effects \[([a-z0-9-]+)\]: ([a-z]+)\/([a-z]+)\/([a-z]+); /.exec(line);
    if (!match || effects.length >= maxArtworkEffects || effects.some(({ id }) => id === match[1])
      || ![...artworkTemplates, ...ingredients.map((item) => ({ group: item.category, id: item.id }))]
        .some((template) => template.group === "overlap" && template.id === match[1])) continue;
    effects.push({ id: match[1], depth: validOption(match[2], effectDepths, "weave"),
      strength: validOption(match[3], effectStrengths, "balanced"), edge: validOption(match[4], effectEdges, "auto") });
  }
  const blendLine = lines.find((line) => line.startsWith("Style blend ["));
  const style = blendLine && /^Style blend \[([a-z0-9-]+)\]: ([a-z]+); (.+)$/.exec(blendLine);
  if (style && /^user-[a-f0-9]{32}$/.test(style[1]) && !ingredients.some(item => item.id === style[1])) {
    ingredients.push({ id: style[1], name: "Custom secondary style", category: "medium", direction: style[3] });
  }
  const blend = style && style[1] !== choices.medium && (artworkTemplates.some((item) => item.group === "medium" && item.id === style[1])
    || ingredients.some(item => item.category === "medium" && item.id === style[1]))
    ? { id: style[1], target: validOption(style[2], blendTargets, "texture") } : undefined;
  const override = overrideStart >= 0 ? recipe.slice(overrideStart + overridePrefix.length + 1).trim()
    : recipe.startsWith(overridePrefix) ? recipe.slice(overridePrefix.length).trim() : "";
  if (effects.length) delete choices.overlap;
  const distance = artworkCreativeDistances.find(option => lines.includes("Creative distance: " + option.id));
  const deckStyle = lines.find(line => line.startsWith("Deck style: "))?.slice("Deck style: ".length).trim();
  const subjectDirection = lines.find(line => line.startsWith("Subject direction: "))?.slice("Subject direction: ".length).trim();
  const integration = lines.find(line => /^Lettering integration: (?:[0-9]|[1-9][0-9]|100)$/.test(line));
  const letteringIntegration = integration === undefined ? undefined : Number(integration.split(": ")[1]);
  const typography = readTypography(lines.find(line => line.startsWith("Typography: ")));
  return { choices, override, ...(typography ? { typography } : {}), ...(distance ? { creativeDistance: distance.id } : {}), ...(deckStyle ? { deckStyle } : {}),
    ...(effects.length ? { effects } : {}), ...(blend ? { blend } : {}), ...(ingredients.length ? { ingredients } : {}),
    ...(letteringIntegration !== undefined ? { letteringIntegration } : {}), ...(subjectDirection ? { subjectDirection } : {}) };
}

export function artworkBriefBase(brief: string) {
  return brief.split(recipeHeading, 1)[0].trim();
}

export function combineArtworkBrief(brief: string, recipe: ArtworkRecipe) {
  const base = artworkBriefBase(brief);
  const directions = recipeDirections(recipe, true);
  return directions.length ? [base, "Template recipe:\n" + directions.join("\n")].filter(Boolean).join("\n\n") : base;
}
export type RecipeFocus = "character" | "landscape" | "spell" | "artifact";
const focusCompositions: Record<RecipeFocus, string[]> = {
  character: ["duel", "quiet-portrait", "low-angle", "procession", "reflection", "diptych"],
  landscape: ["panorama", "reflection", "print-vignette", "diptych", "procession", "low-angle"],
  spell: ["duel", "print-vignette", "low-angle", "diptych", "reflection", "panorama"],
  artifact: ["quiet-portrait", "print-vignette", "reflection", "low-angle", "diptych", "duel"],
};
const focusEffects: Record<RecipeFocus, string[]> = {
  character: ["sword-weave", "cloak", "rim-light", "paper-petals", "cast-shadow", "ember-depth"],
  landscape: ["soft-fog", "weather", "botanical", "wave", "paper-petals", "cast-shadow"],
  spell: ["luminous-beam", "light-ribbons", "prism-echo", "glass-break", "suspended-debris", "ember-depth"],
  artifact: ["rim-light", "prism-echo", "cast-shadow", "glass-break", "soft-fog", "suspended-debris"],
};

export function generateArtworkRecipe(
  current: ArtworkRecipe, focus: RecipeFocus, pinned: ReadonlySet<ArtworkTemplateGroup>, random = Math.random,
): ArtworkRecipe {
  const possibilities = (group: ArtworkTemplateGroup) => artworkTemplates.filter((template) =>
    !specialtyArtworkIngredients.has(template.id) && template.group === group
      && (group !== "composition" || focusCompositions[focus].includes(template.id)));
  const pick = <T,>(options: T[], old?: T) => {
    const fresh = options.filter((value) => value !== old);
    const eligible = fresh.length ? fresh : options;
    return eligible[Math.min(eligible.length - 1, Math.floor(random() * eligible.length))];
  };
  const choices = { ...current.choices };
  for (const [group] of artworkTemplateGroups) {
    if (group === "overlap" || pinned.has(group)) continue;
    const options = possibilities(group).map(({ id }) => id);
    choices[group] = pick(options, choices[group]);
  }
  const first = pick(focusEffects[focus], artworkEffects(current)[0]?.id);
  const next = pick(focusEffects[focus].filter(id => id !== first && backgroundEffects.has(id)));
  const effects = pinned.has("overlap") ? artworkEffects(current) : [
    { ...defaultArtworkEffect(first), strength: "balanced" as const },
    ...(next ? [{ ...defaultArtworkEffect(next), depth: "behind" as const, strength: "subtle" as const }] : []),
  ];
  const blend = pinned.has("medium") ? current.blend : undefined;
  const revised = artworkTemplateGroups.some(([group]) => choices[group] !== current.choices[group])
    || !pinned.has("overlap");
  return { ...current, ...(revised ? { deckStyle: undefined } : {}), choices, effects, blend };
}
