//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule providing strict closed typed specs,
//! exact-key validators, `schema_version >= 6` gating, and 5 focused unit tests
//! for two blocked lowering buckets mined from
//! `np_project_v6_wave7_final/results.jsonl` joined with
//! `corpus_enriched_jsonl` (77 shards):
//!
//! 1. `search requires untargeted library search with shuffle_after: true`
//!    - `results.jsonl`: 74 total findings (53 `blocked_native`, 21 `blocked_upstream`;
//!      all 74 finding-level `blocked_native`).
//!    - `corpus_enriched_jsonl`: 74 joined ability records across 12 templates and
//!      10 exact `effect_nodes` key sets:
//!        * 54x `partner-with-entry-search-v1` (`permanent.enter.self`, `battlefield`):
//!          `["count", "destination", "op", "optional", "searching_player", "selector", "shuffle_after", "zone"]`
//!          with `selector: {"names": [...]}` and `searching_player: "$target.0"`.
//!        *  4x `target-name-multizone-exile-v1` (`resolve`, `stack`, inner `schema_version: 19`):
//!          `["name_target", "op", "schema_version", "searching_player", "target_qualifier"]`
//!        *  1x `target-name-multizone-exile-v1` (`any_number: true`, inner `schema_version: 19`):
//!          `["any_number", "name_target", "op", "schema_version", "searching_player", "target_qualifier"]`
//!        *  4x untargeted land search paired with a targeted sibling op
//!          (3x `fixed-effect-clause-sequence-v1`, 1x `closed-effect-program-v1`):
//!          `["count", "destination", "enters_tapped_override", "op", "selector", "shuffle_after", "zone"]`
//!        *  4x targeted library exile (3x `targeted-fixed-library-exile-v1` v9,
//!          1x `targeted-private-library-exile-play-v1` v30):
//!          `["count", "destination", "library_player", "op", "optional", "reveal", "schema_version", "searching_player", "selector", "shuffle_after", "zone"]`
//!        *  2x opponent-split public search (`public-library-search-opponent-split-v31`,
//!          `public-library-distinct-search-opponent-split-v32`):
//!          `["count", "destination", "op", "public_search_chooser", "reveal", "schema_version", "selector", "shuffle_after", "zone"]`
//!        *  2x target creature name library search (`target-creature-name-library-search-v1`, v10):
//!          `["count", "destination", "name_target", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"]`
//!        *  1x target player basic land search (`fixed-target-player-basic-land-search-v21`, `activate`):
//!          `["count", "destination", "enters_tapped_override", "op", "reveal", "schema_version", "searching_player", "selector", "shuffle_after", "zone"]`
//!        *  1x paired-player private library search (`target-pair-private-library-search-v1`):
//!          `["op", "targeted_players", "targeted_search_round"]`
//!        *  1x all-player basic land search (`destroy-opposing-nonbasic-all-player-search-v1`, `activate`):
//!          `["all_player_basic_land_search", "op"]`
//!
//! 2. `unsupported spell body, timing or destination`
//!    - `results.jsonl`: 47 total findings (47 `blocked_native`).
//!    - `corpus_enriched_jsonl`: 47 joined ability records (all `kind: "spell"`,
//!      `active_zones: ["stack"]`, `event: "resolve"`):
//!        * 36x `runtime.destination == "exile"` (`terminal-spell-self-exile-v1`;
//!          6x also carry `first-resolution-recurring-copy-v1`, 2x also carry
//!          `spell-additional-cost-fixed-sacrifice-creature-v1`).
//!        *  9x `runtime.destination == "library"` + `terminal-spell-self-shuffle-v1`.
//!        *  2x `runtime.destination == "library"` + `terminal-spell-self-bottom-v1`.
//!
//! Hook sites (NOT applied in this zero-compile additive submodule):
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_search_library_ext;
//!    ```
//! 2. Search lowering dispatch in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `lower_search` (line ~4049) currently falls through to
//!      `crate::lowering::w9_land_search::lower_search_w9`.
//!    - `lower_search_base` (line ~4073) rejects `!targets.is_empty()`,
//!      `zone != "library"`, or `shuffle_after != true` with
//!      `"search requires untargeted library search with shuffle_after: true"`.
//!    - Gate and validate extended search nodes with
//!      `w8_search_library_ext::parse_search_library_ext(schema_version, map)`.
//! 3. Spell destination admission in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    - Lines ~1202-1215 currently reject any spell `ability.destination` other than
//!      `"graveyard"` (for `is_spell_form`) or `"battlefield"` (for permanents) with
//!      `"unsupported spell body, timing or destination"`.
//!    - Validate admitted terminal destinations via
//!      `w8_search_library_ext::parse_spell_destination(schema_version, active_zone, event, is_spell_form, destination, template_id)`.
//! 4. Historical gap record reference:
//!    - `rust/rules-runtime/src/game/lowering/w7_inst_flow_special.rs:105`.
//!
//! Runtime unlocks required outside this standalone submodule:
//! - Targeted/partner-with library search (`searching_player: "$target.0"`,
//!   `library_player: "$target.0"`, `selector.names`).
//! - Name-target multizone exile and creature-name library search (`name_target: "$target.0"`,
//!   optional `any_number`, `shuffle_before_placement`).
//! - Public search with opponent split (`public_search_chooser: "$target.0"`, `reveal: true`).
//! - Paired-player private library search (`targeted_players: "$targets"`, `targeted_search_round`).
//! - All-player basic land search (`all_player_basic_land_search: 1`).
//! - Untargeted land search coexistence when a sibling effect consumes the ability's targets.
//! - Spell terminal self-exile, self-shuffle-into-library, and self-bottom-of-library
//!   execution operations (`Zone::Exile`, `Zone::Library` shuffle/bottom).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero placeholder macros,
//! zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{
    BasicLandDestination, LandPlacement, LandSearch, LandSelector, LibraryInstruction,
    LibrarySelection,
};

