import { artworkDesignIngredients } from "./artworkPreviewRecipes.ts";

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
type TemplateEntry = readonly [id: string, title: string, description: string, direction?: string];

const catalog = {
  medium: [
    ["ceramic-relief", "Glazed porcelain relief", "Shape polished ivory relief over a deep cobalt ground. Keep glaze in the recesses and reserve simple clean areas for print."],
    ["paper-silhouette", "Paper shadowbox", "Build the scene from nested cut-paper silhouettes, with shallow cast shadows and a visible fiber edge."],
    ["cathedral-oil", "Cathedral oil", "Hand-painted oil, broad opaque strokes, candlelit chiaroscuro and restrained silver highlights.", "Model faces, artifacts, and stone with a few opaque brush masses and selective impasto. Reserve candlelit edges for the focal subject. Let the palette choose pigments; keep precise highlights sparse."],
    ["ink-and-ember", "Ink and ember", "Brush-ink graphic novel, tapered black contours, indigo shadow blocks and dry vermilion ink.", "Use brush-ink graphic novel contours, broad solid shadow shapes and dry ink accents. Map any ink colors to the selected palette. Keep outlines sparse inside lit forms."],
    ["stained-glass", "Stained glass dawn", "Art Nouveau stained glass, articulated lead joints, broad colored panes and selective transmitted light.", "Build the illustration from coherent Art Nouveau panes and leading that follows the silhouette and composition. Limit tiny color fragments to one light source and keep leading out of the type areas."],
    ["woodcut", "Blackwood engraving", "Woodcut print with carved line hatching, paper grain and large hand-inked shapes.", "Use off-white paper cutouts, flat ink masses and directional knife hatching. Reserve crosshatch for a single plane; omit smooth digital gradients and halftone dots."],
    ["gouache", "Matte gouache", "Opaque gouache, dry edges, layered matte blocks and a restrained hand-painted texture.", "Build forms from opaque, dry-edged gouache strokes. Limit the focal subject to a few readable value groups and retain visible brushwork in the quieter background."],
    ["watercolor", "Watercolor wash", "Wet watercolor backgrounds with dry-brush detail at the focal point and unpainted paper highlights."],
    ["cel", "Hand-painted cel", "Hand-painted animation still, clean ink contours, two-step shadows and a painted background."],
    ["lithograph", "Two-ink lithograph", "Two-color stone lithograph with genuine ink offset, stipple shading and dense black focal shapes.", "Use two spot inks over paper. If there is a palette, take its darkest value and one accent as the two inks. Use their overprint for the third value and omit extra pigments."],
    ["brass-etched", "Etched brass relief", "Incised metal illustration, bright etched lines on oxidized brass and a few areas of enamel color.", "Depict the scene as shallow relief. Use directional engraved lines on one metal ground and small enamel insets. The card frame keeps its separately selected material."],
    ["storybook", "Painted storybook", "Classic storybook tempera with subtle paper fibers, expressive gestures and restrained decorative flourishes."],
    ["nocturne", "Pastel nocturne", "Soft pastel on dark paper, textured broad marks and a sharply resolved pool of light."],
    ["print-comic", "Three-color pulp", "Screen-printed pulp cover with oversized halftone shadows and rich overlaps of three spot inks.", "Separate the scene into three spot-ink plates and paper, borrowing pigments from the chosen palette. Offset only broad background shapes; keep the focal silhouette solid."],
  ],
  composition: [
    ["procession", "Street-level perspective", "Low eye level and a clear route from the foreground into the scene.", "Use street-level perspective and a clear route into the scene. Follow existing figures where present, or use roads, columns, or receding shapes on location and object cards."],
    ["duel", "Dominant diagonal", "One strong diagonal with a quieter counter-diagonal and room around the focal point.", "Build one dominant diagonal through the existing subject, motion, or terrain. Use a quieter counter-diagonal and avoid adding a second fighter or weapon."],
    ["quiet-portrait", "Isolated focal subject", "One well-defined silhouette with dark negative space around it.", "Isolate one focal subject with a clean silhouette and calm negative space. Use a close figure portrait, an object study, or an intimate detail of a place according to the card."],
    ["panorama", "Panoramic full art", "Full-bleed vista with readable foreground, middle distance and far landscape; keep the focal point above rules.", "Suggest a broad vista within the portrait card through three depth planes and lateral lines. Keep the focal point above the rules and arrange the selected framing separately."],
    ["low-angle", "Low-angle silhouette", "View upward from the ground; use one strong foreshortened form and a wide field of sky behind it.", "Set a low viewpoint with one strongly foreshortened subject or structure and readable open space above. Preserve limb or object proportions and avoid stretching to fill the card."],
    ["diptych", "Illustrated diptych", "Two sides of one continuous scene, with a narrow visual hinge and a focal gesture connecting the halves.", "Use two distinct views or moments of the same subject, split by an art-only hinge. Connect them with a repeating form or gesture. Keep one card title, one cost, and one rules block."],
    ["print-vignette", "Isolated vignette", "Concentrate the whole gesture into an off-center vignette and let the surrounding paper breathe."],
    ["reflection", "Mirror chamber", "A grounded main figure and one deliberately framed reflection, readable as two views of one scene.", "Anchor the subject in one plane and reflect just its key shapes in available glass, water, or polished material. Keep the reflection darker and readable as the same object or scene."],
  ],
  frame: [
    ["carved-metal", "Carved antique metal", "Narrow aged carved metal, arch details in corners and a modest highlight on upper ledges."],
    ["inked-rails", "Angular inked rails", "Thin angular ink rails, alternating exposed corners and one muted spot-color accent.", "Use flat angular ink rails with square printed cuts, exposed corners and one muted accent. Keep the rails matte and graphic, without chrome shine or a raised bevel."],
    ["mosaic", "Leaded mosaic", "Thin bronze-and-glass inlays and a small inset geometric accent at each corner."],
    ["floating-frame", "Floating frame", "Two detached slim frame rails separated by clean art gaps, with no forced rectangular picture boundary."],
    ["borderless", "Borderless gallery", "Carry art to trim. Suggest a frame with a few independent corner marks and clear printed-field anchors.", "Run illustration to the cut edge with no outer rails. One or two tiny corner marks are optional; keep type and cost readable using the selected text treatment."],
    ["paper-cut", "Paper-cut bevel", "Shallow layered cut-paper edge, intentional fiber and restrained shadow mostly below each plane."],
    ["constellation", "Constellation corners", "Replace side rails with tiny star-map joins and thin broken curves away from the text."],
    ["obsidian", "Obsidian and silver", "Cut obsidian rails with pale hand-worked silver edges and broad, simple surfaces."],
    ["archival", "Archival folio", "Double hairline folio border, inked registration marks and a weathered finish confined to the card edge."],
    ["copper-inlay", "Copper circuit inlay", "Stamp intermittent copper inlay into slender graphite rails; keep wiring away from printed information."],
  ],
  panel: [
    ["bare-inscription", "Ink on the scene", "Continue the art to trim through the printed region. Stage a quiet tonal area for legible rules, without a card box, plate, or paper overlay."],
    ["side-caption", "Offset editorial caption", "Keep the lower left alive with the illustration and reserve the lower right for a compact caption in open artwork."],
    ["luminous-baseline", "Luminous baseline", "Use quiet moonlit color under a lower edge caption. Let the image continue through the type with a restrained small separator rather than a traditional framed panel."],
    ["ivory", "Opaque ivory panel", "Use an opaque warm ivory rules panel with simple dark type and a short, quiet margin.", "Place rules on opaque even ivory paper with dark ink; no shapes should show through. Leave a comfortable trim margin and preserve the printed rules hierarchy."],
    ["smoked-glass", "Smoked glass", "Use a smoked translucent rules panel. Carry a faint silhouette through at steady opacity; keep the rules crisp.", "Use dark smoked glass with light rules ink. In a transparent frame PNG its panel interior should have uniform partial alpha, about 80% opacity. Keep a quiet trace of artwork visible all the way across; no individual text strips."],
    ["frosted-glass", "Frosted glass", "Use pale frosted glass across the entire rules area, with the artwork recognizable but evenly muted behind it.", "Use pale frosted glass with dark rules ink. In a transparent frame PNG use uniform partial alpha, about 85% opacity, within the panel. Keep a subdued trace of underlying artwork across it and frost only the perimeter."],
    ["vellum", "Folded vellum", "Set the rules on pale vellum with one restrained paper fold outside the text and soft visible grain."],
    ["negative-space", "Negative-space rules", "Use a calm area of the picture itself as the rules ground, with a narrow local matte if contrast requires it.", "Use one intentionally quiet region of the picture as the reading ground. Add a thin matte only if required for reliable contrast; never place rules across a busy edge or bright effect."],
    ["stone-caption", "Stone caption block", "Use flat dark slate with fine etched edges and light rules text; keep the material itself quiet.", "Use an opaque dark slate inset with light text and a narrow bevel. Etch at the border only; keep the space behind each letter smooth and dark."],
    ["split-caption", "Split caption", "Reserve a small distinct type-line strip above a continuous rules surface, with straightforward reading order."],
    ["spot-varnish", "Spot-varnish panel", "Keep the panel visually open with a thin gloss edge and a uniform muted field directly under text."],
  ],
  lettering: [
    ["engraved", "Engraved title", "Use a slender engraved serif title with one crisp edge highlight. Keep body text dark and conventionally readable.", "Engrave only the title with one fine edge highlight. Keep letter interiors solid. Rules ink contrasts with the chosen rules surface, including light ink on a dark panel."],
    ["humanist", "Humanist lettering", "Use robust humanist serif title and body, separated by weight and size with generous counter shapes."],
    ["blackletter-initial", "Blackletter initial", "Use one illustrated initial and restrained Roman capitals afterward; use open serif forms for rules."],
    ["monoline", "Technical monoline", "Use clean monoline small caps in the heading, with clear mana spacing and an unobtrusive humanist body.", "Use sans-serif monoline small caps for the title, with even strokes and no flared serifs. Set rules in open humanist letters that contrast with the chosen panel. Preserve standard mana glyphs."],
    ["foil-title", "Raised foil title", "Use shallow embossing and a fine specular edge on the title; preserve solid, high-contrast letter interiors."],
    ["wood-type", "Letterpress headline", "Use chunky wood-type heading letters with faint ink texture outside counters; rules remain evenly printed."],
    ["museum", "Museum caption", "Use understated editorial title typography and a clear size hierarchy without decorative separators between rules lines.", "Give the title modest editorial scale with generous headroom for the image. Keep type and rules calm and separate, with open line spacing and no ornamental dividers."],
    ["outlined", "Light title with dark keyline", "Use clean white title and subtitle with a hairline charcoal keyline and no displaced drop shadow."],
  ],
  overlap: [
    ["sword-weave", "Continuous edge across the frame", "Weave a continuous rigid edge in front of and behind the frame. Keep the printed fields clear.", "Use an existing single-ended blade with one hilt and one continuous edge. Keep the lit face and shaded bevel continuous across rails and edges within the background. Blend reflections along the metal without picking up an abrupt change in the surface behind it. With no visible blade or rail, use an existing contour and the trim. Follow the chosen depth and placement without inventing a weapon or rail."],
    ["ember-depth", "Embers with depth", "Keep the broad glow behind the subject. Let a few crisp embers cross a side rail and disappear behind the rules panel.", "Start embers at heat already present in the scene. Separate soft distant glow from a few sharply focused sparks near the border; fade stray sparks before lettering."],
    ["luminous-beam", "Luminous beam", "Start one textured light beam at a visible source, widen it toward trim and carry its spill consistently across the border.", "Use one beam with a visible origin and an unbroken axis. Carry the same core, width progression, and spill along its path. End the beam deliberately and omit detached lookalike rays."],
    ["cloak", "Cloak over the edge", "Let the silhouette of a continuous cloth fold cross the side frame; preserve anatomy and make the seam invisible.", "Follow an existing fabric fold or analogous form. Keep its attachment and taper visible at the selected depth. Preserve the silhouette and omit new cloth on a subject that has none."],
    ["weather", "Weather across trim", "Use one consistent angle and depth for mist, rain or snow inside and outside the frame, with quiet text zones.", "Align precipitation or mist to one wind direction. Change sharpness and size with depth while preserving color at both sides of the rail. Keep art visible underneath and all lettering zones quiet."],
    ["suspended-debris", "Suspended fragments", "Stage sparse debris in foreground and distance; one fragment crosses a rail while the subject remains entirely readable."],
    ["botanical", "Botanical overgrowth", "Follow a single vine as it threads behind and in front of the frame, continuing each stem naturally across the seams."],
    ["glass-break", "Glass break", "Break one frame corner outward with a few matching transparent shards and a visible, continuous break origin.", "Break one eligible glass or brittle corner with shards sharing a visible point and matching material. With an intact metal or rail-free frame, allow a reflection to fracture along artwork trim instead."],
    ["wave", "Water across the margin", "Carry continuous curved water across two boundaries; use the same reflection color and scale on both sides."],
    ["light-ribbons", "Interwoven light ribbons", "Use two coherent ribbons in distinct depth planes, with a visible point of origin and no overlaps on text.", "Follow one continuous ribbon from its visible source, keeping the core and spill color consistent. Use the chosen depth for occlusion. Keep the trail away from lettering and omit detached fragments."],
    ["rim-light", "Rim light", "Trace the silhouette with thin reflected light from a defined source. Keep the face and printed fields clear."],
    ["prism-echo", "Prismatic refraction", "Bend one existing ray through glass, smoke, or metal. Keep the core continuous and split only the spill."],
    ["paper-petals", "Drifting petals", "Scatter a few petals at three depths with matching wind direction and density."],
    ["cast-shadow", "Cast shadow", "Let one well-defined object cast a directional shadow onto the nearest material. Follow the existing light angle."],
    ["soft-fog", "Low fog", "Keep a low pocket of layered fog settled into the scene's real depth. Preserve a clear silhouette and uninterrupted type."],
  ],
  palette: [
    ["champagne-noir", "Champagne and charcoal", "Use charcoal, antique champagne and restrained warm silver, with strong luminance separation."],
    ["teal-persimmon", "Teal and persimmon", "Use muted teal with a small bright persimmon accent, neutral paper and navy shadow."],
    ["plum-cyan", "Ink plum and ion blue", "Use deepest plum, midnight blue, cyan highlights and clean silver as the lightest value."],
    ["oxidized", "Copper patina", "Use oxidized copper, dull turquoise and a narrow band of warm oxide highlights."],
    ["winter", "Cold winter dawn", "Use ice blue, pale lavender and iron grey, separated by the warm off-white of readable text surfaces.", "Key the illustration and structural accents to ice blue, pale lavender and iron gray. Keep warm off-white only as a small optional accent. Preserve the rules surface and its ink contrast."],
    ["bone-iron", "Bone and black iron", "Use bone, near-black iron and a small muted vermilion focal accent."],
    ["sunset", "Violet hour", "Use dusk violet and deep indigo beneath a narrow amber horizon, with restrained saturated accents."],
    ["lichen", "Lichen and pearl", "Use olive, slate, pearl and a touch of gold in the illustration without spilling color into rules text.", "Use olive, slate, pearl and a small gold accent for the picture and frame highlights. Keep standard mana colors independent and honor the chosen panel and ink treatment."],
  ],
  lighting: [
    ["raking-sun", "Raking sunlight", "Cast thin, long shadows across one plane. Keep a warm rim and cool ambient fill."],
    ["candle-ring", "Candlelit stage", "Use one warm close light with a steep falloff and legible soft shadows."],
    ["backlit-veil", "Backlit veil", "Hold the subject in a clear dark shape and skirt the edges with diffused light."],
    ["paper-light", "Overcast paper", "Use a broad skylight, low contrast bounce and shallow matte shadows."],
    ["lunar-blue", "Lunar edge", "Place one cool edge light opposite exceptionally quiet mids. Keep the dark shape legible."],
    ["split-gel", "Split-color lighting", "Pick two directional lights with a distinct warm/cool boundary and a neutral middle."],
  ],
  surface: [
    ["uncoated-stock", "Uncoated paper", "Keep the ink matte with gentle visible paper tooth on large shapes only."],
    ["crackle-glaze", "Crackle glaze", "Use fine glazed crackle on colored surfaces with a subdued directional shine."],
    ["pencil-tooth", "Pencil tooth", "Use broken pencil pressure and exposed grain along shadow edges."],
    ["pressed-fiber", "Pressed fiber", "Show cleanly cut paper cross-sections and soft separation between stacked planes."],
    ["enameled", "Fired enamel", "Hold simple reflective facets with concentrated highlights at the enamel edges."],
    ["screen-grain", "Screened grain", "Use deliberate spot-ink dots and calm uniform fill across the major silhouettes."],
  ],
} satisfies Record<ArtworkTemplateGroup, readonly TemplateEntry[]>;

