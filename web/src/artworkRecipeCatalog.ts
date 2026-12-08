import bundledCatalog from "./artwork-recipe-catalog.json" with { type: "json" };
import type { ArtworkRecipe, ArtworkTemplateGroup } from "./artworkTemplates.ts";

export type ArtworkIngredient = {
  id: string;
  group: ArtworkTemplateGroup;
  title: string;
  direction: string;
  description?: string;
  specialty?: boolean;
};

export type ArtworkPresetDefinition = {
  id: string;
  name: string;
  legacyName: string;
  family: string;
  card: string;
  caption?: string;
  recipe: ArtworkRecipe;
};

export type ArtworkRecipeCatalog = {
  schema_version: 1;
  collections: string[];
  ingredients: ArtworkIngredient[];
  presets: ArtworkPresetDefinition[];
};

let current = bundledCatalog as ArtworkRecipeCatalog;
const listeners = new Set<() => void>();

export function readArtworkCatalog() { return current; }

export function setArtworkCatalog(next: ArtworkRecipeCatalog) {
  if (JSON.stringify(next) === JSON.stringify(current)) return;
  current = next;
  listeners.forEach(notify => notify());
}

export function subscribeArtworkCatalog(notify: () => void) {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
}