use crate::lowering::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const MIN_SCHEMA_VERSION: u32 = 6;
pub(crate) const OP_SEARCH: &str = "search";

// ---------------------------------------------------------------------------
// Schema-v6 gating & exact-key helpers
// ---------------------------------------------------------------------------

pub(crate) fn require_schema_v6(schema_version: u32, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in expected {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "{label} missing required key {key:?}"
            )));
        }
    }
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "{label} has unexpected key {key:?}"
            )));
        }
    }
    Ok(())
}

fn exact_keys_match(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required key {key:?}")))
}

fn require_op_search(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let op = exact_str(require_field(map, "op", label)?, &format!("{label}.op"))?;
    if op != OP_SEARCH {
        return Err(LoweringError::native(format!(
            "{label}.op must be {OP_SEARCH:?} (got {op:?})"
        )));
    }
    Ok(())
}

fn require_zone_library(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let zone = exact_str(require_field(map, "zone", label)?, &format!("{label}.zone"))?;
    if zone != "library" {
        return Err(LoweringError::native(format!(
            "{label}.zone must be \"library\" (got {zone:?})"
        )));
    }
    Ok(())
}

fn require_shuffle_after_true(map: &Map<String, Value>, label: &str) -> LoweringResult<()> {
    let shuffle = exact_bool(
        require_field(map, "shuffle_after", label)?,
        &format!("{label}.shuffle_after"),
    )?;
    if !shuffle {
        return Err(LoweringError::native(format!(
            "{label}.shuffle_after must be true"
        )));
    }
    Ok(())
}

fn require_target_binding(value: &Value, expected: &str, label: &str) -> LoweringResult<String> {
    let s = exact_str(value, label)?;
    if s != expected {
        return Err(LoweringError::native(format!(
            "{label} must be {expected:?} (got {s:?})"
        )));
    }
    Ok(s.to_owned())
}

fn validate_card_type_names(values: Vec<&str>, label: &str) -> LoweringResult<Vec<String>> {
    if values.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    let mut out = Vec::with_capacity(values.len());
    for raw in values {
        if card_type_from_name(raw).is_none() {
            return Err(LoweringError::native(format!(
                "{label} contains unknown card type {raw:?}"
            )));
        }
        out.push(raw.to_owned());
    }
    Ok(out)
}

