import { artworkEffects, artworkStartingRecipes, artworkTemplates, defaultArtworkEffect, type ArtworkRecipe } from "./artworkTemplates.ts";

import { artworkDesignCollections, artworkDesignRecipes } from "./artworkPreviewRecipes.ts";
import { artworkRecipeDeckStyles, artworkRecipeTitles } from "./artworkRecipeEditorial.ts";

const originalRecipeFamilies = ["Painted scenes", "Printmaking", "Crafted objects", "Graphic editions", "Overframe"] as const;
export const recipeFamilies = [...artworkDesignCollections, ...originalRecipeFamilies] as const;
export type RecipeFamily = typeof recipeFamilies[number];

type Entry = readonly [
  title: string, medium: string, composition: string, frame: string, panel: string,
  lettering: string, lighting: string, surface: string, palette: string, effect?: string,
];
const designs: Record<typeof originalRecipeFamilies[number], readonly Entry[]> = {
  "Painted scenes": [
    ["Cathedral oil", "cathedral-oil", "low-angle", "carved-metal", "ivory", "engraved", "candle-ring", "uncoated-stock", "champagne-noir"],
    ["Meadow field journal", "watercolor", "panorama", "borderless", "negative-space", "museum", "paper-light", "uncoated-stock", "lichen", "weather"],
    ["Lantern crossing", "gouache", "procession", "paper-cut", "vellum", "humanist", "candle-ring", "pressed-fiber", "teal-persimmon"],
    ["Moonlit storybook", "storybook", "quiet-portrait", "constellation", "frosted-glass", "engraved", "lunar-blue", "pencil-tooth", "sunset", "soft-fog"],
    ["Rain on charcoal", "nocturne", "reflection", "obsidian", "smoked-glass", "outlined", "lunar-blue", "pencil-tooth", "plum-cyan", "weather"],
    ["Winter air", "watercolor", "print-vignette", "floating-frame", "negative-space", "humanist", "paper-light", "uncoated-stock", "winter"],
    ["Dawn through the vines", "gouache", "panorama", "borderless", "vellum", "museum", "raking-sun", "pressed-fiber", "lichen", "botanical"],
    ["Portrait in candle wax", "cathedral-oil", "quiet-portrait", "archival", "stone-caption", "engraved", "candle-ring", "uncoated-stock", "bone-iron"],
    ["Evening vellum", "storybook", "diptych", "paper-cut", "ivory", "blackletter-initial", "backlit-veil", "pressed-fiber", "sunset"],
    ["Warden of the Moon Gate", "gouache", "low-angle", "borderless", "bare-inscription", "museum", "backlit-veil", "uncoated-stock", "sunset", "soft-fog"],
  ],
  "Printmaking": [
    ["Blackwood engraving", "woodcut", "duel", "archival", "ivory", "wood-type", "backlit-veil", "uncoated-stock", "bone-iron"],
    ["A spell in two inks", "lithograph", "print-vignette", "inked-rails", "smoked-glass", "monoline", "split-gel", "screen-grain", "plum-cyan", "luminous-beam"],
    ["Three-plate adventure", "print-comic", "procession", "inked-rails", "split-caption", "wood-type", "raking-sun", "screen-grain", "teal-persimmon"],
    ["Drypoint shadow", "woodcut", "quiet-portrait", "archival", "vellum", "engraved", "raking-sun", "pencil-tooth", "champagne-noir", "cast-shadow"],
    ["Indigo edition", "lithograph", "diptych", "floating-frame", "side-caption", "museum", "paper-light", "uncoated-stock", "winter"],
    ["Matchbook cover", "print-comic", "print-vignette", "paper-cut", "ivory", "wood-type", "split-gel", "screen-grain", "bone-iron", "ember-depth"],
    ["Night etching", "woodcut", "reflection", "obsidian", "stone-caption", "humanist", "lunar-blue", "pencil-tooth", "plum-cyan"],
    ["Burnished copper plate", "brass-etched", "low-angle", "copper-inlay", "vellum", "engraved", "raking-sun", "enameled", "oxidized"],
    ["Folio at first light", "lithograph", "panorama", "archival", "negative-space", "museum", "raking-sun", "uncoated-stock", "lichen"],
    ["Wartime broadsheet", "ink-and-ember", "procession", "inked-rails", "split-caption", "wood-type", "paper-light", "screen-grain", "champagne-noir", "weather"],
  ],
  "Crafted objects": [
    ["Stained glass dawn", "stained-glass", "quiet-portrait", "mosaic", "ivory", "foil-title", "backlit-veil", "enameled", "champagne-noir"],
    ["Cobalt porcelain", "ceramic-relief", "duel", "mosaic", "ivory", "engraved", "paper-light", "crackle-glaze", "winter"],
    ["Paper shadowbox", "paper-silhouette", "low-angle", "paper-cut", "vellum", "humanist", "paper-light", "pressed-fiber", "teal-persimmon"],
    ["Carved temple relief", "brass-etched", "diptych", "carved-metal", "stone-caption", "engraved", "raking-sun", "enameled", "oxidized"],
    ["Blue enamel cameo", "ceramic-relief", "print-vignette", "obsidian", "frosted-glass", "monoline", "lunar-blue", "enameled", "plum-cyan"],
    ["Vellum theatre", "paper-silhouette", "procession", "floating-frame", "ivory", "wood-type", "candle-ring", "pressed-fiber", "bone-iron"],
    ["Irises in leaded glass", "stained-glass", "panorama", "mosaic", "frosted-glass", "humanist", "backlit-veil", "crackle-glaze", "lichen", "botanical"],
    ["Hammered black silver", "brass-etched", "quiet-portrait", "obsidian", "stone-caption", "outlined", "split-gel", "enameled", "champagne-noir"],
    ["Porcelain reflection", "ceramic-relief", "reflection", "floating-frame", "spot-varnish", "museum", "raking-sun", "crackle-glaze", "oxidized", "prism-echo"],
    ["Cut-paper night garden", "paper-silhouette", "panorama", "constellation", "negative-space", "humanist", "lunar-blue", "pressed-fiber", "sunset", "paper-petals"],
  ],
  "Graphic editions": [
    ["Ink and ember", "ink-and-ember", "duel", "inked-rails", "ivory", "humanist", "split-gel", "screen-grain", "bone-iron"],
    ["Sunrise animation cel", "cel", "quiet-portrait", "floating-frame", "vellum", "outlined", "raking-sun", "uncoated-stock", "teal-persimmon"],
    ["Midnight chase", "cel", "low-angle", "copper-inlay", "luminous-baseline", "monoline", "lunar-blue", "screen-grain", "plum-cyan", "light-ribbons"],
    ["Twilight signplate", "print-comic", "reflection", "copper-inlay", "stone-caption", "monoline", "split-gel", "enameled", "sunset"],
    ["Quiet museum print", "gouache", "print-vignette", "borderless", "negative-space", "museum", "paper-light", "uncoated-stock", "winter"],
    ["The red curtain", "ink-and-ember", "diptych", "floating-frame", "split-caption", "outlined", "candle-ring", "pressed-fiber", "bone-iron", "cloak"],
    ["Chrome arcade", "cel", "procession", "copper-inlay", "spot-varnish", "monoline", "split-gel", "enameled", "teal-persimmon"],
    ["Indigo alley", "nocturne", "low-angle", "archival", "smoked-glass", "museum", "lunar-blue", "pencil-tooth", "plum-cyan"],
    ["Postcard from the coast", "gouache", "panorama", "paper-cut", "split-caption", "wood-type", "raking-sun", "uncoated-stock", "lichen"],
    ["Split-color study", "cel", "diptych", "borderless", "negative-space", "monoline", "split-gel", "screen-grain", "winter"],
  ],
  "Overframe": [
    ["The storm archivist", "ink-and-ember", "duel", "floating-frame", "vellum", "humanist", "backlit-veil", "uncoated-stock", "teal-persimmon", "sword-weave"],
    ["Brass gatewarden", "cathedral-oil", "low-angle", "carved-metal", "ivory", "foil-title", "raking-sun", "enameled", "champagne-noir", "sword-weave"],
    ["Glass against the wind", "stained-glass", "duel", "mosaic", "frosted-glass", "outlined", "split-gel", "crackle-glaze", "winter", "glass-break"],
    ["The river breaks out", "watercolor", "panorama", "floating-frame", "smoked-glass", "museum", "raking-sun", "uncoated-stock", "oxidized", "wave"],
    ["Crimson cord", "cel", "quiet-portrait", "obsidian", "stone-caption", "monoline", "split-gel", "enameled", "bone-iron", "light-ribbons"],
    ["Petals at the gate", "gouache", "procession", "carved-metal", "ivory", "engraved", "paper-light", "pressed-fiber", "lichen", "paper-petals"],
    ["Beams through obsidian", "lithograph", "reflection", "obsidian", "smoked-glass", "outlined", "lunar-blue", "screen-grain", "plum-cyan", "luminous-beam"],
    ["Raised dust of summer", "print-comic", "duel", "inked-rails", "split-caption", "wood-type", "raking-sun", "screen-grain", "teal-persimmon", "suspended-debris"],
    ["Hidden branch", "paper-silhouette", "reflection", "floating-frame", "vellum", "humanist", "paper-light", "pressed-fiber", "lichen", "botanical"],
    ["The split prism", "ceramic-relief", "print-vignette", "constellation", "spot-varnish", "foil-title", "backlit-veil", "crackle-glaze", "sunset", "prism-echo"],
  ],
};

