import { artworkCreativeDistances, artworkEffects, artworkTemplateGroups, artworkTemplates } from "./artworkTemplates";
import type { customizeArtworkTemplate } from "./artworkGalleryManagement";

export function ArtworkTemplateRecipe({ template }: { template: ReturnType<typeof customizeArtworkTemplate> }) {
  const distance = artworkCreativeDistances.find(item => item.id === template.recipe.creativeDistance);
  const ingredientTitles = new Map(artworkTemplates.map(ingredient => [ingredient.id, ingredient.title]));
  return <>
    <dl className="artwork-gallery-style-summary">
      <div><dt>Art and palette</dt><dd>{template.art}</dd></div>
      <div><dt>Frame and text</dt><dd>{template.layout}</dd></div>
    </dl>
    {distance && <p><strong>{distance.label}</strong> · {distance.detail}</p>}
    {template.recipe.deckStyle && <p>{template.recipe.deckStyle}</p>}
    {template.caption && <p>{template.caption}</p>}
    {template.recipe.subjectDirection && template.recipe.subjectDirection !== template.caption &&
      <p><strong>Focal subject</strong> · {template.recipe.subjectDirection}</p>}
    {template.recipe.letteringIntegration !== undefined && <p>Lettering integration · {template.recipe.letteringIntegration}%</p>}
    <dl>
      {artworkTemplateGroups.map(([group, label]) => {
        const id = template.recipe.choices[group];
        return group !== "overlap" && id && <div key={group}><dt>{label}</dt><dd>{ingredientTitles.get(id)}</dd></div>;
      })}
      {artworkEffects(template.recipe).map(effect => <div key={effect.id}><dt>Overart</dt>
        <dd>{ingredientTitles.get(effect.id)} · {effect.depth} · {effect.strength} · {effect.edge}</dd></div>)}
    </dl>
  </>;
}
