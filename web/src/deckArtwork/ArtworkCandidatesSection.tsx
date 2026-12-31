import type { ReactNode } from "react";
import { request } from "../api";
import { studioFocusLabels } from "../ArtworkDraftAdjustments";
import { ArtworkLayerProofs } from "../ArtworkLayerProofs";
import type { ArtworkWorkspace, Face } from "../deckArtworkWorkspace";
import type { ArtworkBatch, Preview } from "./model.ts";

type CandidateRow = ArtworkWorkspace["candidates"][number];

export function ArtworkCandidatesSection({
  path,
  preview,
  previewNode,
  showInlinePreview,
  candidates,
  previewCandidate,
  proofCandidate,
  setProofCandidate,
  busy,
  edit,
  previewLoaded,
  presentationReviewed,
  generationAvailable,
  codexProvider,
  reviewableBatchFaces,
  glyphsConfirmed,
  legibilityConfirmed,
  manaSymbols,
  rulesSymbols,
  textWarningAccepted,
  generate,
  show,
  run,
  write,
  selectArtworkForFace,
  setPreview,
}: {
  path: string;
  preview: Preview | undefined;
  previewNode: ReactNode;
  showInlinePreview: boolean;
  candidates: CandidateRow[];
  previewCandidate: CandidateRow | undefined;
  proofCandidate: string | undefined;
  setProofCandidate: (id: string | undefined) => void;
  busy: boolean;
  edit: unknown;
  previewLoaded: boolean;
  presentationReviewed: boolean;
  generationAvailable: boolean | undefined;
  codexProvider: boolean;
  reviewableBatchFaces: NonNullable<ArtworkBatch["reviewable_faces"]>;
  glyphsConfirmed: boolean;
  legibilityConfirmed: boolean;
  manaSymbols: string;
  rulesSymbols: string;
  textWarningAccepted: boolean;
  generate: (suffix: string, body: object, pendingCandidate?: string, isFeedback?: boolean) => void;
  show: (suffix: string, candidate?: string, selectedRevision?: string) => void;
  run: (operation: () => Promise<unknown>, refresh?: boolean) => Promise<void>;
  write: <T>(suffix: string, method: string, body: object) => Promise<T>;
  selectArtworkForFace: (choice: Face, candidate: string | null) => void;
  setPreview: (value: Preview | undefined) => void;
}) {
  return <section aria-label="Artwork candidates" className="deck-artwork-group">
    <h3>Candidates for this face</h3>
    <div className="deck-artwork-review" data-preview={preview ? "true" : undefined}
      data-kind={preview?.card.artwork_kind ?? (preview?.card.display_name ? "named" : undefined)}>
      {showInlinePreview && previewNode}
      <div className="deck-artwork-candidates">
        {candidates.length === 0 && <p>No candidates for this face.</p>}
        {candidates.map((row) => <div key={row.id} className="deck-artwork-row">
          <span>{row.display_name && row.display_name + " · "}{
            row.overart_bleed ? "Extended overart blank" : row.overart_blank ? "Overart blank" : row.overart_source ? "Yu-Gi-Oh! source" : row.kind === "full_card"
              ? row.text_check_warning ? (row.approved ? "Complete card · text warning overridden" : "Complete card · text check warning")
                : row.status === "ready" ? "Complete card · text verified" : "Complete card" : row.origin === "import" ? "Imported"
              : row.origin === "feedback" ? (row.studio_focus ? studioFocusLabels[row.studio_focus] + " revision" : "Edited illustration") : row.origin === "adjustment" ? "Adjusted placement" : "Generated"
          } · {
            row.failure === "lettering_required" ? "Ready for lettering" : row.editable_draft ? (row.failure === "text_check_unavailable" ? "Text check unavailable" : "Text needs correction") : row.status === "failed" ? "Generation failed" : row.status === "pending" ? "Generating…" :
              row.approved ? "Approved" : "Ready for review"
          }</span>
          <div className="deck-artwork-actions">
            {row.failure === "lettering_required" && <button type="button" className="secondary-button" disabled={busy}
              onClick={() => generate("", {}, row.id, row.origin === "feedback")}>Apply registered lettering</button>}
            {(row.status === "ready" || row.editable_draft) &&
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => show("/candidates/" + row.id + "/image", row.id)}>Preview</button>}
            {row.status === "ready" && !row.overart_blank && !row.overart_source && <>
              <button type="button" className="secondary-button" disabled={busy || Boolean(edit && preview?.candidate === row.id) || (!row.approved
                && (!previewLoaded || preview?.candidate !== row.id
                  || (row.kind && !presentationReviewed)))}
                onClick={() => void run(async () => {
                  await write("/candidates/" + row.id + "/review", "PUT", {
                    approved: !row.approved,
                    ...(row.kind && !row.approved
                      ? { image_sha256: preview?.hash, display_name: preview?.card.display_name ?? null,
                        glyphs_confirmed: glyphsConfirmed, legibility_confirmed: legibilityConfirmed,
                        mana_symbols: manaSymbols, rules_symbols: rulesSymbols,
                        ...(row.text_check_warning ? { accept_text_check_warning: textWarningAccepted } : {}) }
                      : {}),
                  });
                })}>
                {row.approved ? "Undo approval" : "Approve for face"}
              </button>
              {row.approved && <button type="button" className="secondary-button" disabled={busy}
                onClick={() => selectArtworkForFace({ oracle: row.oracle, face: row.face }, row.id)}>
                {row.copy_number ? "Use this artwork for copy " + row.copy_number : "Use this artwork for this card"}
              </button>}
            </>}
            {row.layered && <button type="button" className="secondary-button"
              onClick={() => setProofCandidate(row.id)}>Inspect layers</button>}
            {row.origin === "generation" && row.status !== "pending" && row.failure !== "lettering_required" && generationAvailable &&
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => generate("/candidates/" + row.id + "/retry", {})}>
                {codexProvider ? "Retry with Codex" : "Retry with API credits"}
              </button>}
            {(row.origin === "generation" || row.origin === "feedback") && row.status === "pending" &&
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => generate("", {}, row.id, row.origin === "feedback")}>Check progress</button>}
            {row.origin !== "batch" && !reviewableBatchFaces.some((face) => face.candidate === row.id) &&
              <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => {
              await request(path + "/candidates/" + row.id, { method: "DELETE" });
              if (preview?.candidate === row.id) setPreview(undefined);
            })}>Remove</button>}
          </div>
        </div>)}
      </div>
    </div>
    {(proofCandidate || previewCandidate?.layered) && <ArtworkLayerProofs
      key={proofCandidate ? "inspect-" + proofCandidate : previewCandidate?.id} initiallyOpen={Boolean(proofCandidate)}
      path={path + "/candidates/" + (proofCandidate ?? previewCandidate?.id) + "/layers"} />}
  </section>;
}
