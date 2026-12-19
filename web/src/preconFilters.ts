import type { PreconProvenance, PreconReadiness, PreconReadinessStatus } from "./api";

export const PRECON_COLORS = ["W", "U", "B", "R", "G", "C"] as const;
export type PreconColorFilter = typeof PRECON_COLORS[number];

export type PreconFilterState = {
  query: string;
  setCode: string;
  year: string;
  colors: PreconColorFilter[];
  readiness: "" | PreconReadinessStatus;
};

export const EMPTY_PRECON_FILTERS: PreconFilterState = {
  query: "",
  setCode: "",
  year: "",
  colors: [],
  readiness: "",
};

export const COLOR_LABELS: Record<PreconColorFilter, string> = {
  W: "White",
  U: "Blue",
  B: "Black",
  R: "Red",
  G: "Green",
  C: "Colorless",
};

export function togglePreconColor(
  current: readonly PreconColorFilter[],
  color: PreconColorFilter,
): PreconColorFilter[] {
  if (color === "C") {
    return current.includes("C") ? [] : ["C"];
  }
  const withoutColorless = current.filter((item) => item !== "C");
  if (withoutColorless.includes(color)) {
    return withoutColorless.filter((item) => item !== color);
  }
  return PRECON_COLORS.filter(
    (item): item is PreconColorFilter => item !== "C" && (item === color || withoutColorless.includes(item)),
  );
}

export function buildPreconQueryParams(
  filters: PreconFilterState,
  includeFacets = true,
): URLSearchParams {
  const params = new URLSearchParams();
  const query = filters.query.trim();
  if (query) params.set("query", query);
  if (filters.setCode) params.set("set_code", filters.setCode);
  if (filters.year) params.set("year", filters.year);
  if (filters.colors.length) params.set("colors", filters.colors.join(","));
  if (filters.readiness) params.set("readiness", filters.readiness);
  if (includeFacets) params.set("facets", "true");
  return params;
}

export function preconReadinessLabel(status: PreconReadinessStatus): string {
  switch (status) {
    case "ready":
      return "Ready to play";
    case "partial":
      return "Partial support";
    case "unsupported":
      return "Needs rules support";
    case "unresolved":
      return "Unresolved cards";
  }
}

export function preconReadinessDetail(readiness: PreconReadiness): string {
  if (readiness.status === "ready") {
    return "All playable cards are verified against the active Scryfall catalog.";
  }
  if (readiness.catalog_unresolved_count > 0) {
    return `${readiness.catalog_unresolved_count} card${readiness.catalog_unresolved_count === 1 ? "" : "s"} missing from the active Scryfall catalog.`;
  }
  if (readiness.data_integrity_issue) {
    return "Card data integrity check requires review before starting a match.";
  }
  if (!readiness.format_valid) {
    return "Deck structure does not pass Commander format checks.";
  }
  if (readiness.affected_card_count > 0) {
    return readiness.affected_card_count === 1
      ? "1 card needs additional rules support or verification."
      : `${readiness.affected_card_count} cards need additional rules support or verification.`;
  }
  return "Some cards are not yet verified for strict match admission.";
}

export function formatColorIdentity(colors: readonly string[]): string {
  return colors.length ? colors.join("") : "C";
}

export function preconProvenanceLabel(source: PreconProvenance): string {
  const name = source.name?.trim() || source.precon_id?.trim() || "Commander precon";
  const code = source.code?.trim().toUpperCase();
  return code ? `Based on ${name} (${code})` : `Based on ${name}`;
}
