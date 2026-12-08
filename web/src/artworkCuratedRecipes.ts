import { artworkEffects, artworkTemplates } from "./artworkTemplates.ts";
import { readArtworkCatalog, subscribeArtworkCatalog } from "./artworkRecipeCatalog.ts";

export type RecipeFamily = string;
export let recipeFamilies = readArtworkCatalog().collections;

export const normalizeRecipeSearch = (text: string) =>
  text.normalize("NFKD").replace(/\p{Mark}/gu, "").toLocaleLowerCase();

function loadPresets() {
  const titles = new Map(artworkTemplates.map(ingredient => [ingredient.id, ingredient.title]));
  const describe = (...ids: (string | undefined)[]) => ids.flatMap(id => id ? titles.get(id) ?? [] : []).join(" · ");
  return readArtworkCatalog().presets.map(preset => {
    const {medium, palette, frame, panel} = preset.recipe.choices;
    const ingredientIds = [...Object.values(preset.recipe.choices), ...artworkEffects(preset.recipe).map(effect => effect.id)];
    const searchText = normalizeRecipeSearch([preset.name, preset.legacyName, preset.family, preset.card,
      ...ingredientIds.map(id => titles.get(id))].join(" "));
    return { ...preset, art:describe(medium, palette), layout:describe(frame, panel), searchText };
  });
}

export let selectableArtworkRecipes = loadPresets();
subscribeArtworkCatalog(() => {
  recipeFamilies = readArtworkCatalog().collections;
  selectableArtworkRecipes = loadPresets();
});

export function findArtworkPreset(value?: string) {
  if (!value) return undefined;
  return selectableArtworkRecipes.find(preset =>
    preset.id === value || preset.legacyName === value || preset.name === value);
}
