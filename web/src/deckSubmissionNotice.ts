import type { DeckSubmission } from "./api";

export const cardRulesPassedMessage = "All cards passed rules verification.";

export function deckSubmissionNotice({ preflight, format_legality }: {
  preflight: Pick<DeckSubmission["preflight"], "trusted_only_ready" | "card_rules_ready">;
  format_legality: Pick<DeckSubmission["format_legality"], "status">;
}) {
  if (!preflight.trusted_only_ready && !preflight.card_rules_ready) {
    return {
      kind: "warning",
      message: "Some cards lack fully verified rules support. Unsupported actions can pause play.",
    } as const;
  }
  if (format_legality.status === "preview_override_confirmed") {
    return {
      kind: "warning",
      message: "Preview-card legality warning confirmed. The exact override is recorded with this list.",
    } as const;
  }
  return { kind: "success", message: cardRulesPassedMessage } as const;
}
