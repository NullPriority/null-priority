import { useEffect, useMemo, useState } from "react";
import { request, type DeckPrinting } from "./api";
import { artworkGalleryImage } from "./artworkGalleryImages";
import { normalizeRecipeSearch, selectableArtworkRecipes } from "./artworkCuratedRecipes";
import { artworkTemplates, type ArtworkCreativeDistance, type ArtworkTemplateGroup } from "./artworkTemplates";
import sources from "./artworkTemplateSources.json";

export type TemplateSource = { oracle: string; face: number; printing: DeckPrinting; card_name?: string };
export type TemplateIngredients = Partial<Record<Exclude<ArtworkTemplateGroup,"overlap">, string | null>>;
export type ManagedTemplate = {
  template: string;
  settings: { name?: string; direction?: string; creative_distance?: ArtworkCreativeDistance; source?: TemplateSource; ingredients?: TemplateIngredients };
  published: string | null;
  published_card?: string | null;
  draft?: string | null;
  draft_version?: number | null;
  version?: number;
};
export type TemplateCatalog = { templates: ManagedTemplate[] };

export const publicTemplatesPath = "/api/v1/artwork/templates";
export const adminTemplatesPath = "/api/v1/admin/artwork/templates";
export const templateSources: Readonly<Record<string, TemplateSource>> = sources;

export function templateImage(id: string, published?: string | null) {
  return published ? publicTemplatesPath + "/" + id + "/" + published + ".png" : artworkGalleryImage(id);
}

export function customizeArtworkTemplate(preset: typeof selectableArtworkRecipes[number], row?: ManagedTemplate) {
  const settings = row?.settings;
  if (!settings) return preset;
  const name = settings.name ?? preset.name;
  const choices = { ...preset.recipe.choices };
  for (const [group, id] of Object.entries(settings.ingredients ?? {}) as [ArtworkTemplateGroup, string | null][]) {
    if (id === null) delete choices[group];
    else if (artworkTemplates.some(option => option.group === group && option.id === id)) choices[group] = id;
  }
  const recipe = {
    ...preset.recipe, choices,
    ...(Object.keys(settings.ingredients ?? {}).length ? {deckStyle: undefined} : {}),
    override: settings.direction ?? preset.recipe.override,
    creativeDistance: settings.creative_distance ?? preset.recipe.creativeDistance,
  };
  const title = (group: ArtworkTemplateGroup) => artworkTemplates.find(item => item.group === group && item.id === choices[group])?.title;
  const art = [title("medium"), title("palette")].filter(Boolean).join(" · ");
  const layout = [title("frame"), title("panel")].filter(Boolean).join(" · ");
  return { ...preset, name, recipe, art, layout, searchText: preset.searchText + " " + normalizeRecipeSearch([name, row?.published_card, settings.source?.card_name, art, layout].join(" ")) };
}

export function useArtworkGalleryCatalog() {
  const [catalog, setCatalog] = useState<TemplateCatalog>();
  useEffect(() => {
    const control = new AbortController();
    void request<TemplateCatalog>(publicTemplatesPath, { signal: control.signal, cache: "no-cache" })
      .then(next => { if (!control.signal.aborted) setCatalog(next); }, () => {});
    return () => control.abort();
  }, []);
  return useMemo(() => {
    const rows = new Map(catalog?.templates.map(row => [row.template, row] as const));
    return {
      presets: selectableArtworkRecipes.map(preset => customizeArtworkTemplate(preset, rows.get(preset.id))),
      rows,
    };
  }, [catalog]);
}