fn validate_nonempty_str_list(values: Vec<&str>, label: &str) -> LoweringResult<Vec<String>> {
    if values.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    let mut out = Vec::with_capacity(values.len());
    for raw in values {
        if raw.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "{label} must not contain empty or whitespace strings"
            )));
        }
        out.push(raw.to_owned());
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// Strict typed specs for extended library search
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchCountBounds {
    pub(crate) minimum: u16,
    pub(crate) maximum: u16,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SearchDestination {
    Hand,
    Battlefield,
    Exile,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchNamesSelector {
    pub(crate) names: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchSupertypesTypesSelector {
    pub(crate) supertypes: Vec<String>,
    pub(crate) types: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchSubtypesAnyTypesSelector {
    pub(crate) subtypes_any: Vec<String>,
    pub(crate) types: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchTypesAnySelector {
    pub(crate) types_any: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum SearchSelectorSpec {
    Empty,
    Names(SearchNamesSelector),
    SupertypesAndTypes(SearchSupertypesTypesSelector),
    SubtypesAnyAndTypes(SearchSubtypesAnyTypesSelector),
    TypesAny(SearchTypesAnySelector),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PartnerWithEntrySearchSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) optional: bool,
    pub(crate) searching_player: String,
    pub(crate) selector: SearchNamesSelector,
    pub(crate) shuffle_after: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetedSiblingLandSearchSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) enters_tapped_override: bool,
    pub(crate) selector: SearchSelectorSpec,
    pub(crate) shuffle_after: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetedLibraryExileSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) library_player: String,
    pub(crate) optional: bool,
    pub(crate) reveal: bool,
    pub(crate) schema_version: u32,
    pub(crate) searching_player: String,
    pub(crate) selector: SearchSelectorSpec,
    pub(crate) shuffle_after: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetNameMultizoneExileSpec {
    pub(crate) name_target: String,
    pub(crate) schema_version: u32,
    pub(crate) searching_player: String,
    pub(crate) target_qualifier: String,
    pub(crate) any_number: Option<bool>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PublicSearchOpponentSplitSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) public_search_chooser: String,
    pub(crate) reveal: bool,
    pub(crate) schema_version: u32,
    pub(crate) selector: SearchSelectorSpec,
    pub(crate) shuffle_after: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetCreatureNameSearchSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) name_target: String,
    pub(crate) reveal: bool,
    pub(crate) schema_version: u32,
    pub(crate) selector: SearchSelectorSpec,
    pub(crate) shuffle_after: bool,
    pub(crate) shuffle_before_placement: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetPlayerBasicLandSearchSpec {
    pub(crate) count: SearchCountBounds,
    pub(crate) destination: SearchDestination,
    pub(crate) enters_tapped_override: bool,
    pub(crate) reveal: bool,
    pub(crate) schema_version: u32,
    pub(crate) searching_player: String,
    pub(crate) selector: SearchSupertypesTypesSelector,
    pub(crate) shuffle_after: bool,
    pub(crate) zone: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetPairPrivateLibrarySearchSpec {
    pub(crate) targeted_players: String,
    pub(crate) targeted_search_round: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AllPlayerBasicLandSearchSpec {
    pub(crate) all_player_basic_land_search: u16,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum SearchLibraryExtSpec {
    PartnerWithEntrySearch(PartnerWithEntrySearchSpec),
    TargetedSiblingLandSearch(TargetedSiblingLandSearchSpec),
    TargetedLibraryExile(TargetedLibraryExileSpec),
    TargetNameMultizoneExile(TargetNameMultizoneExileSpec),
    PublicSearchOpponentSplit(PublicSearchOpponentSplitSpec),
    TargetCreatureNameSearch(TargetCreatureNameSearchSpec),
    TargetPlayerBasicLandSearch(TargetPlayerBasicLandSearchSpec),
    TargetPairPrivateLibrarySearch(TargetPairPrivateLibrarySearchSpec),
    AllPlayerBasicLandSearch(AllPlayerBasicLandSearchSpec),
}

// ---------------------------------------------------------------------------
// Strict typed specs for spell terminal destinations
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SpellTerminalDestination {
    Exile,
    LibraryShuffle,
    LibraryBottom,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpellDestinationSpec {
    pub(crate) active_zone: String,
    pub(crate) event: String,
    pub(crate) is_spell_form: bool,
    pub(crate) destination: SpellTerminalDestination,
    pub(crate) has_recurring_copy: bool,
    pub(crate) has_additional_sacrifice_cost: bool,
}

// ---------------------------------------------------------------------------
// Sub-object parsers
// ---------------------------------------------------------------------------

fn parse_count_bounds(value: &Value, label: &str) -> LoweringResult<SearchCountBounds> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    require_exact_map_keys(map, &["minimum", "maximum"], label)?;
    let minimum = exact_u16(&map["minimum"], &format!("{label}.minimum"))?;
    let maximum = exact_u16(&map["maximum"], &format!("{label}.maximum"))?;
    if minimum > maximum {
        return Err(LoweringError::native(format!(
            "{label}.minimum ({minimum}) exceeds maximum ({maximum})"
        )));
    }
    Ok(SearchCountBounds { minimum, maximum })
}

fn parse_destination(value: &Value, label: &str) -> LoweringResult<SearchDestination> {
    match exact_str(value, label)? {
        "hand" => Ok(SearchDestination::Hand),
        "battlefield" => Ok(SearchDestination::Battlefield),
        "exile" => Ok(SearchDestination::Exile),
        other => Err(LoweringError::native(format!(
            "{label} has unsupported destination {other:?}"
        ))),
    }
}

fn parse_selector(value: &Value, label: &str) -> LoweringResult<SearchSelectorSpec> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if map.is_empty() {
        return Ok(SearchSelectorSpec::Empty);
    }
    if exact_keys_match(map, &["names"]) {
        let names = validate_nonempty_str_list(
            exact_str_list(&map["names"], &format!("{label}.names"))?,
            &format!("{label}.names"),
        )?;
        return Ok(SearchSelectorSpec::Names(SearchNamesSelector { names }));
    }
    if exact_keys_match(map, &["supertypes", "types"]) {
        let supertypes = validate_nonempty_str_list(
            exact_str_list(&map["supertypes"], &format!("{label}.supertypes"))?,
            &format!("{label}.supertypes"),
        )?;
        let types = validate_card_type_names(
            exact_str_list(&map["types"], &format!("{label}.types"))?,
            &format!("{label}.types"),
        )?;
        return Ok(SearchSelectorSpec::SupertypesAndTypes(
            SearchSupertypesTypesSelector { supertypes, types },
        ));
    }
    if exact_keys_match(map, &["subtypes_any", "types"]) {
        let subtypes_any = validate_nonempty_str_list(
            exact_str_list(&map["subtypes_any"], &format!("{label}.subtypes_any"))?,
            &format!("{label}.subtypes_any"),
        )?;
        let types = validate_card_type_names(
            exact_str_list(&map["types"], &format!("{label}.types"))?,
            &format!("{label}.types"),
        )?;
        return Ok(SearchSelectorSpec::SubtypesAnyAndTypes(
            SearchSubtypesAnyTypesSelector {
                subtypes_any,
                types,
            },
        ));
    }
    if exact_keys_match(map, &["types_any"]) {
        let types_any = validate_card_type_names(
            exact_str_list(&map["types_any"], &format!("{label}.types_any"))?,
            &format!("{label}.types_any"),
        )?;
        return Ok(SearchSelectorSpec::TypesAny(SearchTypesAnySelector {
            types_any,
        }));
    }
    Err(LoweringError::native(format!(
        "{label} has unsupported selector key set"
    )))
}

// ---------------------------------------------------------------------------
// Exact-key parser for extended `search` effect nodes
// ---------------------------------------------------------------------------

pub(crate) fn parse_search_library_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<SearchLibraryExtSpec> {
    const LABEL: &str = "search_library_ext";
    require_schema_v6(schema_version, LABEL)?;
    require_op_search(map, LABEL)?;

    // 1. partner-with-entry-search-v1 (54x)
    const K_PARTNER: &[&str] = &[
        "count",
        "destination",
        "op",
        "optional",
        "searching_player",
        "selector",
        "shuffle_after",
        "zone",
    ];
    if exact_keys_match(map, K_PARTNER) {
        require_exact_map_keys(map, K_PARTNER, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let count = parse_count_bounds(&map["count"], "search.count")?;
        if count.minimum != 0 || count.maximum != 1 {
            return Err(LoweringError::native(
                "partner-with search count must be 0..=1",
            ));
        }
        let destination = parse_destination(&map["destination"], "search.destination")?;
        if destination != SearchDestination::Hand {
            return Err(LoweringError::native(
                "partner-with search destination must be \"hand\"",
            ));
        }
        let optional = exact_bool(&map["optional"], "search.optional")?;
        let searching_player = require_target_binding(
            &map["searching_player"],
            "$target.0",
            "search.searching_player",
        )?;
        let selector = match parse_selector(&map["selector"], "search.selector")? {
            SearchSelectorSpec::Names(sel) => sel,
            _ => {
                return Err(LoweringError::native(
                    "partner-with search requires selector {\"names\": [...]}",
                ));
            }
        };
        return Ok(SearchLibraryExtSpec::PartnerWithEntrySearch(
            PartnerWithEntrySearchSpec {
                count,
                destination,
                optional,
                searching_player,
                selector,
                shuffle_after: true,
                zone: "library".to_owned(),
            },
        ));
    }

    // 2. Untargeted land search paired with a targeted sibling op (4x)
    const K_SIBLING_LAND: &[&str] = &[
        "count",
        "destination",
        "enters_tapped_override",
        "op",
        "selector",
        "shuffle_after",
        "zone",
    ];
    if exact_keys_match(map, K_SIBLING_LAND) {
        require_exact_map_keys(map, K_SIBLING_LAND, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let count = parse_count_bounds(&map["count"], "search.count")?;
        let destination = parse_destination(&map["destination"], "search.destination")?;
        let enters_tapped_override = exact_bool(
            &map["enters_tapped_override"],
            "search.enters_tapped_override",
        )?;
        let selector = parse_selector(&map["selector"], "search.selector")?;
        match &selector {
            SearchSelectorSpec::SupertypesAndTypes(_)
            | SearchSelectorSpec::SubtypesAnyAndTypes(_) => {}
            _ => {
                return Err(LoweringError::native(
                    "targeted-sibling land search requires supertypes/subtypes_any + types selector",
                ));
            }
        }
        return Ok(SearchLibraryExtSpec::TargetedSiblingLandSearch(
            TargetedSiblingLandSearchSpec {
                count,
                destination,
                enters_tapped_override,
                selector,
                shuffle_after: true,
                zone: "library".to_owned(),
            },
        ));
    }

    // 3. Targeted library exile (4x: Extract, Jester's Cap, Bitter Ordeal, Praetor's Grasp)
    const K_TARGETED_EXILE: &[&str] = &[
        "count",
        "destination",
        "library_player",
        "op",
        "optional",
        "reveal",
        "schema_version",
        "searching_player",
        "selector",
        "shuffle_after",
        "zone",
    ];
    if exact_keys_match(map, K_TARGETED_EXILE) {
        require_exact_map_keys(map, K_TARGETED_EXILE, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let inner_sv = exact_u32(&map["schema_version"], "search.schema_version")?;
        if !matches!(inner_sv, 9 | 30) {
            return Err(LoweringError::native(format!(
                "targeted library exile requires inner schema_version 9 or 30 (got {inner_sv})"
            )));
        }
        let destination = parse_destination(&map["destination"], "search.destination")?;
        if destination != SearchDestination::Exile {
            return Err(LoweringError::native(
                "targeted library exile destination must be \"exile\"",
            ));
        }
        let count = parse_count_bounds(&map["count"], "search.count")?;
        let library_player =
            require_target_binding(&map["library_player"], "$target.0", "search.library_player")?;
        let searching_player = require_target_binding(
            &map["searching_player"],
            "$controller",
            "search.searching_player",
        )?;
        let optional = exact_bool(&map["optional"], "search.optional")?;
        let reveal = exact_bool(&map["reveal"], "search.reveal")?;
        let selector = parse_selector(&map["selector"], "search.selector")?;
        return Ok(SearchLibraryExtSpec::TargetedLibraryExile(
            TargetedLibraryExileSpec {
                count,
                destination,
                library_player,
                optional,
                reveal,
                schema_version: inner_sv,
                searching_player,
                selector,
                shuffle_after: true,
                zone: "library".to_owned(),
            },
        ));
    }

    // 4. Target name multizone exile (5x: 4x base, 1x with any_number)
    const K_NAME_EXILE: &[&str] = &[
        "name_target",
        "op",
        "schema_version",
        "searching_player",
        "target_qualifier",
    ];
    const K_NAME_EXILE_ANY: &[&str] = &[
        "any_number",
        "name_target",
        "op",
        "schema_version",
        "searching_player",
        "target_qualifier",
    ];
    if exact_keys_match(map, K_NAME_EXILE) || exact_keys_match(map, K_NAME_EXILE_ANY) {
        let any_number = if map.contains_key("any_number") {
            require_exact_map_keys(map, K_NAME_EXILE_ANY, LABEL)?;
            Some(exact_bool(&map["any_number"], "search.any_number")?)
        } else {
            require_exact_map_keys(map, K_NAME_EXILE, LABEL)?;
            None
        };
        let inner_sv = exact_u32(&map["schema_version"], "search.schema_version")?;
        if inner_sv != 19 {
            return Err(LoweringError::native(format!(
                "target-name multizone exile requires inner schema_version 19 (got {inner_sv})"
            )));
        }
        let name_target =
            require_target_binding(&map["name_target"], "$target.0", "search.name_target")?;
        let searching_player = require_target_binding(
            &map["searching_player"],
            "$controller",
            "search.searching_player",
        )?;
        let target_qualifier =
            exact_nonempty_str(&map["target_qualifier"], "search.target_qualifier")?.to_owned();
        return Ok(SearchLibraryExtSpec::TargetNameMultizoneExile(
            TargetNameMultizoneExileSpec {
                name_target,
                schema_version: inner_sv,
                searching_player,
                target_qualifier,
                any_number,
            },
        ));
    }

    // 5. Public library search with opponent split (2x: v31 Intuition, v32 Gifts Ungiven)
    const K_OPPONENT_SPLIT: &[&str] = &[
        "count",
        "destination",
        "op",
        "public_search_chooser",
        "reveal",
        "schema_version",
        "selector",
        "shuffle_after",
        "zone",
    ];
    if exact_keys_match(map, K_OPPONENT_SPLIT) {
        require_exact_map_keys(map, K_OPPONENT_SPLIT, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let inner_sv = exact_u32(&map["schema_version"], "search.schema_version")?;
        if !matches!(inner_sv, 31 | 32) {
            return Err(LoweringError::native(format!(
                "public opponent-split search requires inner schema_version 31 or 32 (got {inner_sv})"
            )));
        }
        let count = parse_count_bounds(&map["count"], "search.count")?;
        let destination = parse_destination(&map["destination"], "search.destination")?;
        let public_search_chooser = require_target_binding(
            &map["public_search_chooser"],
            "$target.0",
            "search.public_search_chooser",
        )?;
        let reveal = exact_bool(&map["reveal"], "search.reveal")?;
        if !reveal {
            return Err(LoweringError::native(
                "public opponent-split search requires reveal: true",
            ));
        }
        let selector = parse_selector(&map["selector"], "search.selector")?;
        return Ok(SearchLibraryExtSpec::PublicSearchOpponentSplit(
            PublicSearchOpponentSplitSpec {
                count,
                destination,
                public_search_chooser,
                reveal,
                schema_version: inner_sv,
                selector,
                shuffle_after: true,
                zone: "library".to_owned(),
            },
        ));
    }

    // 6. Target creature name library search (2x: Pack Hunt, Bifurcate)
    const K_CREATURE_NAME: &[&str] = &[
        "count",
        "destination",
        "name_target",
        "op",
        "reveal",
        "schema_version",
        "selector",
        "shuffle_after",
        "shuffle_before_placement",
        "zone",
    ];
    if exact_keys_match(map, K_CREATURE_NAME) {
        require_exact_map_keys(map, K_CREATURE_NAME, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let inner_sv = exact_u32(&map["schema_version"], "search.schema_version")?;
        if inner_sv != 10 {
            return Err(LoweringError::native(format!(
                "target-creature-name search requires inner schema_version 10 (got {inner_sv})"
            )));
        }
        let count = parse_count_bounds(&map["count"], "search.count")?;
        let destination = parse_destination(&map["destination"], "search.destination")?;
        let name_target =
            require_target_binding(&map["name_target"], "$target.0", "search.name_target")?;
        let reveal = exact_bool(&map["reveal"], "search.reveal")?;
        let shuffle_before_placement = exact_bool(
            &map["shuffle_before_placement"],
            "search.shuffle_before_placement",
        )?;
        let selector = parse_selector(&map["selector"], "search.selector")?;
        return Ok(SearchLibraryExtSpec::TargetCreatureNameSearch(
            TargetCreatureNameSearchSpec {
                count,
                destination,
                name_target,
                reveal,
                schema_version: inner_sv,
                selector,
                shuffle_after: true,
                shuffle_before_placement,
                zone: "library".to_owned(),
            },
        ));
    }

    // 7. Target player basic land search (1x: Fertilid, v21)
    const K_TARGET_PLAYER_BASIC: &[&str] = &[
        "count",
        "destination",
        "enters_tapped_override",
        "op",
        "reveal",
        "schema_version",
        "searching_player",
        "selector",
        "shuffle_after",
        "zone",
    ];
    if exact_keys_match(map, K_TARGET_PLAYER_BASIC) {
        require_exact_map_keys(map, K_TARGET_PLAYER_BASIC, LABEL)?;
        require_zone_library(map, LABEL)?;
        require_shuffle_after_true(map, LABEL)?;
        let inner_sv = exact_u32(&map["schema_version"], "search.schema_version")?;
        if inner_sv != 21 {
            return Err(LoweringError::native(format!(
                "target-player basic land search requires inner schema_version 21 (got {inner_sv})"
            )));
        }
        let count = parse_count_bounds(&map["count"], "search.count")?;
        let destination = parse_destination(&map["destination"], "search.destination")?;
        let enters_tapped_override = exact_bool(
            &map["enters_tapped_override"],
            "search.enters_tapped_override",
        )?;
        let reveal = exact_bool(&map["reveal"], "search.reveal")?;
        let searching_player = require_target_binding(
            &map["searching_player"],
            "$target.0",
            "search.searching_player",
        )?;
        let selector = match parse_selector(&map["selector"], "search.selector")? {
            SearchSelectorSpec::SupertypesAndTypes(sel) => sel,
            _ => {
                return Err(LoweringError::native(
                    "target-player basic land search requires supertypes+types selector",
                ));
            }
        };
        return Ok(SearchLibraryExtSpec::TargetPlayerBasicLandSearch(
            TargetPlayerBasicLandSearchSpec {
                count,
                destination,
                enters_tapped_override,
                reveal,
                schema_version: inner_sv,
                searching_player,
                selector,
                shuffle_after: true,
                zone: "library".to_owned(),
            },
        ));
    }

    // 8. Paired-player private library search (1x: Scheming Symmetry)
    const K_TARGET_PAIR: &[&str] = &["op", "targeted_players", "targeted_search_round"];
    if exact_keys_match(map, K_TARGET_PAIR) {
        require_exact_map_keys(map, K_TARGET_PAIR, LABEL)?;
        let targeted_players = require_target_binding(
            &map["targeted_players"],
            "$targets",
            "search.targeted_players",
        )?;
        let targeted_search_round = exact_u16(
            &map["targeted_search_round"],
            "search.targeted_search_round",
        )?;
        if targeted_search_round == 0 {
            return Err(LoweringError::native(
                "search.targeted_search_round must be >= 1",
            ));
        }
        return Ok(SearchLibraryExtSpec::TargetPairPrivateLibrarySearch(
            TargetPairPrivateLibrarySearchSpec {
                targeted_players,
                targeted_search_round,
            },
        ));
    }

    // 9. All-player basic land search (1x: Field of Ruin)
    const K_ALL_PLAYER_BASIC: &[&str] = &["all_player_basic_land_search", "op"];
    if exact_keys_match(map, K_ALL_PLAYER_BASIC) {
        require_exact_map_keys(map, K_ALL_PLAYER_BASIC, LABEL)?;
        let count = exact_u16(
            &map["all_player_basic_land_search"],
            "search.all_player_basic_land_search",
        )?;
        if count == 0 {
            return Err(LoweringError::native(
                "search.all_player_basic_land_search must be >= 1",
            ));
        }
        return Ok(SearchLibraryExtSpec::AllPlayerBasicLandSearch(
            AllPlayerBasicLandSearchSpec {
                all_player_basic_land_search: count,
            },
        ));
    }

    Err(LoweringError::native(
        "search shape does not match any closed w8_search_library_ext contract",
    ))
}

/// Lower an untargeted land search paired with a targeted sibling op onto
/// existing `np-rules-native` `Operation::Library` variants.
///
/// Covers 5/5 solo Commander-legal cards blocked solely because their ability
/// carries targets consumed by a sibling effect (`Mwonvuli Acid-Moss`,
/// `Deathsprout`, `Proctor's Gaze`, `Frenzied Tilling`, `Exploding Borders`).
pub(crate) fn lower_partner_with_entry_search(
    schema_version: u32,
    map: &Map<String, Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
) -> LoweringResult<Operation> {
    let SearchLibraryExtSpec::PartnerWithEntrySearch(spec) =
        parse_search_library_ext(schema_version, map)?
    else {
        return Err(LoweringError::native(
            "search node is not a partner-with entry search representable in np-rules-native",
        ));
    };
    if !matches!(
        targets,
        [_np_rules_native::game::artifacts::TargetRequirement::Player
            | _np_rules_native::game::artifacts::TargetRequirement::OpponentPlayer]
    ) || spec.selector.names.len() != 1
    {
        return Err(LoweringError::native(
            "partner-with entry search requires one player or opponent target and one exact card name",
        ));
    }
    Ok(Operation::SearchTargetNamedLibrary {
        slot: 0,
        name: spec.selector.names[0].clone(),
        optional: spec.optional,
    })
}

pub(crate) fn lower_targeted_sibling_land_search(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let SearchLibraryExtSpec::TargetedSiblingLandSearch(spec) =
        parse_search_library_ext(schema_version, map)?
    else {
        return Err(LoweringError::native(
            "search node is not an untargeted sibling land search representable in np-rules-native",
        ));
    };
    if spec.count.minimum != 1 || spec.count.maximum != 1 {
        return Err(LoweringError::native(
            "targeted-sibling land search lowering requires count 1..=1",
        ));
    }
    if spec.destination != SearchDestination::Battlefield {
        return Err(LoweringError::native(
            "targeted-sibling land search lowering requires destination \"battlefield\"",
        ));
    }
    if !spec.enters_tapped_override {
        return Err(LoweringError::native(
            "targeted-sibling land search lowering requires enters_tapped_override: true",
        ));
    }
    match &spec.selector {
        SearchSelectorSpec::SupertypesAndTypes(sel)
            if sel.supertypes.len() == 1
                && sel.supertypes[0] == "basic"
                && sel.types.len() == 1
                && sel.types[0] == "land" =>
        {
            Ok(Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::BattlefieldTapped,
                },
            })
        }
        SearchSelectorSpec::SubtypesAnyAndTypes(sel)
            if sel.types.len() == 1 && sel.types[0] == "land" && sel.subtypes_any.len() == 1 =>
        {
            let selector = match sel.subtypes_any[0].as_str() {
                "forest" => LandSelector::Forest,
                "plains" => LandSelector::Plains,
                "island" => LandSelector::Island,
                "swamp" => LandSelector::Swamp,
                "mountain" => LandSelector::Mountain,
                other => {
                    return Err(LoweringError::native(format!(
                        "targeted-sibling land search subtype {other:?} is outside admitted LandSelector variants"
                    )));
                }
            };
            Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector,
                            placement: LandPlacement::BattlefieldTapped,
                        },
                    },
                },
            })
        }
        _ => Err(LoweringError::native(
            "targeted-sibling land search selector is outside admitted np-rules-native land selectors",
        )),
    }
}

// ---------------------------------------------------------------------------
// Strict validator for terminal spell destinations
// ---------------------------------------------------------------------------

pub(crate) fn parse_spell_destination(
    schema_version: u32,
    active_zone: &str,
    event: &str,
    is_spell_form: bool,
    destination: &str,
    template_id: &str,
) -> LoweringResult<SpellDestinationSpec> {
    const LABEL: &str = "spell_destination_ext";
    require_schema_v6(schema_version, LABEL)?;
    if !is_spell_form {
        return Err(LoweringError::native(
            "non-spell permanent cards cannot use terminal spell exile/library destinations",
        ));
    }
    if active_zone != "stack" || event != "resolve" {
        return Err(LoweringError::native(format!(
            "spell destination requires active_zone=\"stack\" and event=\"resolve\" (got {active_zone:?}, {event:?})"
        )));
    }
    if template_id.trim().is_empty() {
        return Err(LoweringError::native(
            "spell destination requires a non-empty template_id",
        ));
    }

    let term = match destination {
        "exile" if template_id.contains("terminal-spell-self-exile-v1") => {
            SpellTerminalDestination::Exile
        }
        "library" if template_id.contains("terminal-spell-self-shuffle-v1") => {
            SpellTerminalDestination::LibraryShuffle
        }
        "library" if template_id.contains("terminal-spell-self-bottom-v1") => {
            SpellTerminalDestination::LibraryBottom
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported spell terminal destination {other:?} for template {template_id:?}"
            )));
        }
    };

    Ok(SpellDestinationSpec {
        active_zone: active_zone.to_owned(),
        event: event.to_owned(),
        is_spell_form,
        destination: term,
        has_recurring_copy: template_id.contains("first-resolution-recurring-copy-v1"),
        has_additional_sacrifice_cost: template_id
            .contains("spell-additional-cost-fixed-sacrifice-creature-v1"),
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_obj(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("expected JSON object")
    }

    #[test]
    fn schema_version_gate_rejects_pre_v6() {
        let partner = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(parse_search_library_ext(5, as_obj(&partner)).is_err());
        assert!(parse_search_library_ext(6, as_obj(&partner)).is_ok());

        assert!(
            parse_spell_destination(
                5,
                "stack",
                "resolve",
                true,
                "exile",
                "terminal-spell-self-exile-v1+fixed-extra-turn-after-current-v1",
            )
            .is_err()
        );
    }

    #[test]
    fn partner_with_entry_search_accepts_exact_shape_and_rejects_drift() {
        let ok = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library"
        });
        let parsed = parse_search_library_ext(6, as_obj(&ok)).unwrap();
        assert!(matches!(
            parsed,
            SearchLibraryExtSpec::PartnerWithEntrySearch(_)
        ));

        let extra_key = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library",
            "unexpected": true
        });
        assert!(parse_search_library_ext(6, as_obj(&extra_key)).is_err());

        let bad_shuffle = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": false,
            "zone": "library"
        });
        assert!(parse_search_library_ext(6, as_obj(&bad_shuffle)).is_err());
    }

    #[test]
    fn targeted_and_named_library_search_variants_validate_strictly() {
        let exile_v9 = json!({
            "count": {"minimum": 3, "maximum": 3},
            "destination": "exile",
            "library_player": "$target.0",
            "op": "search",
            "optional": false,
            "reveal": false,
            "schema_version": 9,
            "searching_player": "$controller",
            "selector": {},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&exile_v9)).unwrap(),
            SearchLibraryExtSpec::TargetedLibraryExile(_)
        ));

        let name_exile_any = json!({
            "any_number": true,
            "name_target": "$target.0",
            "op": "search",
            "schema_version": 19,
            "searching_player": "$controller",
            "target_qualifier": "nonbasic land"
        });
        let parsed_name = parse_search_library_ext(6, as_obj(&name_exile_any)).unwrap();
        assert!(matches!(
            parsed_name,
            SearchLibraryExtSpec::TargetNameMultizoneExile(TargetNameMultizoneExileSpec {
                any_number: Some(true),
                ..
            })
        ));

        let opp_split = json!({
            "count": {"minimum": 0, "maximum": 4},
            "destination": "hand",
            "op": "search",
            "public_search_chooser": "$target.0",
            "reveal": true,
            "schema_version": 32,
            "selector": {},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&opp_split)).unwrap(),
            SearchLibraryExtSpec::PublicSearchOpponentSplit(_)
        ));
    }

    #[test]
    fn targeted_sibling_and_special_search_variants_validate_strictly() {
        let sibling_land = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"subtypes_any": ["forest"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&sibling_land)).unwrap(),
            SearchLibraryExtSpec::TargetedSiblingLandSearch(_)
        ));

        let target_player_basic = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "reveal": false,
            "schema_version": 21,
            "searching_player": "$target.0",
            "selector": {"supertypes": ["basic"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&target_player_basic)).unwrap(),
            SearchLibraryExtSpec::TargetPlayerBasicLandSearch(_)
        ));

        let target_pair = json!({
            "op": "search",
            "targeted_players": "$targets",
            "targeted_search_round": 1
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&target_pair)).unwrap(),
            SearchLibraryExtSpec::TargetPairPrivateLibrarySearch(_)
        ));

        let all_player = json!({
            "all_player_basic_land_search": 1,
            "op": "search"
        });
        assert!(matches!(
            parse_search_library_ext(6, as_obj(&all_player)).unwrap(),
            SearchLibraryExtSpec::AllPlayerBasicLandSearch(_)
        ));
    }

    #[test]
    fn spell_terminal_destination_accepts_exile_shuffle_bottom_and_rejects_invalid() {
        let exile = parse_spell_destination(
            6,
            "stack",
            "resolve",
            true,
            "exile",
            "first-resolution-recurring-copy-v1+terminal-spell-self-exile-v1+target-player-creature-copy-v1",
        )
        .unwrap();
        assert_eq!(exile.destination, SpellTerminalDestination::Exile);
        assert!(exile.has_recurring_copy);
        assert!(!exile.has_additional_sacrifice_cost);

        let shuffle = parse_spell_destination(
            6,
            "stack",
            "resolve",
            true,
            "library",
            "terminal-spell-self-shuffle-v1+draw-target-player-v1",
        )
        .unwrap();
        assert_eq!(
            shuffle.destination,
            SpellTerminalDestination::LibraryShuffle
        );

        let bottom = parse_spell_destination(
            6,
            "stack",
            "resolve",
            true,
            "library",
            "terminal-spell-self-bottom-v1+gain-life-controller-v1",
        )
        .unwrap();
        assert_eq!(bottom.destination, SpellTerminalDestination::LibraryBottom);

        assert!(
            parse_spell_destination(
                6,
                "stack",
                "resolve",
                false,
                "exile",
                "terminal-spell-self-exile-v1",
            )
            .is_err()
        );
        assert!(
            parse_spell_destination(
                6,
                "battlefield",
                "resolve",
                true,
                "library",
                "terminal-spell-self-shuffle-v1",
            )
            .is_err()
        );
        assert!(
            parse_spell_destination(
                6,
                "stack",
                "resolve",
                true,
                "library",
                "terminal-spell-self-exile-v1",
            )
            .is_err()
        );
    }

    #[test]
    fn targeted_sibling_land_search_lowers_basic_and_subtype_and_fails_closed() {
        let basic = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"supertypes": ["basic"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert_eq!(
            lower_targeted_sibling_land_search(6, as_obj(&basic)).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::BattlefieldTapped,
                },
            }
        );

        let forest = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"subtypes_any": ["forest"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert_eq!(
            lower_targeted_sibling_land_search(6, as_obj(&forest)).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLand {
                        search: LandSearch {
                            selector: LandSelector::Forest,
                            placement: LandPlacement::BattlefieldTapped,
                        },
                    },
                },
            }
        );

        // Pre-v6 rejected.
        assert!(lower_targeted_sibling_land_search(5, as_obj(&basic)).is_err());

        // Untapped rejected.
        let untapped = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": false,
            "op": "search",
            "selector": {"supertypes": ["basic"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(lower_targeted_sibling_land_search(6, as_obj(&untapped)).is_err());

        // Unknown subtype rejected.
        let unknown_sub = json!({
            "count": {"minimum": 1, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"subtypes_any": ["gate"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(lower_targeted_sibling_land_search(6, as_obj(&unknown_sub)).is_err());

        // Wrong count / destination rejected.
        let bad_count = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "battlefield",
            "enters_tapped_override": true,
            "op": "search",
            "selector": {"supertypes": ["basic"], "types": ["land"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(lower_targeted_sibling_land_search(6, as_obj(&bad_count)).is_err());

        // Non-sibling variant (partner-with) fails closed.
        let partner = json!({
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "op": "search",
            "optional": true,
            "searching_player": "$target.0",
            "selector": {"names": ["Ley Weaver"]},
            "shuffle_after": true,
            "zone": "library"
        });
        assert!(lower_targeted_sibling_land_search(6, as_obj(&partner)).is_err());
    }
}
