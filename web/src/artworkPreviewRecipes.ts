import { artworkConceptCollections, artworkConceptDesigns } from "./artworkConceptDesigns.ts";
import { posterArtworkDesigns } from "./artworkPosterDesigns.ts";
import { layoutArtworkDesigns } from "./artworkLayoutDesigns.ts";
import { inscribedArtworkDesigns } from "./artworkInscribedDesigns.ts";
import type { ArtworkEffect, ArtworkRecipe, ArtworkTemplateGroup } from "./artworkTemplates";

export const artworkPreviewCollections = ["Material studies", "Experimental studies"] as const;
export const artworkDesignCollections = [...artworkPreviewCollections, ...artworkConceptCollections, "Inscribed legends", "Special layouts", "Poster editions"] as const;

type IngredientChoice = string | readonly [name: string, direction: string];
export type ArtworkRecipeDesign = {
  id: string;
  name: string;
  card: string;
  caption: string;
  medium: IngredientChoice;
  composition: IngredientChoice;
  frame: IngredientChoice;
  panel: IngredientChoice;
  lettering: IngredientChoice;
  palette: IngredientChoice;
  lighting: IngredientChoice;
  surface: IngredientChoice;
  effect: readonly [name: string, direction: string, depth: ArtworkEffect["depth"],
    strength: ArtworkEffect["strength"], edge: ArtworkEffect["edge"]];
};