const originalRecipes = originalRecipeFamilies.flatMap(family => designs[family].map(([name, medium, composition, frame, panel,
  lettering, lighting, surface, palette, effect]) => {
  const recipe: ArtworkRecipe = {
    choices: { medium, composition, frame, panel, lettering, lighting, surface, palette }, override: "",
    ...(effect ? { effects: [defaultArtworkEffect(effect)] } : {}),
    ...(name === "The storm archivist" ? { blend: { id: "watercolor", target: "background" } } : {}),
  };
  return { name, family, recipe };
}));

export const normalizeRecipeSearch = (text: string) =>
  text.normalize("NFKD").replace(/\p{Mark}/gu, "").toLocaleLowerCase();

const exampleCards: Record<string, string> = {
  "moonlit-storybook": "Vivi Ornitier",
  "winter-air": "Island",
  "dawn-through-the-vines": "Forest",
  "a-spell-in-two-inks": "Lightning Bolt",
  "indigo-edition": "Counterspell",
  "burnished-copper-plate": "Arcane Signet",
  "folio-at-first-light": "Plains",
  "irises-in-leaded-glass": "Forest",
  "hammered-black-silver": "Shivan Dragon",
  "porcelain-reflection": "Opt",
  "cut-paper-night-garden": "Swamp",
  "midnight-chase": "Lightning Bolt",
  "twilight-signplate": "Arcane Signet",
  "chrome-arcade": "Vivi Ornitier",
  "postcard-from-the-coast": "Island",
  "split-color-study": "Veyran, Voice of Duality",
  "the-river-breaks-out": "Island",
  "crimson-cord": "Vivi Ornitier",
  "beams-through-obsidian": "Lightning Bolt",
  "hidden-branch": "Forest",
  "the-split-prism": "Opt",
  "borderless-landscape": "Flooded Strand",
  "spell-in-two-inks": "Counterspell",
};

