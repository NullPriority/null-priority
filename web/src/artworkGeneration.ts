import { ApiError, request } from "./api";

export type ArtworkGenerationStatus = {
  status: "pending" | "ready" | "failed";
  queue_state?: "queued" | "rendering";
  queued_at?: number;
  started_at?: number;
  failure?: string;
  layer_proofs?: number;
  editable_draft?: boolean;
  text_check_warning?: boolean;
  typography_check?: { status: "pass" | "review" | "unverified"; warnings: string[]; mode: string; measurements: Record<string, unknown> };
};

export const artworkGenerationErrors: Record<string, string> = {
  image_provider_declined: "The image provider declined this request.",
  portrait_out_of_ratio: "The renderer returned the wrong card proportions. Generate another 63 × 88 mm draft.",
  original_printing_unavailable: "The base printing could not be loaded.",
  text_check_failed: "The card layout or text check failed.",
  text_check_unavailable: "The text check is unavailable. Try again shortly.",
  generation_timeout: "The artwork provider ran out of time.",
  generation_interrupted: "The previous render was interrupted.",
  generation_cancelled: "This artwork request was cancelled.",
};

export function transientArtworkError(error: unknown): boolean {
  return error instanceof TypeError || error instanceof ApiError && [502, 503, 504].includes(error.status);
}

export function artworkSubmissionId(): string {
  return crypto.randomUUID().replace(/-/g, "");
}

export async function submitArtworkGeneration(
  path: string, identifier: string, body: object,
): Promise<ArtworkGenerationStatus & { candidate: string }> {
  const submit = () => request<ArtworkGenerationStatus & { candidate: string }>(path + "/candidates/generate", {
    method: "POST", body: JSON.stringify({ ...body, submission_id: identifier }),
  });
  try {
    return await submit();
  } catch (error) {
    if (!transientArtworkError(error)) throw error;
    try {
      const state = await request<ArtworkGenerationStatus>(path + "/candidates/" + identifier + "/status", { cache: "no-store" });
      return { ...state, candidate: identifier };
    } catch (probeError) {
      if (!(probeError instanceof ApiError && probeError.status === 404) && !transientArtworkError(probeError)) throw probeError;
    }
    // Reuse the same identifier if the gateway lost the acknowledgement.
    return submit();
  }
}
