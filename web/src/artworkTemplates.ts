export const artworkTemplateGroups = [
  ["medium", "Illustration"],
  ["composition", "Composition"],
  ["frame", "Frame"],
  ["panel", "Rules panel"],
  ["lettering", "Lettering"],
  ["overlap", "Overart effects"],
  ["palette", "Palette"],
] as const;

export type ArtworkTemplateGroup = typeof artworkTemplateGroups[number][0];
type TemplateEntry = readonly [id: string, title: string, direction: string];

const catalog = {
  medium: [
    ["cathedral-oil", "Cathedral oil", "Hand-painted oil, broad opaque strokes, candlelit chiaroscuro and restrained silver highlights."],
    ["ink-and-ember", "Ink and ember", "Brush-ink graphic novel, tapered black contours, indigo shadow blocks and dry vermilion ink."],
    ["stained-glass", "Stained glass dawn", "Art Nouveau stained glass, articulated lead joints, broad colored panes and selective transmitted light."],
    ["woodcut", "Blackwood engraving", "Woodcut print with carved line hatching, paper grain and large hand-inked shapes."],
    ["gouache", "Matte gouache", "Opaque gouache, dry edges, layered matte blocks and a restrained hand-painted texture."],
    ["watercolor", "Watercolor wash", "Wet watercolor backgrounds with dry-brush detail at the focal point and unpainted paper highlights."],
    ["cel", "Hand-painted cel", "Hand-painted animation still, clean ink contours, two-step shadows and a painted background."],
    ["lithograph", "Two-ink lithograph", "Two-color stone lithograph with genuine ink offset, stipple shading and dense black focal shapes."],
    ["brass-etched", "Etched brass relief", "Incised metal illustration, bright etched lines on oxidized brass and a few areas of enamel color."],
    ["storybook", "Painted storybook", "Classic storybook tempera with subtle paper fibers, expressive gestures and restrained decorative flourishes."],
    ["nocturne", "Pastel nocturne", "Soft pastel on dark paper, textured broad marks and a sharply resolved pool of light."],
    ["print-comic", "Three-color pulp", "Screen-printed pulp cover with oversized halftone shadows and rich overlaps of three spot inks."],
  ],
  composition: [
    ["procession", "Street-level procession", "Low eye level, an advancing foreground figure, receding spectators and a ceremonial skyline."],
    ["duel", "Diagonal duel", "A clear dominant diagonal through the pose with a quiet counter-diagonal and room around the head."],
    ["quiet-portrait", "Quiet portrait", "Waist-up portrait, relaxed hands, dark negative space and a single well-defined silhouette."],
    ["panorama", "Panoramic full art", "Full-bleed vista with readable foreground, middle distance and far landscape; keep the focal point above rules."],
    ["low-angle", "Low-angle silhouette", "View upward from the ground; use one strong foreshortened form and a wide field of sky behind it."],
    ["diptych", "Illustrated diptych", "Two sides of one continuous scene, with a narrow visual hinge and a focal gesture connecting the halves."],
    ["print-vignette", "Isolated vignette", "Concentrate the whole gesture into an off-center vignette and let the surrounding paper breathe."],
    ["reflection", "Mirror chamber", "A grounded main figure and one deliberately framed reflection, readable as two views of one scene."],
  ],
  frame: [
    ["carved-metal", "Carved antique metal", "Narrow aged carved metal, arch details in corners and a modest highlight on upper ledges."],
    ["inked-rails", "Angular inked rails", "Thin angular ink rails, alternating exposed corners and one muted spot-color accent."],
    ["mosaic", "Leaded mosaic", "Thin bronze-and-glass inlays and a small inset geometric accent at each corner."],
    ["floating-frame", "Floating frame", "Two detached slim frame rails separated by clean art gaps, with no forced rectangular picture boundary."],
    ["borderless", "Borderless gallery", "Carry art to trim. Suggest a frame with a few independent corner marks and clear printed-field anchors."],
    ["paper-cut", "Paper-cut bevel", "Shallow layered cut-paper edge, intentional fiber and restrained shadow mostly below each plane."],
    ["constellation", "Constellation corners", "Replace side rails with tiny star-map joins and thin broken curves away from the text."],
    ["obsidian", "Obsidian and silver", "Cut obsidian rails with pale hand-worked silver edges and broad, simple surfaces."],
    ["archival", "Archival folio", "Double hairline folio border, inked registration marks and a weathered finish confined to the card edge."],
    ["copper-inlay", "Copper circuit inlay", "Stamp intermittent copper inlay into slender graphite rails; keep wiring away from printed information."],
  ],
  panel: [
    ["ivory", "Opaque ivory panel", "Use an opaque warm ivory rules panel with simple dark type and a short, quiet margin."],
    ["smoked-glass", "Smoked glass", "Use a smoked translucent rules panel. Carry a faint silhouette through at steady opacity; keep the rules crisp."],
    ["frosted-glass", "Frosted glass", "Use pale frosted glass across the entire rules area, with the artwork recognizable but evenly muted behind it."],
    ["vellum", "Folded vellum", "Set the rules on pale vellum with one restrained paper fold outside the text and soft visible grain."],
    ["negative-space", "Negative-space rules", "Use a calm area of the picture itself as the rules ground, with a narrow local matte if contrast requires it."],
    ["stone-caption", "Stone caption block", "Use flat dark slate with fine etched edges and light rules text; keep the material itself quiet."],
    ["split-caption", "Split caption", "Reserve a small distinct type-line strip above a continuous rules surface, with straightforward reading order."],
    ["spot-varnish", "Spot-varnish panel", "Keep the panel visually open with a thin gloss edge and a uniform muted field directly under text."],
  ],
  lettering: [
    ["engraved", "Engraved title", "Use a slender engraved serif title with one crisp edge highlight. Keep body text dark and conventionally readable."],
    ["humanist", "Humanist lettering", "Use robust humanist serif title and body, separated by weight and size with generous counter shapes."],
    ["blackletter-initial", "Blackletter initial", "Use one illustrated initial and restrained Roman capitals afterward; use open serif forms for rules."],
    ["monoline", "Technical monoline", "Use clean monoline small caps in the heading, with clear mana spacing and an unobtrusive humanist body."],
    ["foil-title", "Raised foil title", "Use shallow embossing and a fine specular edge on the title; preserve solid, high-contrast letter interiors."],
    ["wood-type", "Letterpress headline", "Use chunky wood-type heading letters with faint ink texture outside counters; rules remain evenly printed."],
    ["museum", "Museum caption", "Use understated editorial title typography and a clear size hierarchy without decorative separators between rules lines."],
    ["outlined", "Light title with dark keyline", "Use clean white title and subtitle with a hairline charcoal keyline and no displaced drop shadow."],
  ],
  overlap: [
    ["sword-weave", "Sword through the frame", "Interweave one continuous weapon through two frame crossings, one in front and one behind. Protect title, mana and rules."],
    ["ember-depth", "Embers with depth", "Keep the broad glow behind the subject. Let a few crisp embers cross a side rail and disappear behind the rules panel."],
    ["luminous-beam", "Luminous beam", "Start one textured light beam at a visible source, widen it toward trim and carry its spill consistently across the border."],
    ["cloak", "Cloak over the edge", "Let the silhouette of a continuous cloth fold cross the side frame; preserve anatomy and make the seam invisible."],
    ["weather", "Weather across trim", "Use one consistent angle and depth for mist, rain or snow inside and outside the frame, with quiet text zones."],
    ["suspended-debris", "Suspended fragments", "Stage sparse debris in foreground and distance; one fragment crosses a rail while the subject remains entirely readable."],
    ["botanical", "Botanical overgrowth", "Follow a single vine as it threads behind and in front of the frame, continuing each stem naturally across the seams."],
    ["glass-break", "Glass break", "Break one frame corner outward with a few matching transparent shards and a visible, continuous break origin."],
    ["wave", "Water across the margin", "Carry continuous curved water across two boundaries; use the same reflection color and scale on both sides."],
    ["light-ribbons", "Interwoven light ribbons", "Use two coherent ribbons in distinct depth planes, with a visible point of origin and no overlaps on text."],
  ],
  palette: [
    ["champagne-noir", "Champagne and charcoal", "Use charcoal, antique champagne and restrained warm silver, with strong luminance separation."],
    ["teal-persimmon", "Teal and persimmon", "Use muted teal with a small bright persimmon accent, neutral paper and navy shadow."],
    ["plum-cyan", "Ink plum and ion blue", "Use deepest plum, midnight blue, cyan highlights and clean silver as the lightest value."],
    ["oxidized", "Copper patina", "Use oxidized copper, dull turquoise and a narrow band of warm oxide highlights."],
    ["winter", "Cold winter dawn", "Use ice blue, pale lavender and iron grey, separated by the warm off-white of readable text surfaces."],
    ["bone-iron", "Bone and black iron", "Use bone, near-black iron and a small muted vermilion focal accent."],
    ["sunset", "Violet hour", "Use dusk violet and deep indigo beneath a narrow amber horizon, with restrained saturated accents."],
    ["lichen", "Lichen and pearl", "Use olive, slate, pearl and a touch of gold in the illustration without spilling color into rules text."],
  ],
} satisfies Record<ArtworkTemplateGroup, readonly TemplateEntry[]>;