const ingredientTitles = new Map(artworkTemplates.map(ingredient => [ingredient.id, ingredient.title]));
export const selectableArtworkRecipes = [
  ...artworkDesignRecipes,
  ...originalRecipes,
  ...artworkStartingRecipes.map(({ title, family, choices }) => ({
    name: title, family, recipe: { choices, override: "" } satisfies ArtworkRecipe,
  })),
].map(preset => {
  const id = "id" in preset ? preset.id : normalizeRecipeSearch(preset.name).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const card = "card" in preset ? preset.card : exampleCards[id] ?? "Thalia, Guardian of Thraben";
  const legacyName = preset.name;
  const name = artworkRecipeTitles[id] ?? legacyName;
  const { medium, palette, frame, panel } = preset.recipe.choices;
  const describe = (...ids: (string | undefined)[]) => ids.flatMap(id => id ? ingredientTitles.get(id) ?? [] : []).join(" · ");
  const art = describe(medium, palette);
  const layout = describe(frame, panel);
  const deckStyle = artworkRecipeDeckStyles[id];
  const ingredientIds = [...Object.values(preset.recipe.choices), ...artworkEffects(preset.recipe).map(effect => effect.id)];
  const searchText = normalizeRecipeSearch([name, legacyName, preset.family, card,
    ...ingredientIds.map(ingredientId => ingredientTitles.get(ingredientId))].join(" "));
  const recipe: ArtworkRecipe = { ...preset.recipe, creativeDistance: "new-scene", ...(deckStyle ? { deckStyle } : {}) };
  return { ...preset, name, legacyName, recipe, id, card, art, layout,
    caption: "caption" in preset ? preset.caption : undefined, searchText };
});

export function findArtworkPreset(value?: string) {
  if (!value) return undefined;
  return selectableArtworkRecipes.find(preset =>
    preset.id === value || preset.legacyName === value || preset.name === value);
}