export const specialtyArtworkIngredients = new Set(artworkDesignIngredients.map(ingredient => ingredient.id));
export const artworkTemplates = [
  ...artworkTemplateGroups.flatMap(([group]) => catalog[group].map(([id, title, description, direction]) =>
    ({ id, title, description, direction: direction ?? description, group }))),
  ...artworkDesignIngredients,
];

export const effectDepths = { behind: "Behind the frame", front: "Over the frame", weave: "Weave through the frame" } as const;
export const effectStrengths = { subtle: "Subtle", balanced: "Balanced", bold: "Bold" } as const;
export const effectEdges = { auto: "Automatic", left: "Left rail", right: "Right rail", top: "Top edge", bottom: "Bottom edge" } as const;
export const blendTargets = { background: "Background", subject: "Focal subject", texture: "Print texture" } as const;
export type ArtworkEffect = { id: string; depth: keyof typeof effectDepths; strength: keyof typeof effectStrengths; edge: keyof typeof effectEdges };
export type ArtworkBlend = { id: string; target: keyof typeof blendTargets };
export const maxArtworkEffects = 3;

export const artworkCreativeDistances = [
  { id: "restyle", label: "Restyle", detail: "Keep the source scene and repaint it in the recipe’s style." },
  { id: "recompose", label: "Recompose", detail: "Use the source for identity and change the angle, pose, and staging." },
  { id: "new-scene", label: "New scene", detail: "Invent a different scene. A chosen reference supplies subject cues only." },
  { id: "interpretive", label: "Interpretive", detail: "Use a visual metaphor while retaining a connection to the card." },
] as const;
export type ArtworkCreativeDistance = typeof artworkCreativeDistances[number]["id"];

