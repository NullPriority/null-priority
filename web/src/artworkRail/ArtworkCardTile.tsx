import { ArtworkRenderTime } from "../ArtworkRenderTime";
import { printingLabel } from "../CardSurface";
import type { DeckPrinting } from "../api";
import { findArtworkPreset } from "../artworkCuratedRecipes";
import { artworkGenerationErrors } from "../artworkGeneration";
import { RailFaceImage } from "./PortraitMedia";
import { isPending, tileTitle, type AppliedPreview, type Correction, type Job, type Portrait, type WorkFace } from "./model";

function DraftSelect({ title, options, job, disabled, onSelect }: {
  title: string;
  options: Job[];
  job?: Job;
  disabled: boolean;
  onSelect: (id: string, latest: string) => void;
}) {
  if (options.length <= 1 || isPending(job) || !options.some(option => !option.applied)) return null;
  return <select aria-label={"Draft for " + title} value={job?.id ?? options[0].id} disabled={disabled}
    style={{ width: "100%", minWidth: 0 }} onChange={event => onSelect(event.target.value, options[0].id)}>
    {options.filter(option => !option.applied || job?.id === option.id || (!job && option === options[0]))
      .map(option => <option key={option.id} value={option.id}>
        {option.applied ? "Applied" : option === options[0] ? "Latest draft" : "Earlier draft " + options.indexOf(option)}
      </option>)}
  </select>;
}

type Props = {
  face: WorkFace;
  focused: boolean;
  marked: boolean;
  job?: Job;
  source?: string;
  basePrinting?: DeckPrinting;
  hasOwnBasePrinting: boolean;
  previousSource?: string;
  imageKey?: string;
  known?: Portrait;
  options: Job[];
  draft?: string;
  displayedCopyNumber?: number;
  bulkSource?: string;
  appliedSource?: string;
  confirmed?: AppliedPreview;
  preset?: string;
  typeCheck?: { status: string };
  canCorrect: boolean;
  canGenerate: boolean;
  canChooseInput: boolean;
  queued: boolean;
  correctionOpen: boolean;
  correction?: Correction;
  correctionPreview?: { portrait?: Portrait };
  recipeChanged: boolean;
  discarding?: string;
  saving: string;
  splitAvailable: boolean;
  groupAvailable: boolean;
  onChoose: (key: string) => void;
  onSplit: (face: WorkFace) => void;
  onGroup: (face: WorkFace) => void;
  onTogglePick: (face: WorkFace) => void;
  onOpenPrinting: (face: WorkFace, opener: HTMLButtonElement) => void;
  onClearBasePrinting: (key: string) => void;
  onSelectDraft: (key: string, id: string, latest: string) => void;
  onReview: (key: string) => void;
  onStartDiscard: (id: string) => void;
  onCancelDiscard: () => void;
  onConfirmDiscard: (face: WorkFace, id: string) => void;
  onOpenCorrection: (face: WorkFace, draft: string | undefined, job: Job | undefined) => void;
  onChangeCorrection: (correction: Correction) => void;
  onSubmitCorrection: () => void;
  onCancelCorrection: () => void;
  onGenerate: (face: WorkFace) => void;
};

