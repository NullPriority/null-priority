import type { RefObject } from "react";
import { ArtworkCardFace, type ArtworkFace } from "../ArtworkCardFace";
import { ArtworkSourceImage } from "../ArtworkBaseSource";
import { ArtworkBeforeImage, ArtworkDraftAdjustments, type StudioAdjustment } from "../ArtworkDraftAdjustments";
import { ArtworkEdgeInspector } from "../ArtworkEdgeInspector";
import { TypographyResult } from "../DeckTypography";
import { LayeredCardEditor } from "../LayeredCardEditor";
import { SubtitleUnderlayEditor } from "../SubtitleUnderlayEditor";
import { DEFAULT_ARTWORK_CROP, type ArtworkCrop, type ArtworkFrameSpec } from "../artwork-frame";
import type { LetteringProofRows } from "../cardLettering";
import type { ArtworkWorkspace } from "../deckArtworkWorkspace";
import { downloadPrintPortrait } from "../printPortrait";
import { CanonicalPortraitFields, OriginalCardPrinting } from "./CanonicalPortrait";
import type { ArtworkEdit, Preview } from "./model.ts";

type CandidateRow = ArtworkWorkspace["candidates"][number];

export function DeckArtworkPreview({
  path,
  data,
  preview,
  previewFace,
  previewFrame,
  frameCandidate,
  previewCandidate,
  candidates,
  oracle,
  face,
  busy,
  previewLoaded,
  setPreviewLoaded,
  setError,
  codexProvider,
  fullPreview,
  overartBlank,
  overartBleed,
  overartSourcePreview,
  overartSource,
  setOverartSource,
  overartDirection,
  setOverartDirection,
  hasStudioBefore,
  compareToOriginal,
  setComparisonChoice,
  guidedBefore,
  comparison,
  comparisonTarget,
  hasExplicitBase,
  baseImage,
  baseLabel,
  setPreviewRules,
  edit,
  originalCrop,
  setPlacement,
  placementChanged,
  savePlacement,
  editTitle,
  setFeedbackTitle,
  validOverframeRow,
  overframeRowPercent,
  overframeRow,
  setOverframeRow,
  editOverframe,
  setEditOverframe,
  feedback,
  setFeedback,
  canEditCompleteCard,
  cardDirection,
  reference,
  themeWithinLimit,
  editArtwork,
  onEditRecipe,
  reviewOverartComposite,
  run,
  expectedManaSymbols,
  expectedRulesSymbols,
  manaSymbols,
  setManaSymbols,
  rulesSymbols,
  setRulesSymbols,
  glyphsConfirmed,
  setGlyphsConfirmed,
  textWarningAccepted,
  setTextWarningAccepted,
  legibilityConfirmed,
  setLegibilityConfirmed,
  showingSample,
  hasSampleEdit,
  isEditedCandidate,
  presentationReviewed,
  approveSample,
  replaceInBatch,
  replaceSelected,
  useEditedIllustration,
}: {
  path: string;
  data: ArtworkWorkspace;
  preview: Preview;
  previewFace: ArtworkFace | undefined;
  previewFrame: ArtworkFrameSpec | undefined;
  frameCandidate: string | undefined;
  previewCandidate: CandidateRow | undefined;
  candidates: CandidateRow[];
  oracle: string;
  face: number;
  busy: boolean;
  previewLoaded: boolean;
  setPreviewLoaded: (loaded: boolean) => void;
  setError: (message: string) => void;
  codexProvider: boolean;
  fullPreview: boolean;
  overartBlank: boolean;
  overartBleed: boolean;
  overartSourcePreview: boolean;
  overartSource: "printing" | "cropped";
  setOverartSource: (value: "printing" | "cropped") => void;
  overartDirection: string;
  setOverartDirection: (value: string) => void;
  hasStudioBefore: boolean;
  compareToOriginal: boolean;
  setComparisonChoice: (value: { key: number; original: boolean }) => void;
  guidedBefore: Preview | undefined;
  comparison: { before: Preview; edited: string; guided?: boolean } | undefined;
  comparisonTarget: RefObject<HTMLDivElement | null>;
  hasExplicitBase: boolean;
  baseImage: string | undefined;
  baseLabel: string;
  setPreviewRules: (updater: (current: Partial<Record<string, ArtworkFrameSpec["rules"]>>) => Partial<Record<string, ArtworkFrameSpec["rules"]>>) => void;
  edit: { key: number; title: string; crop: ArtworkCrop } | undefined;
  originalCrop: ArtworkCrop;
  setPlacement: (value: { key: number; title: string; crop: ArtworkCrop } | undefined) => void;
  placementChanged: boolean;
  savePlacement: () => void;
  editTitle: string;
  setFeedbackTitle: (value: { key: number; value: string }) => void;
  validOverframeRow: boolean;
  overframeRowPercent: number;
  overframeRow: string;
  setOverframeRow: (value: string) => void;
  editOverframe: boolean;
  setEditOverframe: (value: boolean) => void;
  feedback: string;
  setFeedback: (value: string) => void;
  canEditCompleteCard: boolean;
  cardDirection: string;
  reference: string;
  themeWithinLimit: (theme: string, reference: string) => boolean;
  editArtwork: (mode: ArtworkEdit, extendBeyondTrim?: boolean, adjustment?: StudioAdjustment) => void;
  onEditRecipe: () => void;
  reviewOverartComposite: (image: string, title: string, rows: LetteringProofRows) => Promise<void>;
  run: (operation: () => Promise<unknown>, refresh?: boolean) => Promise<void>;
  expectedManaSymbols: string;
  expectedRulesSymbols: string;
  manaSymbols: string;
  setManaSymbols: (value: string) => void;
  rulesSymbols: string;
  setRulesSymbols: (value: string) => void;
  glyphsConfirmed: boolean;
  setGlyphsConfirmed: (value: boolean) => void;
  textWarningAccepted: boolean;
  setTextWarningAccepted: (value: boolean) => void;
  legibilityConfirmed: boolean;
  setLegibilityConfirmed: (value: boolean) => void;
  showingSample: boolean;
  hasSampleEdit: boolean;
  isEditedCandidate: boolean;
  presentationReviewed: boolean;
  approveSample: (candidate: string) => void;
  replaceInBatch: boolean;
  replaceSelected: boolean;
  useEditedIllustration: () => void;
}) {
  return <figure className="deck-artwork-preview" aria-label={"Card preview for " + preview.card.name}>
    {overartBlank || overartSourcePreview ? <img key={preview.key} className="deck-overart-image" src={preview.src}
      alt={overartBlank ? "Text-free overart blank" : "Selected Yu-Gi-Oh! source image"}
      onLoad={() => setPreviewLoaded(true)} onError={() => setPreviewLoaded(false)} /> :
      <>
      {hasStudioBefore && <div className="deck-artwork-actions artwork-draft-compare-actions" aria-label="Compare revised draft">
        <button type="button" className="secondary-button" aria-pressed={!compareToOriginal}
          onClick={() => setComparisonChoice({ key: preview.key, original: false })}>Before this edit</button>
        <button type="button" className="secondary-button" aria-pressed={Boolean(compareToOriginal)}
          onClick={() => setComparisonChoice({ key: preview.key, original: true })}>Original printing</button>
      </div>}
      <div className="artwork-studio-comparison" aria-label="Original and alternate artwork" ref={comparisonTarget} tabIndex={-1}>
        {!compareToOriginal ? <ArtworkBeforeImage key={preview.key} name={preview.card.name} immediate={guidedBefore?.src}
          path={preview.candidate ? path + "/candidates/" + preview.candidate + "/before" : undefined} /> :
        hasExplicitBase && preview.oracle === oracle && preview.face === face
          ? <ArtworkSourceImage src={baseImage} name={preview.card.name} label={baseLabel} /> :
        <OriginalCardPrinting key={preview.oracle + "/" + preview.face}
          name={preview.card.name} face={preview.face} oracle={preview.oracle}
          printing={data.cards.find((choice) => choice.oracle === preview.oracle)?.printing} />}
        <div>
          <strong>{preview.selectedRevision ? "Selected artwork" : "Draft artwork"}</strong>
          <ArtworkCardFace key={preview.key} face={previewFace ?? preview.card} src={preview.src}
            frameSpec={previewFrame} onLoad={() => setPreviewLoaded(true)}
            onError={() => { setPreviewLoaded(false); setError("Couldn’t load the artwork to preview."); }} />
        </div>
      </div></>}
    <details className="deck-artwork-earlier">
      <summary>Print, lettering and restoration tools</summary>
    {fullPreview && <ArtworkEdgeInspector key={"edge-" + preview.key} src={preview.src} />}
    {fullPreview && (preview.selectedRevision || previewCandidate?.status === "ready") &&
      <button type="button" className="secondary-button" disabled={busy || !previewLoaded}
        onClick={() => void run(() => downloadPrintPortrait(preview.src, preview.card.display_name ?? preview.card.name), false)}>
        Download 609.6 ppi print PNG
      </button>}
    {previewFrame && frameCandidate && <label>Preview rules treatment
      <select value={previewFrame.rules} onChange={(event) => {
        const rules = event.target.value as ArtworkFrameSpec["rules"];
        setPreviewRules((current) => ({ ...current, [frameCandidate]: rules }));
      }}>
        <option value="paper">Paper panel</option>
        <option value="glass">Glass panel</option>
        <option value="over-art">Text over artwork</option>
      </select>
    </label>}
    {!fullPreview && !overartBlank && !overartSourcePreview && preview.hash && (preview.candidate || preview.selectedRevision) && !edit &&
      <button type="button" className="secondary-button" disabled={busy || !previewLoaded}
        onClick={() => setPlacement({ key: preview.key, title: preview.card.display_name ?? "", crop: originalCrop })}>
        Edit crop and title
      </button>}
    {edit && <form className="deck-artwork-feedback" aria-label="Crop and title"
      onSubmit={(event) => { event.preventDefault(); savePlacement(); }}>
      <label>Alternate title
        <input value={edit.title} maxLength={80} disabled={busy}
          onChange={(event) => setPlacement({ ...edit, title: event.target.value })} />
      </label>
      {([["x", "Horizontal position", 0, 100], ["y", "Vertical position", 0, 100],
        ["zoom", "Zoom", 100, 200]] as const).map(([field, label, min, max]) =>
        <label key={field}>{label} <output>{edit.crop[field]}%</output>
          <input type="range" min={min} max={max} value={edit.crop[field]} disabled={busy}
            aria-label={label} onChange={(event) => setPlacement({
              ...edit, crop: { ...edit.crop, [field]: Number(event.target.value) },
            })} />
        </label>)}
      <div className="deck-artwork-actions">
        <button type="submit" className="secondary-button" disabled={busy || !placementChanged}>Save adjustment</button>
        <button type="button" className="link-button" disabled={busy}
          onClick={() => setPlacement({ ...edit, crop: DEFAULT_ARTWORK_CROP })}>Reset crop</button>
        <button type="button" className="link-button" disabled={busy} onClick={() => setPlacement(undefined)}>Cancel</button>
      </div>
    </form>}
    {previewLoaded && !overartSourcePreview && <LayeredCardEditor key={"lettering-layers-" + preview.key + "-" + overartBlank} face={preview.card}
      currentArtwork={preview.src} initialTitle={editTitle || preview.card.display_name || preview.card.name}
      initialRow={validOverframeRow ? overframeRowPercent : 12} isOverartBlank={overartBlank} hasExtendedArt={overartBleed} disabled={busy}
      onReview={overartBlank && data.full_card_verification_available ? reviewOverartComposite : undefined} />}
    {overartBlank && <a href={preview.src} download="null-priority-overart-blank.png">Download text-free blank PNG</a>}
    {data.overart_editing_available && preview.hash && (preview.candidate || preview.selectedRevision) && !edit &&
      <details className="deck-artwork-feedback" open={overartSourcePreview || undefined}>
        <summary>{overartBlank ? "Refine the overart blank" : "Yu-Gi-Oh! overart blank"}</summary>
        {!overartBlank && !overartSourcePreview && <label>Yu-Gi-Oh! source format
          <select aria-label="Yu-Gi-Oh! source format" value={overartSource} disabled={busy}
            onChange={(event) => setOverartSource(event.target.value as "printing" | "cropped")}>
            <option value="printing">Standard full-card printing</option>
            <option value="cropped">Cropped illustration</option>
          </select>
        </label>}
        {(previewCandidate?.overart_source === "cropped" || (!overartSourcePreview && !overartBlank && overartSource === "cropped")) &&
          <p>Uses the Amber Overframe template as a separate reference.</p>}
        <label>{overartBlank ? "What should change in the blank?" : "What should extend beyond the art window? (optional)"}
          <textarea value={overartDirection} disabled={busy} rows={3} maxLength={4000}
            onChange={(event) => setOverartDirection(event.target.value)} />
        </label>
        <button type="button" className="secondary-button" onClick={() => editArtwork("yugioh_overart_blank")}
          disabled={busy || !previewLoaded || (overartBlank && !overartDirection.trim())}>
          {overartBlank ? "Revise overart blank with Codex" : "Extend artwork into a blank with Codex"}
        </button>
        {overartBlank && !overartBleed && <button type="button" className="secondary-button"
          disabled={busy || !previewLoaded} onClick={() => editArtwork("yugioh_overart_blank", true)}>
          Extend artwork 10% beyond trim
        </button>}
      </details>}
    {fullPreview && previewLoaded && <SubtitleUnderlayEditor key={"subtitle-underlay-" + preview.key} image={preview.src}
      initialRow={validOverframeRow ? overframeRowPercent : 12} subtitle={preview.card.name} />}
    </details>
    {!fullPreview && !overartBlank && !overartSourcePreview && data.full_card_editing_available && <details className="deck-artwork-earlier">
      <summary>Source image sent to Codex</summary>
      <img src={preview.src} alt={"Source image for " + preview.card.name} />
    </details>}
    {comparison && !comparison.guided && comparison.edited === preview.candidate && <details className="deck-artwork-earlier">
      <summary>{fullPreview ? "Earlier image" : "Earlier illustration"}</summary>
      <img src={comparison.before.src} alt={(fullPreview ? "Earlier image for " : "Earlier illustration for ") + comparison.before.card.name} />
    </details>}
    {fullPreview && canEditCompleteCard && preview.hash && (preview.candidate || preview.selectedRevision) &&
      <ArtworkDraftAdjustments key={"refine-" + preview.key} disabled={busy || !previewLoaded}
        editableLayers={Boolean(previewCandidate?.editable_layers)} hasRecipe={Boolean(cardDirection && themeWithinLimit(cardDirection, reference))}
        onApply={(adjustment) => editArtwork("full_card", false, adjustment)}
        onEditRecipe={onEditRecipe} />}
    {!edit && !overartBlank && !overartSourcePreview && (fullPreview ? canEditCompleteCard : data.editing_available || canEditCompleteCard)
      && preview.hash && (preview.candidate || preview.selectedRevision) &&
      <form className="deck-artwork-feedback" onSubmit={(event) => {
        event.preventDefault();
        editArtwork(fullPreview || !data.editing_available ? "full_card" : "illustration");
      }}>
        {canEditCompleteCard && <label>Alternate title on complete card
          <input value={editTitle} maxLength={80} disabled={busy}
            onChange={(event) => setFeedbackTitle({ key: preview.key, value: event.target.value })} />
        </label>}
        {data.full_card_editing_available && <label>Complete-card layout
          <select value={editOverframe ? "overframe_title_band" : ""} disabled={busy}
            onChange={(event) => setEditOverframe(event.target.value === "overframe_title_band")}>
            <option value="">Standard</option>
            <option value="overframe_title_band">Overframe title band</option>
          </select>
        </label>}
        {data.full_card_editing_available && editOverframe && <label>Subtitle and mana row (% from top)
          <input type="number" min={8} max={25} step={1} value={overframeRow} disabled={busy}
            onChange={(event) => setOverframeRow(event.target.value)} />
        </label>}
        <label>Feedback for this image
          <textarea value={feedback} rows={3} maxLength={4000} disabled={busy}
            placeholder={fullPreview ? "Describe what to change and which visual details to keep."
              : "For example, keep the figures and give the flask a softer glow."}
            onChange={(event) => setFeedback(event.target.value)} />
        </label>
        <div className="deck-artwork-actions">
          {!fullPreview && data.editing_available && <button type="submit" className="secondary-button"
            disabled={busy || !previewLoaded || !feedback.trim()}>
            Edit this illustration{!codexProvider && " with API credits"}
          </button>}
          {data.full_card_editing_available && <button type="button" className="secondary-button"
            disabled={busy || !previewLoaded} onClick={() => editArtwork("text_free_backing")}>
            Prepare text-free backing with Codex
          </button>}
          {canEditCompleteCard && <button type="button" className="secondary-button"
            disabled={busy || !previewLoaded || (editOverframe ? !validOverframeRow : !feedback.trim())} onClick={() => editArtwork("full_card")}>
            {fullPreview ? "Edit this complete card with Codex" : "Compose complete card with Codex"}
          </button>}
        </div>
      </form>}
    {!edit && !overartBlank && !overartSourcePreview && (fullPreview || preview.card.display_name || previewCandidate?.origin === "adjustment") && <figcaption>
      <details>
        <summary>Printed card reference</summary>
        <CanonicalPortraitFields card={preview.card} />
      </details>
      <TypographyResult check={previewCandidate?.typography_check} />
      {previewCandidate?.text_check_warning && <p role="status">
        {preview.card.manual_text_review
          ? <strong>Manual text review.</strong>
          : <><strong>Text check warning.</strong> The automatic check could not match the printed text to this card.</>}
        {previewCandidate.approved ? " This candidate was approved after manual review."
          : " Compare the printed names, type, rules and stats with the card reference before approving."}
      </p>}
      {preview.candidate && !previewCandidate?.editable_draft && !(showingSample && hasSampleEdit) && !candidates.find((row) => row.id === preview.candidate)?.approved && <>
        {fullPreview && expectedManaSymbols && <label>Mana symbols you see in the image
          <input value={manaSymbols} disabled={!previewLoaded || busy} placeholder="For example {2}{G}"
            onChange={(event) => setManaSymbols(event.target.value)} />
        </label>}
        {fullPreview && expectedRulesSymbols && <label>Rules symbols you see in the image
          <input value={rulesSymbols} disabled={!previewLoaded || busy} placeholder="For example {T}{G}"
            onChange={(event) => setRulesSymbols(event.target.value)} />
        </label>}
        {fullPreview && <label className="deck-artwork-check">
          <input type="checkbox" checked={glyphsConfirmed} disabled={!previewLoaded || busy}
            onChange={(event) => setGlyphsConfirmed(event.target.checked)} />
          Mana and other symbols match the canonical face.
        </label>}
        {previewCandidate?.text_check_warning && <label className="deck-artwork-check">
          <input type="checkbox" checked={textWarningAccepted} disabled={!previewLoaded || busy}
            onChange={(event) => setTextWarningAccepted(event.target.checked)} />
          I checked the printed text and all layout sections against the card reference.
        </label>}
        <label className="deck-artwork-check">
          <input type="checkbox" checked={legibilityConfirmed} disabled={!previewLoaded || busy}
            onChange={(event) => setLegibilityConfirmed(event.target.checked)} />
          {fullPreview ? "Both names and all text are readable, and the full card is visible."
            : previewCandidate?.origin === "adjustment" ? "The crop and card names are correct." : "The alternate title and canonical name are correct."}
        </label>
      </>}
    </figcaption>}
    {!edit && isEditedCandidate && previewCandidate && <div className="deck-artwork-actions">
      {!previewCandidate.approved && <button type="button" className="secondary-button"
        disabled={busy || !previewLoaded || Boolean(previewCandidate.kind && !presentationReviewed)}
        onClick={() => approveSample(previewCandidate.id)}>Approve edited illustration</button>}
      {previewCandidate.approved && (replaceInBatch || replaceSelected) && <button type="button"
        className="secondary-button" disabled={busy || !previewLoaded} onClick={useEditedIllustration}>
        {replaceInBatch ? "Use edit in themed artwork" : "Use edit in selected artwork"}
      </button>}
    </div>}
  </figure>;
}
