import type { RefObject } from "react";
import { studioPrintingSource } from "../ArtworkBaseSource";
import { TypographyResult } from "../DeckTypography";
import { ManaText } from "../ManaText";
import { PortraitImage } from "./PortraitMedia";
import type { Portrait, WorkFace } from "./model";

type TypographyCheck = Parameters<typeof TypographyResult>[0]["check"];

type Props = {
  dialogRef: RefObject<HTMLDialogElement | null>;
  reviewFace?: WorkFace;
  reviewOneCopy: boolean;
  onReviewOneCopyChange: (oneCopy: boolean) => void;
  reviewCopyNumber: string;
  onReviewCopyNumberChange: (value: string) => void;
  canChooseInput: boolean;
  saving: string;
  onOpenPrinting: (face: WorkFace, opener: HTMLButtonElement) => void;
  currentSource?: string;
  currentPreview?: { portrait?: Portrait };
  previewRecord?: { portrait?: Portrait };
  preview?: Portrait;
  check: TypographyCheck;
  needsTypography: boolean;
  checkedTypography: string;
  onCheckedTypographyChange: (sha256: string) => void;
  requiresManualReview: boolean;
  problem: string;
  copyNumber?: number;
  copyNumberValid: boolean;
  onClose: () => void;
  onApply: () => void;
};

export function ApprovalDialog({
  dialogRef, reviewFace, reviewOneCopy, onReviewOneCopyChange, reviewCopyNumber, onReviewCopyNumberChange,
  canChooseInput, saving, onOpenPrinting, currentSource, currentPreview, previewRecord, preview, check,
  needsTypography, checkedTypography, onCheckedTypographyChange, requiresManualReview, problem, copyNumber,
  copyNumberValid, onClose, onApply,
}: Props) {
  return <dialog ref={dialogRef} className="workbench-approval" aria-labelledby="workbench-approval-title" onClose={onClose}>
    {reviewFace && <>
      <h3 id="workbench-approval-title">Apply artwork to {reviewFace.name}</h3>
      {(reviewFace.card.copy_count ?? 1) > 1 && <div className="workbench-toolbar">
        <label>Apply to<select disabled={!!reviewFace.number} value={reviewOneCopy ? "one" : "default"} onChange={event => onReviewOneCopyChange(event.target.value === "one")}>
          <option value="default">Default artwork</option><option value="one">One of {reviewFace.card.copy_count} copies</option>
        </select></label>
        {reviewOneCopy && <label>Copy number<input readOnly={!!reviewFace.number} type="number" min={1} max={reviewFace.card.copy_count} step={1}
          value={reviewCopyNumber} onChange={event => onReviewCopyNumberChange(event.target.value)} /></label>}
      </div>}
      <div className="workbench-artwork-comparison" aria-label="Artwork comparison">
        <figure>
          <figcaption>Current artwork</figcaption>
          <button type="button" className="workbench-card-select workbench-printing-trigger workbench-review-original"
            disabled={!canChooseInput || Boolean(saving)} aria-haspopup="dialog" aria-label={"Choose base printing for " + reviewFace.name}
            onClick={event => onOpenPrinting(reviewFace, event.currentTarget)}>
            {currentSource ? currentPreview?.portrait ? <PortraitImage portrait={currentPreview.portrait} />
              : <span>{currentPreview ? "Current artwork unavailable" : "Opening current artwork…"}</span>
              : <img src={studioPrintingSource(reviewFace.name, reviewFace.oracle, reviewFace.index, reviewFace.card.printing)}
                  alt={"Current artwork for " + reviewFace.name} />}
          </button>
        </figure>
        <span className="workbench-comparison-arrow" aria-hidden="true">→</span>
        <figure>
          <figcaption>New draft</figcaption>
          {preview ? <PortraitImage portrait={preview} />
            : <p role="status">{previewRecord ? "Draft unavailable" : "Opening draft…"}</p>}
        </figure>
      </div>
      {preview && <>
        <TypographyResult check={check} />
        {needsTypography && <label className="deck-artwork-check">
          <input type="checkbox" checked={checkedTypography === preview.image_sha256}
            onChange={e => onCheckedTypographyChange(e.currentTarget.checked ? preview.image_sha256 ?? "" : "")} />
          I reviewed the lettering, spacing and capitalization on this draft.
        </label>}
        <details className="workbench-canonical-text">
          <summary>Check the printed text against the card</summary>
          {requiresManualReview && <p role="status">This draft needs a manual text check.</p>}
          {[preview.card, ...(preview.card.shared_print ? preview.card.related_faces ?? [] : [])].sort((a, b) => a.index - b.index).map(part =>
            <div className="workbench-canonical-face" key={part.index}>
              <strong>{part.name}</strong> {part.mana_cost && <ManaText text={part.mana_cost} />}
              <div>{part.type_line}</div>
              <ManaText text={part.oracle_text.split("\n").filter(line => !preview.card.shared_rules?.includes(line)).join("\n")} />
              {part.power != null && part.toughness != null && <div>{part.power}/{part.toughness}</div>}
              {part.loyalty != null && <div>Loyalty {part.loyalty}</div>}
              {part.defense != null && <div>Defense {part.defense}</div>}
            </div>)}
          {preview.card.shared_rules?.length ? <ManaText text={preview.card.shared_rules.join("\n")} /> : null}
        </details>
        {requiresManualReview && <p>Check the name, rules text, mana symbols and stats before approving.</p>}
      </>}
      {problem && <p className="error-banner" role="alert">{problem}</p>}
      <div className="workbench-card-actions">
        <button type="button" className="secondary-button" disabled={!!saving} onClick={() => dialogRef.current?.close()}>Keep as draft</button>
        <button type="button" disabled={!preview || !copyNumberValid || !!saving || (needsTypography && checkedTypography !== preview.image_sha256)} onClick={onApply}>
          {saving ? "Applying…" : copyNumber === undefined ? "Approve & apply to deck" : `Approve & apply to copy ${copyNumber}`}</button>
      </div>
    </>}
  </dialog>;
}
