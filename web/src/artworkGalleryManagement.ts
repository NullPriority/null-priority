import { useEffect, useMemo, useState } from "react";
import { request, type DeckPrinting } from "./api";
import { artworkGalleryImage } from "./artworkGalleryImages";
import { normalizeRecipeSearch, selectableArtworkRecipes } from "./artworkCuratedRecipes";
import { artworkTemplates, type ArtworkCreativeDistance, type ArtworkTemplateGroup } from "./artworkTemplates";
import { useArtworkRecipeCatalog } from "./useArtworkRecipeCatalog";
import sources from "./artworkTemplateSources.json";

export type TemplateSource = { oracle: string; face: number; printing: DeckPrinting; card_name?: string };
export type TemplateIngredients = Partial<Record<Exclude<ArtworkTemplateGroup,"overlap">, string | null>>;
export type TemplateSettings = { typography?: import("./DeckTypography").Profile; name?: string; direction?: string; creative_distance?: ArtworkCreativeDistance; lettering_integration?: number; subject_direction?: string; source?: TemplateSource; ingredients?: TemplateIngredients };
export type ManagedTemplate = {
  typography_check?: import("./artworkGeneration").ArtworkGenerationStatus["typography_check"];
  template: string;
  settings: TemplateSettings;
  published: string | null;
  published_card?: string | null;
  draft?: string | null;
  draft_version?: number | null;
  draft_source?: TemplateSource | null;
  draft_settings?: TemplateSettings | null;
  previous_published?: string | null;
  version?: number;
};
export type TemplateCatalog = { templates: ManagedTemplate[] };
export type TemplateJobState = "waiting" | "working" | "ready" | "failed" | "interrupted" | "cancelled" | "superseded";
export const jobLabels: Record<TemplateJobState, string> = {
  waiting: "Queued", working: "Generating", ready: "Draft generated", failed: "Generation failed", interrupted: "Interrupted",
  cancelled: "Cancelled", superseded: "Template changed during generation",
};

export type TemplateRun = {
  id: string;
  active: boolean;
  stopping: boolean;
  counts: Partial<Record<TemplateJobState, number>>;
  templates: {template: string; state: TemplateJobState}[];
};
export type ManagedTemplateCatalog = TemplateCatalog & { run: TemplateRun | null; generation_available: boolean };

export const publicTemplatesPath = "/api/v1/artwork/templates";
export const adminTemplatesPath = "/api/v1/admin/artwork/templates";
export const templateSources: Readonly<Record<string, TemplateSource>> = sources;

export function defaultTemplateSource(preset: typeof selectableArtworkRecipes[number]): TemplateSource {
  // Every curated example has a pinned printing in the source catalog.
  return { ...templateSources[preset.card], card_name: preset.card };
}

export function templateImage(id: string, published?: string | null) {
  return published ? publicTemplatesPath + "/" + id + "/" + published + ".png?preview=true" : artworkGalleryImage(id);
}

// A missing or interrupted published thumbnail must not blank a working local example.
export function useTemplatePreviews() {
  const [failed, setFailed] = useState<Set<string>>(() => new Set());
  return (id: string, published?: string | null, thumbnail = true) => {
    const remote = published && templateImage(id, published);
    const url = remote && !failed.has(remote) ? remote + (thumbnail ? "&thumbnail=true" : "") : artworkGalleryImage(id);
    return {
      url,
      onError: remote && !failed.has(remote) ? () => setFailed(previous => new Set(previous).add(remote)) : undefined,
    };
  };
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
    typography: settings.typography ?? preset.recipe.typography,
    letteringIntegration: settings.lettering_integration ?? preset.recipe.letteringIntegration,
    subjectDirection: settings.subject_direction ?? preset.recipe.subjectDirection,
  };
  const title = (group: ArtworkTemplateGroup) => artworkTemplates.find(item => item.group === group && item.id === choices[group])?.title;
  const art = [title("medium"), title("palette")].filter(Boolean).join(" · ");
  const layout = [title("frame"), title("panel")].filter(Boolean).join(" · ");
  return { ...preset, name, recipe, art, layout, searchText: preset.searchText + " " + normalizeRecipeSearch([name, row?.published_card, settings.source?.card_name, art, layout].join(" ")) };
}

export function useArtworkGalleryCatalog() {
  const [catalog, setCatalog] = useState<TemplateCatalog>();
  const recipeCatalog = useArtworkRecipeCatalog();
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
  }, [catalog, recipeCatalog]);
}