export function ArtworkCardTile({
  face, focused, marked, job, source, basePrinting, hasOwnBasePrinting, previousSource, imageKey, known,
  options, draft, displayedCopyNumber, bulkSource, appliedSource, confirmed, preset, typeCheck,
  canCorrect, canGenerate, canChooseInput, queued, correctionOpen, correction, correctionPreview,
  recipeChanged, discarding, saving, splitAvailable, groupAvailable, onChoose, onSplit, onGroup,
  onTogglePick, onOpenPrinting, onClearBasePrinting, onSelectDraft, onReview, onStartDiscard,
  onCancelDiscard, onConfirmDiscard, onOpenCorrection, onChangeCorrection, onSubmitCorrection,
  onCancelCorrection, onGenerate,
}: Props) {
  const title = tileTitle(face);
  const selectDraft = (id: string, latest: string) => onSelectDraft(face.key, id, latest);
  return <article className="workbench-card-tile" data-selected={focused} data-picked={marked || undefined}>
    <button type="button" className="workbench-card-select"
      onClick={() => onChoose(face.key)} aria-label={"Select " + title} aria-pressed={focused}>
      <RailFaceImage face={face} source={source} printing={basePrinting} previousSource={previousSource}
        imageKey={imageKey} known={known} />
      <strong>{title}</strong>
    </button>
    {splitAvailable && <button type="button" className="quiet-button" onClick={() => onSplit(face)}>
      Split {face.card.copy_count} copies
    </button>}
    {groupAvailable && <button type="button" className="quiet-button" onClick={() => onGroup(face)}>
      Group copies
    </button>}
    <div className="studio-card-options">
      <label className="studio-pick">
        <input type="checkbox" aria-label={"Include " + title} checked={marked} onChange={() => onTogglePick(face)} />
        <span>{marked ? "Selected" : "Select"}</span>
      </label>
      {canChooseInput && <button type="button" className="quiet-button studio-printing"
        onClick={event => onOpenPrinting(face, event.currentTarget)} aria-label={"Choose base printing for " + title}
        aria-haspopup="dialog">Printing</button>}
    </div>
    {hasOwnBasePrinting && <button type="button" className="quiet-button"
      onClick={() => onClearBasePrinting(face.key)}>
      Use shared printing
    </button>}
    <DraftSelect title={title} options={options} job={job} disabled={!!saving} onSelect={selectDraft} />
    <div className="workbench-card-actions">
      {draft && <button type="button" onClick={() => onReview(face.key)}
        aria-label={"Review and apply " + title}>Review &amp; apply</button>}
      {draft && job && discarding !== job.id && <button type="button" className="quiet-button"
        disabled={Boolean(saving)} aria-label={"Discard draft for " + title} onClick={() => onStartDiscard(job.id)}>
        Discard draft
      </button>}
      {canCorrect ? <button type="button" className="secondary-button" disabled={Boolean(saving || queued)}
        aria-label={"Refine artwork for " + title} aria-expanded={correctionOpen}
        onClick={() => onOpenCorrection(face, draft, job)}>Refine</button> : null}
      {job?.status === "pending" && job.phase !== "queued"
        ? <ArtworkRenderTime key={job.id} name={title} started={job.renderStarted} />
        : (!canCorrect || (!draft && canGenerate)) && <button type="button" className="secondary-button" disabled={!canGenerate || queued} onClick={() => onGenerate(face)}
          aria-label={"Generate " + title}>{queued ? "Queued…" : isPending(job) ? job?.status === "submitting" ? "Submitting…" : "Queued…" :
            job?.status === "failed" ? "Try again" : "Generate"}</button>}
      <span>{displayedCopyNumber ? "Applied to copy " + displayedCopyNumber : draft ? "Draft" : bulkSource || appliedSource || confirmed ? "Applied"
        : findArtworkPreset(preset)?.name ?? preset ?? ""}</span>
    </div>
    {draft && job && discarding === job.id && <div role="group" aria-label={"Confirm discard for " + title}>
      <p>Delete this unapplied draft?</p>
      <DraftSelect title={title} options={options} job={job} disabled={!!saving} onSelect={selectDraft} />
      <div className="workbench-card-actions">
        <button type="button" disabled={Boolean(saving)} onClick={() => onConfirmDiscard(face, job.id)}>Delete draft</button>
        <button type="button" className="quiet-button" disabled={Boolean(saving)}
          onClick={onCancelDiscard}>Keep draft</button>
      </div>
    </div>}
    {typeCheck && typeCheck.status !== "pass" && <small>Check typography · {typeCheck.status}</small>}
    {job?.failure === "image_provider_declined" && <small role="status">
      {artworkGenerationErrors.image_provider_declined}
    </small>}
    {correctionOpen && correction && <form className="workbench-correction" onSubmit={event => {
      event.preventDefault();
      onSubmitCorrection();
    }}>
      <label>What should change?
        <textarea value={correction.text} maxLength={4000} rows={3} autoFocus disabled={Boolean(saving)}
          onChange={event => onChangeCorrection({ ...correction, text: event.currentTarget.value })} />
      </label>
      {recipeChanged && <small>The selected recipe differs from this image. Leave the description blank to use it.</small>}
      {correctionPreview && !correctionPreview.portrait && <p role="alert">The source image could not be loaded.</p>}
      <DraftSelect title={title} options={options} job={job} disabled={!!saving} onSelect={selectDraft} />
      <div className="workbench-card-actions">
        <button type="submit" disabled={!correctionPreview?.portrait || Boolean(saving)
          || (!correction.text.trim() && !(recipeChanged && canGenerate))}>
          {recipeChanged && !correction.text.trim() ? "Generate with selected recipe" : "Generate corrected draft"}
        </button>
        <button type="button" className="quiet-button" disabled={Boolean(saving)} onClick={onCancelCorrection}>Cancel</button>
      </div>
    </form>}
    {basePrinting && <small className="workbench-input-label">Input · {printingLabel({ printing: basePrinting })}</small>}
  </article>;
}
