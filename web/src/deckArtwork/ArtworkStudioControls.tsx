import type { RefObject } from "react";
import { themeWithinLimit } from "../ArtworkDirectionEditor";
import { ArtworkRecipeShelf, type useArtworkRecipeLibrary } from "../ArtworkRecipeShelf";
import { ArtworkTemplateLab } from "../ArtworkTemplateLab";
import { readIllustration } from "../artworkUploadImage";
import { artworkBriefBase, artworkUsesIntegratedLettering, readArtworkRecipe, type ArtworkRecipe, type RecipeIngredient } from "../artworkTemplates";
import { selectedImage, type ArtworkCard, type ArtworkKind, type ArtworkWorkspace } from "../deckArtworkWorkspace";
import type { ArtworkInput, Preview } from "./model.ts";

type RecipeLibrary = ReturnType<typeof useArtworkRecipeLibrary>;
type ArtworkCounts = {
  all: number;
  creatures: number;
  lands: number;
  spells: number;
  artifacts: number;
  enchantments: number;
  tokens: number;
};

export function ArtworkStudioControls({
  path,
  data,
  card,
  oracle,
  face,
  faceKey,
  selected,
  busy,
  displayName,
  setNameDrafts,
  flavorDrafts,
  setFlavorDrafts,
  setPrompt,
  prompt,
  preparePrompt,
  input,
  kind,
  setKind,
  setPreview,
  overartImport,
  overartSource,
  setOverartSource,
  yugiohArtwork,
  setYugiohArtwork,
  yugiohArtworkId,
  recipe,
  setRecipe,
  recipeBrief,
  cardDirection,
  generationDirection,
  reference,
  subject,
  setSubject,
  setTheme,
  useStudioRecipe,
  useIngredient,
  library,
  templateLab,
  setTypographyVersion,
  canImportCompleteCard,
  formatCanGenerate,
  generationAvailable,
  printingReferenceAvailable,
  codexProvider,
  manualArtReview,
  canLayer,
  layered,
  setLayered,
  layeredGeneration,
  layerSteps,
  generating,
  generate,
  baseUseReference,
  setBaseUseReference,
  baseGenerationInput,
  baseReadReference,
  previewCandidateApproved,
  previewCandidateId,
  counts,
  fileInput,
  file,
  setFile,
  fitImportToTrim,
  setFitImportToTrim,
  importFile,
  hasSelectedArt,
  show,
  run,
  write,
}: {
  path: string;
  data: ArtworkWorkspace;
  card: ArtworkCard | undefined;
  oracle: string;
  face: number;
  faceKey: string;
  selected: ArtworkWorkspace["revisions"][number] | undefined;
  busy: boolean;
  displayName: string;
  setNameDrafts: (updater: (current: Record<string, string>) => Record<string, string>) => void;
  flavorDrafts: Record<string, string>;
  setFlavorDrafts: (updater: (current: Record<string, string>) => Record<string, string>) => void;
  setPrompt: (value: string) => void;
  prompt: string;
  preparePrompt: () => void;
  input: ArtworkInput;
  kind: ArtworkKind;
  setKind: (value: ArtworkInput) => void;
  setPreview: (value: Preview | undefined) => void;
  overartImport: boolean;
  overartSource: "printing" | "cropped";
  setOverartSource: (value: "printing" | "cropped") => void;
  yugiohArtwork: string;
  setYugiohArtwork: (value: string) => void;
  yugiohArtworkId: string | undefined;
  recipe: ArtworkRecipe;
  setRecipe: (value: ArtworkRecipe) => void;
  recipeBrief: string;
  cardDirection: string;
  generationDirection: string;
  reference: string;
  subject: string;
  setSubject: (value: string) => void;
  setTheme: (value: string) => void;
  useStudioRecipe: (value: ArtworkRecipe) => void;
  useIngredient: (ingredient: RecipeIngredient) => void;
  library: RecipeLibrary;
  templateLab: RefObject<HTMLElement | null>;
  setTypographyVersion: (updater: (value: number) => number) => void;
  canImportCompleteCard: boolean;
  formatCanGenerate: boolean | undefined;
  generationAvailable: boolean | undefined;
  printingReferenceAvailable: boolean;
  codexProvider: boolean;
  manualArtReview: boolean;
  canLayer: boolean;
  layered: boolean;
  setLayered: (value: boolean) => void;
  layeredGeneration: boolean;
  layerSteps: number;
  generating: ArtworkKind | "feedback" | "overart_blank" | undefined;
  generate: (suffix: string, body: object, pendingCandidate?: string, isFeedback?: boolean) => void;
  baseUseReference: boolean;
  setBaseUseReference: (value: boolean) => void;
  baseGenerationInput: object;
  baseReadReference: (() => Promise<string>) | undefined;
  previewCandidateApproved: boolean;
  previewCandidateId: string | undefined;
  counts: ArtworkCounts;
  fileInput: RefObject<HTMLInputElement | null>;
  file: File | undefined;
  setFile: (file: File | undefined) => void;
  fitImportToTrim: boolean;
  setFitImportToTrim: (value: boolean) => void;
  importFile: () => void;
  hasSelectedArt: boolean | undefined;
  show: (suffix: string, candidate?: string, selectedRevision?: string) => void;
  run: (operation: () => Promise<unknown>, refresh?: boolean) => Promise<void>;
  write: <T>(suffix: string, method: string, body: object) => Promise<T>;
}) {
  return <>
    <label>Alternate display name (optional)
      <input value={displayName} maxLength={80} disabled={busy} onChange={(event) => {
        const value = event.target.value;
        setNameDrafts((current) => ({ ...current, [faceKey]: value })); setPrompt("");
      }} />
    </label>
    {kind === "full_card" && <label>Flavor text (optional)
      <input value={flavorDrafts[faceKey] ?? ""} maxLength={160} disabled={busy}
        onChange={(event) => {
          const value = event.currentTarget.value;
          setFlavorDrafts((current) => ({ ...current, [faceKey]: value }));
        }} placeholder="A line of lore, printed separately from the rules." />
    </label>}
    {!overartImport && <ArtworkTemplateLab onCreator={(template) => {
      setTheme(artworkBriefBase(template.brief));
      useStudioRecipe(readArtworkRecipe(template.brief));
    }} typographyDeck={{ path, revision: data.deck_revision, onSaved: () => setTypographyVersion((v) => v + 1) }} recipe={recipe} disabled={busy} sectionRef={templateLab} savedIngredients={library.data.ingredients}
      saveIngredient={library.saveIngredient} onApplyIngredient={useIngredient} canSave={cardDirection !== data.theme && themeWithinLimit(cardDirection, reference)} onChange={(value) => {
      setRecipe(value);
      setPrompt("");
    }} onSelectPreset={(value) => {
      useStudioRecipe(value);
      if (kind === "illustration" && (canImportCompleteCard || artworkUsesIntegratedLettering(value))) setKind("full_card");
    }} onSaveTheme={() => void run(async () => {
      await write("/theme", "PUT", { theme: cardDirection, reference });
      setTheme(cardDirection);
      setPrompt("");
    })} />}
    <div className="deck-artwork-actions studio-primary-actions">
      {!overartImport && formatCanGenerate && generationAvailable && <button type="button"
        disabled={busy || !card || !generationDirection || !themeWithinLimit(generationDirection, reference)}
        onClick={() => generate("/candidates/generate", {
          oracle, face, kind, subject: cardDirection ? subject : "", display_name: displayName.trim() || null,
          ...(kind === "full_card" && flavorDrafts[faceKey]?.trim() ? { flavor_text: flavorDrafts[faceKey].trim() } : {}),
          ...(generationDirection !== data.theme ? { art_direction: generationDirection } : {}),
          ...(layeredGeneration ? { layered: true } : {}),
          ...(kind === "full_card" && printingReferenceAvailable ? baseGenerationInput : {}),
        })}>
        {codexProvider ? "Generate with Codex" : "Generate with API credits"}
      </button>}
    </div>
    {!overartImport && <ArtworkRecipeShelf library={library} brief={recipeBrief} onUse={useStudioRecipe}
      onIngredient={useIngredient} readPng={readIllustration} referencePng={baseReadReference}
      allowAnalysis={Boolean(data.style_analysis_available)}
      allowQueue={Boolean(printingReferenceAvailable && generationAvailable)}
      sample={previewCandidateApproved ? previewCandidateId : undefined} counts={counts} disabled={busy} />}
    {cardDirection && !themeWithinLimit(cardDirection, reference) &&
      <p role="status">Keep the freeform brief to 200 words and the full direction, including templates, to 4,000 characters.</p>}
    <label>Image format
      <select aria-label="Image format" value={input} disabled={busy} onChange={(event) => { setKind(event.target.value as ArtworkInput); setPreview(undefined); }}>
        <option value="illustration">Illustration</option>
        <option value="full_card" disabled={!canImportCompleteCard}>Complete card</option>
        <option value="yugioh_overart" disabled={!data.overart_editing_available}>Yu-Gi-Oh! overart</option>
      </select>
    </label>
    {kind === "illustration" && !overartImport && (recipe.choices.frame || recipe.choices.panel || recipe.choices.lettering || recipe.choices.overlap || recipe.effects?.length) &&
      <p>Illustration mode uses the illustration, composition, and palette templates. Choose Complete card to use the frame, lettering, rules panel, and overart effects.</p>}
    {overartImport && <>
      <p>Choose the exact Yu-Gi-Oh! printing or cropped artwork. Review the extended blank, then add the printed fields for {card?.faces[face] ?? "the selected MTG face"}.</p>
      <label>Yu-Gi-Oh! source format
        <select aria-label="Yu-Gi-Oh! source format" value={overartSource} disabled={busy}
          onChange={(event) => setOverartSource(event.target.value as "printing" | "cropped")}>
          <option value="printing">Standard full-card printing</option>
          <option value="cropped">Cropped illustration</option>
        </select>
      </label>
      {overartSource === "cropped" && <>
        <label>YGOPRODeck artwork ID or crop URL (optional)
          <input maxLength={120} value={yugiohArtwork} disabled={busy}
            onChange={(event) => setYugiohArtwork(event.currentTarget.value)} />
        </label>
        {yugiohArtworkId && <p><a href={"https://images.ygoprodeck.com/images/cards_cropped/" + yugiohArtworkId + ".jpg"}
          target="_blank" rel="noreferrer">Open cropped artwork</a>. Save the image and import the file below.</p>}
      </>}
    </>}
    {kind === "full_card" && <>
      <p>{formatCanGenerate ? "Generate or import a complete card at 63 × 88 mm." : "Import a complete PNG at 63 × 88 mm."}
        {manualArtReview && " This layout uses manual review of the exact rules, symbols, and printed sections."}</p>
      <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={busy || !card} onClick={preparePrompt}>
          Prepare image prompt
        </button>
      </div>
      {prompt && <label>Copy this prompt to your image generator
        <textarea value={prompt} rows={6} readOnly />
      </label>}
    </>}
    {!canImportCompleteCard && <p>Enable local text verification or choose artwork-integrated lettering for manual review.</p>}
    {kind === "illustration" && <p><a href="https://ygoprodeck.com/card-database/?num=24&amp;offset=0"
      target="_blank" rel="noreferrer">Browse the YGOPRODeck card database</a></p>}
    <label>{overartImport ? "Yu-Gi-Oh! source image" : kind === "illustration" ? "Original image" : "Original PNG"}
      <input ref={fileInput} type="file" accept={kind === "illustration" ? "image/png,image/jpeg" : "image/png"} onChange={(event) => setFile(event.target.files?.[0])} />
    </label>
    {kind === "full_card" && <label className="deck-artwork-check">
      <input type="checkbox" checked={fitImportToTrim} disabled={busy}
        onChange={(event) => setFitImportToTrim(event.target.checked)} />
      Fit PNG to 63 × 88 mm with outside margins when needed
    </label>}
    {kind === "full_card" && printingReferenceAvailable && <label className="deck-artwork-check">
      <input type="checkbox" checked={baseUseReference} disabled={busy}
        onChange={(event) => setBaseUseReference(event.target.checked)} />
      Use the base image as a reference
    </label>}
    {canLayer && generationAvailable && <label className="deck-artwork-check">
      <input type="checkbox" checked={layered} disabled={busy} onChange={(event) => setLayered(event.target.checked)} />
      Generate individual layers and a finished draft (three image passes, then lettering)
    </label>}
    {!overartImport && formatCanGenerate && generationAvailable && <label>Art direction
      <textarea value={subject} rows={2} maxLength={400} disabled={busy} onChange={(event) => setSubject(event.target.value)}
        placeholder="Reimagine this card as a night watch duelist in antique brass." />
    </label>}
    {kind === "illustration" && generationAvailable && !codexProvider &&
      <p>Generation sends the saved theme and optional description to the configured artwork provider.</p>}
    {kind === "illustration" && !generationAvailable &&
      <p>{codexProvider ? "This account can import artwork. Codex generation requires access from an administrator."
        : "Import original artwork. A generation provider is unavailable on this server."}</p>}
    {generating && <p role="status">{generating === "overart_blank" ? "Extending the artwork and preparing the blank…" : generating === "feedback" ? "Editing image…" :
      generating === "full_card" ? layeredGeneration ? (`Generating layers and lettering… ${layerSteps} of 4 proofs stored`) : "Generating complete card…" : "Generating illustration…"}</p>}
    <div className="deck-artwork-actions">
      <button type="button" disabled={busy || !card || !file} onClick={importFile}>
        {overartImport ? "Import Yu-Gi-Oh! source" : "Import candidate"}
      </button>
      {hasSelectedArt && selected && <button type="button" className="secondary-button" disabled={busy}
        onClick={() => show(selectedImage(selected.id, oracle, face), undefined, selected.id)}>
        Preview selected artwork
      </button>}
    </div>
  </>;
}