const designs: Record<typeof artworkDesignCollections[number], readonly ArtworkRecipeDesign[]> = {
  ...artworkConceptDesigns,
  "Inscribed legends": inscribedArtworkDesigns,
  "Special layouts": layoutArtworkDesigns,
  "Poster editions": posterArtworkDesigns,
  "Material studies": [
  {
    id: "woven-battle-standard", name: "Woven Battle Standard", card: "Thalia, Guardian of Thraben",
    caption: "The figure, hem, and rules share the same weave.",
    medium: ["Jacquard tapestry","Build the subject from actual interlaced warp and weft using broad jacquard color shapes. Keep recognizable features and anatomy in the weave. Let an existing attached fold, leaf, or similar subject detail approach one stitched edge."],
    composition: ["Diagonal standard-bearer","Place the main form on a clear upward diagonal and reserve a horizontal band for the text."],
    frame: ["Stitched selvedge","Use this edge treatment: Stitched selvedge. Keep edge details away from text and preserve safe trim spacing."],
    panel: ["Quiet woven band","Reserve a calm even band in the same woven material. Use solid high-contrast ink over much finer yarn texture."],
    lettering: ["Woven capitals and solid text ink","Use woven capitals and solid text ink for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Oxblood, ecru and midnight indigo","Use oxblood, ecru and midnight indigo in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Raking gallery light","Shape the image with raking gallery light. Preserve the separation of figure and background."],
    surface: ["Fine woven linen","Use fine woven linen where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One cloak fold over the left seam","One cloak fold over the left seam. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","left"],
  },
  {
    id: "cyanotype-expedition-atlas", name: "Cyanotype Expedition Atlas", card: "Flooded Strand",
    caption: "A printed coastline opens into a quiet tidal reading area.",
    medium: ["Cyanotype contact print","Treat the existing subject as a cyanotype contact exposure. Use dense Prussian blue and uneven off-white silhouettes with plausible chemical bloom. Simplify topographic markings in the quiet lower field."],
    composition: ["Oblique estuary map","Use oblique terrain, a visible route, and a still lower area rather than labeling every feature."],
    frame: ["Exposed contact-print edge","Carry art to trim. Exposed contact-print edge. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Cartographic serif and solid rules ink","Use cartographic serif and solid rules ink for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Prussian blue and salt white","Use prussian blue and salt white in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Flat daylight exposure","Shape the image with flat daylight exposure. Preserve the separation of figure and background."],
    surface: ["Silvered salt bloom","Use silvered salt bloom where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One tide contour dissolves at trim","One tide contour dissolves at trim. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","subtle","right"],
  },
  {
    id: "optical-spell-diagram", name: "Optical Spell Diagram", card: "Veyran, Voice of Duality",
    caption: "Twin paths come out of one refracted spell.",
    medium: ["Chalk and transparent optical diagrams","Use thin chalk and polished-glass optical paths over transparent color washes. Anchor lines to the visible phenomenon. Avoid fake diagram labels and keep the lower field quiet."],
    composition: ["One casting origin and two paths","Follow one origin out through two related paths with a quiet bottom reading area."],
    frame: ["Etched instrument corners","Use this edge treatment: Etched instrument corners. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Technical small caps and reading serif","Use technical small caps and reading serif for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Night violet, cyan and vermilion","Use night violet, cyan and vermilion in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Localized prism transmission","Shape the image with localized prism transmission. Preserve the separation of figure and background."],
    surface: ["Matte glass and chalk","Use matte glass and chalk where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A single ray refracts over the right corner","A single ray refracts over the right corner. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","right"],
  },
  {
    id: "practical-miniature", name: "Practical Miniature", card: "Vivi Ornitier",
    caption: "A small built stage with one lit thread over its apron.",
    medium: ["Photographed felt and painted-wood miniature","Show the existing subject as a handcrafted practical miniature. Use tactile felt or painted wood, physically credible miniature lighting and believable set depth."],
    composition: ["Low tabletop stage","Use an eye-level miniature set with one foreground ledge and a separate background plane."],
    frame: ["Scenic proscenium edge","Use this edge treatment: Scenic proscenium edge. Keep edge details away from text and preserve safe trim spacing."],
    panel: ["Shadowed stage apron","Treat the quiet face of the stage as the dark rules surface. Keep wood grain broad and low in contrast."],
    lettering: ["Painted theater title and solid copy","Use painted theater title and solid copy for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Lantern amber and dusty indigo","Use lantern amber and dusty indigo in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Single practical lantern","Shape the image with single practical lantern. Preserve the separation of figure and background."],
    surface: ["Felt fibers and painted wood","Use felt fibers and painted wood where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One luminous thread over the stage lip","One luminous thread over the stage lip. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","subtle","bottom"],
  },
  {
    id: "lacquer-and-mother-of-pearl", name: "Lacquer and Mother-of-Pearl", card: "Shivan Dragon",
    caption: "A shell-inlaid silhouette breaks an incised border.",
    medium: ["Hand-cut nacre marquetry","Construct the existing subject from a few broad hand-cut pieces of mother-of-pearl with selective copper or coral inlay. Keep readable edges and continuous form against dark lacquer."],
    composition: ["Sculpted dragon in one rising coil","Build one sweeping, continuous silhouette with a side opening for the wing, stem, or body to cross."],
    frame: ["Incised lacquer line","Use this edge treatment: Incised lacquer line. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Gold-inlaid title, solid ivory copy","Use gold-inlaid title, solid ivory copy for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Black, copper, coral and nacre","Use black, copper, coral and nacre in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Single soft reflected window","Shape the image with single soft reflected window. Preserve the separation of figure and background."],
    surface: ["Black lacquer and shell sheen","Use black lacquer and shell sheen where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One silver wing overtakes the incised line","One silver wing overtakes the incised line. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","left"],
  },
  {
    id: "celestial-almanac", name: "Celestial Almanac", card: "Thalia, Guardian of Thraben",
    caption: "A comet crosses a ring of an engraved star chart.",
    medium: ["Engraved astronomy plate with painted silhouette","Combine a sparse engraved astronomical plate with a painted silhouette. Keep chart ticks and star fields away from the reserved copy area."],
    composition: ["Knight against a sweeping star chart","Let one large chart arc guide the gaze from the focal silhouette toward clear night sky."],
    frame: ["Open brass chart rings","Use this edge treatment: Open brass chart rings. Keep edge details away from text and preserve safe trim spacing."],
    panel: "side-caption",
    lettering: ["Almanac serif","Use almanac serif for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Prussian navy, tarnished gold and moon white","Use prussian navy, tarnished gold and moon white in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Hard moon rim","Shape the image with hard moon rim. Preserve the separation of figure and background."],
    surface: ["Blue-black engraved ink","Use blue-black engraved ink where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One comet passes in front of a chart ring","One comet passes in front of a chart ring. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","subtle","right"],
  },
  {
    id: "crimson-shadow-play", name: "Crimson Shadow Play", card: "Thalia, Guardian of Thraben",
    caption: "A blade cuts a strong silhouette against amber light.",
    medium: ["Backlit cut-leather shadow silhouettes","Reduce existing forms to strong, cut-leather opaque silhouettes against a simple amber back-projected disc. Keep the subject recognizable and use clean shape edges."],
    composition: ["One broad silhouette against an amber disc","Place one readable silhouette against an amber disc and keep the surrounding stage shadow open."],
    frame: ["Curtain-shaped side cuts","Use this edge treatment: Curtain-shaped side cuts. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Sharp stage-title serifs","Use sharp stage-title serifs for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Vermilion, saffron and pitch black","Use vermilion, saffron and pitch black in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Hard rear projection","Shape the image with hard rear projection. Preserve the separation of figure and background."],
    surface: ["Matte dyed scrim","Use matte dyed scrim where the material is visible. Quiet the texture beneath lettering."],
    effect: ["Sword silhouette interrupts the projected disc","Sword silhouette interrupts the projected disc. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","right"],
  },
  {
    id: "polarized-ice-core", name: "Polarized Ice Core", card: "Counterspell",
    caption: "A caught wave breaks into blue and violet crystal.",
    medium: ["Polarized macro crystal cross-section","Describe the scene through refracting crystalline strata and dark open voids. Concentrate cross-polarized spectra at the focal intersection, with clearer large planes around it."],
    composition: ["A burst arrested in a vertical fracture","Let a focal burst stop at a prominent crystal plane. Leave one dark stratum open for rules."],
    frame: ["Etched specimen edges","Use this edge treatment: Etched specimen edges. Keep edge details away from text and preserve safe trim spacing."],
    panel: "luminous-baseline",
    lettering: ["Laboratory sans title and clear body","Use laboratory sans title and clear body for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Ultraviolet, glacier cyan and midnight black","Use ultraviolet, glacier cyan and midnight black in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Cross-polarized transmission","Shape the image with cross-polarized transmission. Preserve the separation of figure and background."],
    surface: ["Fine crystal planes","Use fine crystal planes where the material is visible. Quiet the texture beneath lettering."],
    effect: ["Stopped spell front intersects a crystal facet","Stopped spell front intersects a crystal facet. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","behind","bold","auto"],
  },
  {
    id: "split-flap-spellboard", name: "Split-Flap Spellboard", card: "Lightning Bolt",
    caption: "Lightning jumps the gaps of analog enamel signage.",
    medium: ["Industrial analog signage and macro metalwork","Build the framing from industrial split-flap enamel, hardware, and printed sign typography. Give the existing subject or action one clear visual lead across the panel joints."],
    composition: ["Stepped diagonal across a bank of flaps","Use a stepped diagonal that follows the hinges and repeats the spacing of the flap modules."],
    frame: ["Segmented enamel brackets","Use this edge treatment: Segmented enamel brackets. Keep edge details away from text and preserve safe trim spacing."],
    panel: ["Recessed mechanical display","Use one matte charcoal inset on the mechanical surface. Solid lettering stays clear of rivets, hinges, and seams."],
    lettering: ["Mechanical flap title, solid rules ink","Use mechanical flap title, solid rules ink for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Safety vermilion, coal and signal amber","Use safety vermilion, coal and signal amber in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Harsh electric arc","Shape the image with harsh electric arc. Preserve the separation of figure and background."],
    surface: ["Baked enamel with restrained wear","Use baked enamel with restrained wear where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One white bolt jumps a row gap","One white bolt jumps a row gap. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","bold","right"],
  },
  {
    id: "kinetic-mobile", name: "Kinetic Mobile", card: "Thalia, Guardian of Thraben",
    caption: "A counterweighted figure and its shadows share a gallery wall.",
    medium: ["Painted sheet-metal kinetic sculpture","Reimagine existing forms as a balanced hanging structure with colored sheet-metal shapes and thin suspension wires. Keep characteristic silhouette features and use generous spatial gaps."],
    composition: ["Counterweighted asymmetric assembly","Counterbalance solid shapes asymmetrically and open a clean gap below or beside the main form."],
    frame: ["Open hanging structure","Carry art to trim. Open hanging structure. Keep edge details away from text and preserve safe trim spacing."],
    panel: "side-caption",
    lettering: ["Modernist exhibition typography","Use modernist exhibition typography for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Ultramarine, ochre, brick and warm white","Use ultramarine, ochre, brick and warm white in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Soft gallery side light","Shape the image with soft gallery side light. Preserve the separation of figure and background."],
    surface: ["Satin enamel and fine wire","Use satin enamel and fine wire where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A sword-shaped rod crosses the enclosure line","A sword-shaped rod crosses the enclosure line. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","subtle","right"],
  },
  ],
  "Experimental studies": [
  {
    id: "neon-glass-ritual", name: "Neon Glass Ritual", card: "Veyran, Voice of Duality",
    caption: "Twin neon circuits trace a caster from one gesture.",
    medium: ["Hand-bent luminous glass tubing","Use believable hand-bent glass tubes with dark mounts, clean color circuits, and restrained bloom. Follow recognizable outlines or a visible magical source."],
    composition: ["Two currents around one operator","Organize two circuits around the same focal gesture, with an open area at the bottom."],
    frame: ["Porcelain tube standoffs","Use this edge treatment: Porcelain tube standoffs. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Neon sign heading and solid print rules","Use neon sign heading and solid print rules for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Apricot, electric cyan and soot","Use apricot, electric cyan and soot in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Self-emissive neon spill","Shape the image with self-emissive neon spill. Preserve the separation of figure and background."],
    surface: ["Smoked mirror glass","Use smoked mirror glass where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A continuous glass loop passes over two standoffs","A continuous glass loop passes over two standoffs. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","weave","balanced","auto"],
  },
  {
    id: "salt-flat-discharge", name: "Salt Flat Discharge", card: "Lightning Bolt",
    caption: "A strike fans through an open desert photograph.",
    medium: ["Aerial long-exposure storm photography","Use large-format aerial photographic realism, cracked mineral ground and a bright point of local discharge. Separate the ground, atmosphere, and text field by their value."],
    composition: ["Forked strike over a vast salt plane","Use an immense unbroken ground plane and one focal electrical strike, viewed from a shallow aerial angle."],
    frame: ["Borderless horizon","Carry art to trim. Borderless horizon. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Condensed field typography","Use condensed field typography for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Sodium gold, bruised mauve and salt gray","Use sodium gold, bruised mauve and salt gray in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["One electrical flash and afterglow","Shape the image with one electrical flash and afterglow. Preserve the separation of figure and background."],
    surface: ["Cracked dry mineral crust","Use cracked dry mineral crust where the material is visible. Quiet the texture beneath lettering."],
    effect: ["Ground current spills to trim","Ground current spills to trim. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","bold","right"],
  },
  {
    id: "tidal-glass-cutaway", name: "Tidal Glass Cutaway", card: "Flooded Strand",
    caption: "A coastal scene continues below the surface through glass.",
    medium: ["Clear resin terrain specimen","Present the existing scene as a transparent terrain cutaway. Preserve a readable land or object surface, correlated layers beneath it, and a smooth dark reading field."],
    composition: ["Shoreline above an underwater cutaway","Show the upper surface and its cutaway as one connected environment. Align terrain layers across the glass."],
    frame: ["Thin specimen glass edges","Use this edge treatment: Thin specimen glass edges. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Exhibition label serif","Use exhibition label serif for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Sea green, shell white and deep indigo","Use sea green, shell white and deep indigo in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Refracted daylight","Shape the image with refracted daylight. Preserve the separation of figure and background."],
    surface: ["Clear resin with fine suspended sand","Use clear resin with fine suspended sand where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One surf crest crosses the glass lip","One surf crest crosses the glass lip. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","top"],
  },
  {
    id: "obsidian-radiograph", name: "Obsidian Radiograph", card: "Shivan Dragon",
    caption: "Bone structure and an ember appear in a dark exposure.",
    medium: ["Skeletal radiograph with translucent anatomy","Reveal internal structure as if exposed on radiographic film. Use a unified skeleton or material structure appropriate to the subject, soft transmission and generous black volume."],
    composition: ["Diagonal wing and articulated spine","Run the main bone or internal structure diagonally and keep articulated anatomy readable."],
    frame: ["Exposed film rebate","Use this edge treatment: Exposed film rebate. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Radiography block typography","Use radiography block typography for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Carbon, bone white and trace ember","Use carbon, bone white and trace ember in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Backlit radiographic exposure","Shape the image with backlit radiographic exposure. Preserve the separation of figure and background."],
    surface: ["Silver gelatin film grain","Use silver gelatin film grain where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A soft trace of fire travels along the throat","A soft trace of fire travels along the throat. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","behind","subtle","auto"],
  },
  {
    id: "gold-tessera-procession", name: "Gold Tessera Procession", card: "Thalia, Guardian of Thraben",
    caption: "Gold tile and mineral stone read as distinct surfaces.",
    medium: ["Hand-set Byzantine mineral mosaic","Build recognizable forms from actual opaque stone cubes, uneven gold tesserae, and tight mineral joints. Use broad areas of lapis and red stone with a few reflected edges."],
    composition: ["Iconic front-facing guardian in procession","Give the subject a frontal, icon-like arrangement with deliberate room around its outline."],
    frame: ["Broken tessera borders","Use this edge treatment: Broken tessera borders. Keep edge details away from text and preserve safe trim spacing."],
    panel: ["Even lapis reading course","Use calm dark lapis stone directly behind the text. Keep tilt, shine, and large tessera joints outside the reading area."],
    lettering: ["Solid ink over finely set stone","Use solid ink over finely set stone for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Ancient gold, oxblood and lapis","Use ancient gold, oxblood and lapis in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Directional candle reflection","Shape the image with directional candle reflection. Preserve the separation of figure and background."],
    surface: ["Uneven mineral stones and gold leaf","Use uneven mineral stones and gold leaf where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A circular halo slips beyond a broken corner","A circular halo slips beyond a broken corner. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","balanced","top"],
  },
  {
    id: "blind-emboss-sentinel", name: "Blind Emboss Sentinel", card: "Thalia, Guardian of Thraben",
    caption: "Raking light draws a figure pressed into cotton stock.",
    medium: ["Blind embossed cotton stock","Use a raised silhouette pressed directly into heavy cotton. Model a small number of relief depths with low side-light and fine paper tooth."],
    composition: ["Sculptural silhouette and long shadow","Let a shallow shadow carry the silhouette diagonally across empty paper."],
    frame: ["Two shallow pressed corner guides","Carry art to trim. Two shallow pressed corner guides. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Unornamented deboss title and charcoal rules","Use unornamented deboss title and charcoal rules for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Warm cotton, pearl shade and graphite","Use warm cotton, pearl shade and graphite in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Very low raking side light","Shape the image with very low raking side light. Preserve the separation of figure and background."],
    surface: ["Heavy uncoated cotton fiber","Use heavy uncoated cotton fiber where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One embossed blade escapes a pressed guide","One embossed blade escapes a pressed guide. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","front","subtle","right"],
  },
  {
    id: "infrared-familiar", name: "Infrared Familiar", card: "Vivi Ornitier",
    caption: "Emitted heat does the work of lighting and color.",
    medium: ["False-color thermal photography","Use false-color heat mapping with warm areas anchored to believable warm sources. Keep a distinct subject silhouette against colder dark zones."],
    composition: ["Heat falls off from the staff and eyes","Build heat contours around one visible source. Keep the main silhouette distinct from the heat plume."],
    frame: ["Open thermal crop","Use this edge treatment: Open thermal crop. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Instrument header and solid body lettering","Use instrument header and solid body lettering for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Hot lemon, coral and very dark violet","Use hot lemon, coral and very dark violet in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Emitted heat contours","Shape the image with emitted heat contours. Preserve the separation of figure and background."],
    surface: ["Subtle thermal sensor bloom","Use subtle thermal sensor bloom where the material is visible. Quiet the texture beneath lettering."],
    effect: ["A rising heat plume clears the top visual boundary","A rising heat plume clears the top visual boundary. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","behind","balanced","top"],
  },
  {
    id: "clockwork-zoetrope", name: "Clockwork Zoetrope", card: "Vivi Ornitier",
    caption: "Three painted frames share a single arc of flame.",
    medium: ["Hand-painted animation strips and enamel mechanics","Use a hand-painted image strip wrapped around an open mechanical drum. Depict distinct stages of an existing action with an unmistakably larger main phase."],
    composition: ["Three poses along a curved film band","Place a dominant pose between two small related phases on a single curved band."],
    frame: ["Open geared film drum","Use this edge treatment: Open geared film drum. Keep edge details away from text and preserve safe trim spacing."],
    panel: ["Flat enamel drum skirt","Use the smooth skirt under the drum as a solid deep enamel reading surface. Keep reflections away from rules."],
    lettering: ["Demonstration placard lettering","Use demonstration placard lettering for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Persimmon, cobalt and warm brass","Use persimmon, cobalt and warm brass in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Stroboscopic cream side-light","Shape the image with stroboscopic cream side-light. Preserve the separation of figure and background."],
    surface: ["Painted celluloid and wheel enamel","Use painted celluloid and wheel enamel where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One flame arc connects successive frames","One flame arc connects successive frames. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","weave","balanced","right"],
  },
  {
    id: "ink-front-arrest", name: "Ink Front Arrest", card: "Counterspell",
    caption: "A translucent barrier arrests a branching ink front.",
    medium: ["Macro ink diffusion in clear gel","Build the main shape from carbon and magenta ink diffusing in a milk-white gel. Show a continuous pigment front where it meets any existing barrier."],
    composition: ["An ink cloud stops at a deliberate plane","Make one clear directional pigment front. Leave a large white field on the other side."],
    frame: ["Invisible gallery trim","Carry art to trim. Invisible gallery trim. Keep edge details away from text and preserve safe trim spacing."],
    panel: "negative-space",
    lettering: ["Spare editorial typography","Use spare editorial typography for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["Carbon, magenta and milk white","Use carbon, magenta and milk white in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Transmitted softbox","Shape the image with transmitted softbox. Preserve the separation of figure and background."],
    surface: ["Translucent gel and fine pigment filaments","Use translucent gel and fine pigment filaments where the material is visible. Quiet the texture beneath lettering."],
    effect: ["Only the thinnest pigment wisps pass the barrier","Only the thinnest pigment wisps pass the barrier. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","behind","balanced","auto"],
  },
  {
    id: "phosphor-lockout", name: "Phosphor Lockout", card: "Counterspell",
    caption: "A vector trace extinguishes against a closed gate.",
    medium: ["Green phosphor vector display","Use green phosphor vector strokes with realistic beam falloff and deep black space. Depict the subject using a few related geometric traces instead of invented readouts."],
    composition: ["Vector wave hits a closed gate","Let one readable wave hit a closed gate and lead into a broad dark reading area."],
    frame: ["Faint CRT glass rolloff","Use this edge treatment: Faint CRT glass rolloff. Keep edge details away from text and preserve safe trim spacing."],
    panel: "bare-inscription",
    lettering: ["Monospaced phosphor title and steady body","Use monospaced phosphor title and steady body for the visual hierarchy. Keep the body solid and readable, and preserve standard mana glyphs."],
    palette: ["P31 green, pale chartreuse and near black","Use p31 green, pale chartreuse and near black in the illustration and ornament. Keep mana and rules contrast independent."],
    lighting: ["Localized CRT emission","Shape the image with localized crt emission. Preserve the separation of figure and background."],
    surface: ["Fine scanlines confined to active beams","Use fine scanlines confined to active beams where the material is visible. Quiet the texture beneath lettering."],
    effect: ["One green trace extinguishes on the gate","One green trace extinguishes on the gate. Follow an existing contour, subject, or effect source. Carry consistent color and form through any crossing.","behind","balanced","auto"],
  },
  ],
};

const groups = ["medium", "composition", "frame", "panel", "lettering", "palette", "lighting", "surface"] as const;
const ingredientId = (design: ArtworkRecipeDesign, group: ArtworkTemplateGroup) => design.id + "-" + group;

export const artworkDesignRecipes = artworkDesignCollections.flatMap(family => designs[family].map(design => {
  const choices: ArtworkRecipe["choices"] = {};
  const ingredients = groups.flatMap(group => {
    const ingredient = design[group];
    if (typeof ingredient === "string") {
      choices[group] = ingredient;
      return [];
    }
    const [title, direction] = ingredient;
    const id = ingredientId(design, group);
    choices[group] = id;
    return [{ id, group, title, description: direction, direction }];
  });
  const [title, direction, depth, strength, edge] = design.effect;
  const id = ingredientId(design, "overlap");
  const recipe: ArtworkRecipe = { choices, effects: [{ id, depth, strength, edge }], override: "" };
  return { id: design.id, name: design.name, card: design.card, caption: design.caption,
    family, recipe, ingredients: [...ingredients, { id, group: "overlap" as const, title, description: direction, direction }] };
}));

export const artworkDesignIngredients = artworkDesignRecipes.flatMap(preset => preset.ingredients);