export const artworkTemplates = artworkTemplateGroups.flatMap(([group]) =>
  catalog[group].map(([id, title, direction]) => ({ id, title, direction, group })),
);

export type ArtworkRecipe = {
  choices: Partial<Record<ArtworkTemplateGroup, string>>;
  override: string;
};

export const emptyArtworkRecipe: ArtworkRecipe = { choices: {}, override: "" };

export function recipeDirections(recipe: ArtworkRecipe) {
  return artworkTemplateGroups.flatMap(([group, label]) => {
    const selected = artworkTemplates.find((template) => template.group === group && template.id === recipe.choices[group]);
    return selected ? [label + ": " + selected.direction] : [];
  }).concat(recipe.override.trim() ? ["Custom direction (takes precedence over template styling): " + recipe.override.trim()] : []);
}

const recipeHeading = /(?:^|\n\n)Template recipe:\n/;

export function readArtworkRecipe(brief: string): ArtworkRecipe {
  const recipe = brief.split(recipeHeading)[1];
  if (!recipe) return emptyArtworkRecipe;
  const lines = recipe.split("\n");
  const choices: ArtworkRecipe["choices"] = {};
  for (const [group, label] of artworkTemplateGroups) {
    const entry = artworkTemplates.find((item) => item.group === group && lines.includes(label + ": " + item.direction));
    if (entry) choices[group] = entry.id;
  }
  const overridePrefix = "Custom direction (takes precedence over template styling): ";
  return { choices, override: recipe.split(overridePrefix)[1]?.trim() ?? "" };
}

export function combineArtworkBrief(brief: string, recipe: ArtworkRecipe) {
  const base = brief.split(recipeHeading)[0].trim();
  const directions = recipeDirections(recipe);
  return directions.length ? [base, "Template recipe:\n" + directions.join("\n")].filter(Boolean).join("\n\n") : base;
}
