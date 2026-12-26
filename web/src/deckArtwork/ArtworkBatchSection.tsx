import type { ReactNode } from "react";
import { ThemeBriefFields } from "../ArtworkDirectionEditor";
import type { ArtworkWorkspace } from "../deckArtworkWorkspace";
import type { ArtworkBatch, BatchEstimate, BatchWorkspace, Preview } from "./model.ts";

export function ArtworkBatchSection({
  data,
  batchWorkspace,
  batch,
  estimate,
  reviewableBatchFaces,
  preview,
  previewNode,
  showingSample,
  showingBatchPreview,
  sampleEdit,
  setSampleEdit,
  sampleExceedsAllowance,
  bulkExceedsAllowance,
  batchIsCurrent,
  themeUnsaved,
  batchFinished,
  batchName,
  setBatchName,
  busy,
  previewLoaded,
  generationAvailable,
  codexProvider,
  referenceImage,
  cannotRegenerateSample,
  presentationReviewed,
  batchAction,
  openCommanderPreview,
  approveSample,
  reviewReadyArtwork,
  updateSampleTitle,
  regenerateCommanderSample,
}: {
  data: ArtworkWorkspace;
  batchWorkspace: BatchWorkspace | undefined;
  batch: ArtworkBatch | null | undefined;
  estimate: BatchEstimate | null | undefined;
  reviewableBatchFaces: NonNullable<ArtworkBatch["reviewable_faces"]>;
  preview: Preview | undefined;
  previewNode: ReactNode;
  showingSample: boolean;
  showingBatchPreview: boolean;
  sampleEdit: { theme: string; reference: string; title: string } | undefined;
  setSampleEdit: (value: { theme: string; reference: string; title: string } | undefined) => void;
  sampleExceedsAllowance: boolean;
  bulkExceedsAllowance: boolean;
  batchIsCurrent: boolean;
  themeUnsaved: boolean;
  batchFinished: boolean;
  batchName: string;
  setBatchName: (value: string) => void;
  busy: boolean;
  previewLoaded: boolean;
  generationAvailable: boolean | undefined;
  codexProvider: boolean;
  referenceImage: string | null;
  cannotRegenerateSample: boolean;
  presentationReviewed: boolean;
  batchAction: (suffix: string, body?: object) => void;
  openCommanderPreview: () => void;
  approveSample: (candidate: string) => void;
  reviewReadyArtwork: (id: string) => void;
  updateSampleTitle: () => void;
  regenerateCommanderSample: () => void;
}) {
  return <section className="deck-artwork-group" aria-label="Themed deck artwork">
    <h3>Themed deck artwork</h3>
    <p>Preview your commander first. After approval, generate original illustrations for distinct saved card faces. Existing approved artwork is kept.</p>
    {batchWorkspace?.plan_problem && <p role="status">{batchWorkspace.plan_problem}</p>}
    {estimate && <div aria-label="Provider request estimate" role="group">
      <p>{estimate.sample_requests} for the commander sample · {estimate.bulk_requests} for remaining faces
        · {estimate.reused_faces} faces reused</p>
      <p>{estimate.requests_used} of {estimate.request_limit} request slots used or reserved · {estimate.requests_remaining} left</p>
      <p>Retries and cancelled requests that have already started use a slot.</p>
      {estimate.exhausted_faces > 0 && <p>{estimate.exhausted_faces} {estimate.exhausted_faces === 1 ? "face has" : "faces have"} reached the retry limit.</p>}
      {(sampleExceedsAllowance || bulkExceedsAllowance) && <p role="status">The remaining requests exceed this batch’s allowance.</p>}
    </div>}
    {batch && <>
      <p>{batch.commander.name} · {batch.theme}</p>
      <label>Faces ready or kept
        <progress value={batch.counts.ready + batch.counts.skipped} max={batch.total} />
      </label>
      <p role="status">{batch.counts.ready + batch.counts.skipped} of {batch.total} faces ready or kept
        {batch.revision ? " · Applied" : batch.cancelled ? (batch.active ? " · Cancelling" : " · Cancelled") :
          batch.stopping ? " · Pausing after the current image" :
            batch.active ? " · Generating" : batch.interrupted ? " · Interrupted" : ""}</p>
      {batch.failed_faces.length > 0 && <p role="alert">{batch.failed_faces.map((row) => row.name).join(", ")} generation needs attention.</p>}
    </>}
    {reviewableBatchFaces.length > 0 && <label>Review generated artwork
      <select value={preview?.candidate ?? ""} disabled={busy} onChange={(event) => reviewReadyArtwork(event.target.value)}>
        <option value="">Choose a generated face</option>
        {reviewableBatchFaces.map(({ candidate, name }) => <option key={candidate} value={candidate}>{name}</option>)}
      </select>
    </label>}
    {(showingSample || showingBatchPreview) && previewNode}
    {showingSample && preview && batch && !sampleEdit && <button type="button" className="secondary-button"
      disabled={busy || batch.active} onClick={() => setSampleEdit({ theme: data.theme, reference: data.reference ?? "",
        title: preview.card.display_name ?? (batch.commander.title_configured ? "" : batch.commander.suggested_display_name ?? "") })}>
      Edit commander sample
    </button>}
    {showingSample && sampleEdit && <div role="group" aria-label="Edit commander sample">
      <ThemeBriefFields theme={sampleEdit.theme} reference={sampleEdit.reference} disabled={busy} revised
        setTheme={(value) => setSampleEdit({ ...sampleEdit, theme: value })}
        setReference={(value) => setSampleEdit({ ...sampleEdit, reference: value })} />
      <label>Alternate commander title
        <input value={sampleEdit.title} maxLength={80} disabled={busy}
          onChange={(event) => setSampleEdit({ ...sampleEdit, title: event.target.value })} />
      </label>
      <p>Updating the title keeps this image. Regenerating uses one provider request.</p>
      <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={busy || batch?.active || Boolean(batch?.revision)}
          onClick={updateSampleTitle}>Update preview title</button>
        <button type="button" className="secondary-button" disabled={cannotRegenerateSample}
          onClick={regenerateCommanderSample}>Save theme and regenerate sample{referenceImage && " with reference PNG"}
          {!codexProvider && " with API credits"}</button>
        <button type="button" className="quiet-button" disabled={busy} onClick={() => setSampleEdit(undefined)}>Cancel edits</button>
      </div>
    </div>}
    <div className="deck-artwork-actions">
      {(!batch || !batchIsCurrent || (!batch.started && batch.commander.retryable &&
        (batch.commander.status === "failed" || (batch.cancelled && batch.commander.status !== "ready")))) &&
        <button type="button" className="secondary-button" disabled={busy || !generationAvailable || !data.theme
          || themeUnsaved || batch?.active || !batchWorkspace?.can_plan || sampleExceedsAllowance}
          onClick={() => batchAction("sample", referenceImage ? { reference_image_sha256: referenceImage } : {})}>
          {batchIsCurrent ? "Retry commander sample" : "Generate commander sample"}{referenceImage && " with reference PNG"}
          {!codexProvider && " with API credits"}
        </button>}
      {batch?.commander.status === "ready" && batch.commander.candidate && <button type="button" className="secondary-button" disabled={busy}
        onClick={openCommanderPreview}>Preview commander sample</button>}
      {batch?.commander.candidate && showingSample && !batch.commander.approved && <button type="button" className="secondary-button"
        disabled={busy || Boolean(sampleEdit) || !previewLoaded || Boolean(preview?.card.display_name && !presentationReviewed)}
        onClick={() => approveSample(batch.commander.candidate!)}>Approve commander sample</button>}
      {batch && batch.commander.approved && batchIsCurrent && !batch.active && batch.retryable && <button type="button"
        disabled={busy || !generationAvailable || themeUnsaved || !batchWorkspace?.can_plan || bulkExceedsAllowance}
        onClick={() => batchAction("run", { batch: batch.id })}>
        {batch.started ? "Resume deck generation" : "Generate remaining artwork"}{!codexProvider && " with API credits"}
      </button>}
      {batch?.active && <button type="button" className="secondary-button" disabled={busy || batch.cancelled || batch.stopping}
        onClick={() => batchAction("cancel", { batch: batch.id })}>
        {batch.started ? "Cancel remaining artwork" : "Cancel generation"}
      </button>}
    </div>
    {batch && batchFinished && !batch.revision && !batch.active && batch.commander.approved && <>
      <label>Themed artwork revision name
        <input value={batchName} maxLength={80} placeholder="Themed artwork" onChange={(event) => setBatchName(event.target.value)} />
      </label>
      <div className="deck-artwork-actions"><button type="button" disabled={busy}
        onClick={() => batchAction("apply", { batch: batch.id, name: batchName.trim() || "Themed artwork" })}>
        Apply themed artwork
      </button></div>
    </>}
  </section>;
}