export type RecipeIngredient = { id: string; name: string; category: ArtworkTemplateGroup; direction: string };
export type ArtworkRecipe = {
  ingredients?: RecipeIngredient[];
  choices: Partial<Record<ArtworkTemplateGroup, string>>;
  override: string;
  creativeDistance?: ArtworkCreativeDistance;
  deckStyle?: string;
  blend?: ArtworkBlend;
  effects?: ArtworkEffect[];
};

export function artworkUsesIntegratedLettering(recipe: ArtworkRecipe): boolean {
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
  if (recipe.deckStyle) result.unshift("Deck style: " + recipe.deckStyle);
  if (recipe.creativeDistance) {
    const distance = artworkCreativeDistances.find(option => option.id === recipe.creativeDistance);
    if (distance) result.push("Creative distance: " + (persistIds ? distance.id : distance.label));
  }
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
  return { choices, override, ...(distance ? { creativeDistance: distance.id } : {}), ...(deckStyle ? { deckStyle } : {}),
    ...(effects.length ? { effects } : {}), ...(blend ? { blend } : {}), ...(ingredients.length ? { ingredients } : {}) };
}

export function artworkBriefBase(brief: string) {
  return brief.split(recipeHeading, 1)[0].trim();
}

export function combineArtworkBrief(brief: string, recipe: ArtworkRecipe) {
  const base = artworkBriefBase(brief);
  const directions = recipeDirections(recipe, true);
  return directions.length ? [base, "Template recipe:\n" + directions.join("\n")].filter(Boolean).join("\n\n") : base;
}
export const artworkStartingRecipes = [
  { title: "Character overframe", family: "Overframe", choices: { medium: "ink-and-ember", composition: "duel", frame: "floating-frame",
    panel: "ivory", lettering: "engraved", overlap: "sword-weave", palette: "champagne-noir", lighting: "backlit-veil", surface: "uncoated-stock" } },
  { title: "Borderless landscape", family: "Painted scenes", choices: { medium: "watercolor", composition: "panorama", frame: "borderless",
    panel: "negative-space", lettering: "museum", overlap: "weather", palette: "lichen", lighting: "paper-light", surface: "uncoated-stock" } },
  { title: "Spell in two inks", family: "Printmaking", choices: { medium: "lithograph", composition: "print-vignette", frame: "inked-rails",
    panel: "smoked-glass", lettering: "monoline", overlap: "luminous-beam", palette: "plum-cyan", lighting: "split-gel", surface: "screen-grain" } },
] as const satisfies readonly { title: string; family: string; choices: ArtworkRecipe["choices"] }[];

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
