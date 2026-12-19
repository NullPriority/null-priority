import assert from "node:assert/strict";
import test from "node:test";
import {
  buildPreconQueryParams,
  EMPTY_PRECON_FILTERS,
  formatColorIdentity,
  preconProvenanceLabel,
  preconReadinessDetail,
  preconReadinessLabel,
  togglePreconColor,
} from "../src/preconFilters.ts";

test("togglePreconColor maintains WUBRG order and isolates colorless", () => {
  assert.deepEqual(togglePreconColor([], "G"), ["G"]);
  assert.deepEqual(togglePreconColor(["G"], "U"), ["U", "G"]);
  assert.deepEqual(togglePreconColor(["U", "G"], "C"), ["C"]);
  assert.deepEqual(togglePreconColor(["C"], "R"), ["R"]);
  assert.deepEqual(togglePreconColor(["C"], "C"), []);
  assert.deepEqual(togglePreconColor(["U", "G"], "U"), ["G"]);
});

test("buildPreconQueryParams omits empty fields and encodes active filters", () => {
  const empty = buildPreconQueryParams(EMPTY_PRECON_FILTERS, false);
  assert.equal(empty.toString(), "");

  const params = buildPreconQueryParams({
    query: "  Simic  ",
    setCode: "CMM",
    year: "2023",
    colors: ["U", "G"],
    readiness: "unsupported",
  });
  assert.equal(params.get("query"), "Simic");
  assert.equal(params.get("set_code"), "CMM");
  assert.equal(params.get("year"), "2023");
  assert.equal(params.get("colors"), "U,G");
  assert.equal(params.get("readiness"), "unsupported");
  assert.equal(params.get("facets"), "true");
});

test("readiness labels and details stay honest", () => {
  assert.equal(preconReadinessLabel("ready"), "Ready to play");
  assert.equal(preconReadinessLabel("unresolved"), "Unresolved cards");
  assert.equal(preconReadinessLabel("unsupported"), "Needs rules support");
  assert.equal(formatColorIdentity([]), "C");
  assert.equal(formatColorIdentity(["U", "G"]), "UG");

  assert.match(
    preconReadinessDetail({
      status: "unresolved",
      programs_ready: false,
      playable: false,
      fully_playable_cards: 0,
      partial_cards: 0,
      unresolved_cards: 2,
      affected_card_count: 2,
      data_integrity_issue: false,
      catalog_unresolved_count: 2,
      format_valid: true,
    }),
    /2 cards missing from the active Scryfall catalog/,
  );
});

test("preconProvenanceLabel formats provenance chip copy cleanly", () => {
  assert.equal(
    preconProvenanceLabel({
      provider: "mtgjson",
      precon_id: "simicpartners_cmm",
      name: "Simic Partners Precon",
      code: "cmm",
      release_date: "2023-08-04",
      source_url: "https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
      fetched_at: "2026-12-19T00:00:00Z",
    }),
    "Based on Simic Partners Precon (CMM)",
  );
  assert.equal(
    preconProvenanceLabel({
      provider: "mtgjson",
      precon_id: "simicpartners_cmm",
      code: "",
      release_date: "2023-08-04",
      source_url: "https://mtgjson.com/api/v5/decks/SimicPartners_CMM.json",
      fetched_at: "2026-12-19T00:00:00Z",
    }),
    "Based on simicpartners_cmm",
  );
});
