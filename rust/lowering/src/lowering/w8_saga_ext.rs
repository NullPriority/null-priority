//! W8_HOOKLIST:
//! Additive Wave 8F zero-compile submodule for Saga (CR 714) extension specs,
//! strict JSON validators, and typed gap taxonomy covering all 230 blocked Saga
//! cards (of `saga_total: 251`) audited across
//! `np_project_v6_wave7_final/results.jsonl` and `corpus_enriched_jsonl` (77 shards).
//!
//! Corpus audit summary (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//! - `saga_total`: 251 (251 matched in `results.jsonl`, 0 missing)
//! - `lowered`: 21 (all `layout == "saga"`)
//! - `blocked_total`: 230
//!   * `blocked_native`: 127 (83 `layout == "saga"`, 44 `layout == "transform"`)
//!   * `blocked_upstream`: 103 (101 `layout == "saga"`, 2 `layout == "normal"`:
//!     `The Many Deeds of Belzenlok`, `Night of the Flying Merfolk`)
//! - Program `schema_version` in `corpus_enriched_jsonl`: 251 at `2` (lowered under runtime schema-v6)
//! - Chapter trigger events across corpus:
//!   * `saga.chapter.1`: 185, `saga.chapter.2`: 175, `saga.chapter.3`: 162,
//!     `saga.chapter.4`: 27, `saga.chapter.5`: 3, `saga.chapter.6`: 2
//!   * Combined chapter event `saga.chapter.1_2`: 1 (`Death in Heaven`, `trigger:front:n2`)
//! - `blocked_native` (127) breakdown by gap category:
//!   * `44` `transform_saga_dfc` (double-faced `layout == "transform"` secondary-face lowering)
//!   * `28` `other_native_lowering_gap` (miscellaneous single-card native lowering gaps)
//!   * `10` `card_specific_legacy_opcode` (`p2_b2_*` / `p2_b4_*` legacy chapter opcodes)
//!   * `10` `read_ahead_entry_choice` (CR 702.155 / CR 714.3b Slice B `replacement.entry.read-ahead.v1`)
//!   * ` 9` `other_unsupported_opcode`
//!   * ` 6` `place_counters_on_targets` (`up_to` / `maximum_targets=2`)
//!   * ` 5` `delayed_trigger_watcher`
//!   * ` 3` `source_zone_object_modifier` (`$source.zone_object`)
//!   * ` 2` `creature_power_damage`
//!   * ` 2` `fixed_hand_inspection` (covered in `w8_hand_inspection`)
//!   * ` 2` `grant_ability_fragment`
//!   * ` 2` `public_quantity_battlefield`
//!   * ` 1` `brynhildr_exile_top_for_lore_turn` (`Summon: Brynhildr`)
//!   * ` 1` `grant_saga_creature_cohort` (`Song of Freyalise`, also `Age of Ultron` ch.3)
//!   * ` 1` `linked_saga_library_phase` (`The Creation of Avacyn`, 4 phase ops)
//!   * ` 1` `saga_treasure_threshold_sacrifice` (`The Misty Mountains Cold`, 4 ch. ops)
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_saga_ext;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/`:
//!    - `saga.rs` (`validate_saga_layout_header` / `reject_read_ahead`):
//!      Route Slice B Read Ahead entry-choice lowering through
//!      `w8_saga_ext::parse_read_ahead_entry_spec` once `EntryRule` supports player chapter choice.
//!    - `triggers.rs` (chapter dispatch):
//!      Route combined `saga.chapter.<A>_<B>` events through
//!      `w8_saga_ext::parse_combined_chapter_spec` and expand via
//!      `saga::expand_multi_chapter_ability`.
//!    - `instructions.rs` (`OPCODE_TABLE` / `search` / `return_linked_exiled_objects`):
//!      * Validate `"grant_saga_creature_cohort"` via `w8_saga_ext::parse_grant_saga_creature_cohort`.
//!      * Validate `"linked_saga_library_phase"` riders via `w8_saga_ext::parse_linked_saga_library_op`.
//!      * Validate `"saga_treasure_threshold_sacrifice"` via `w8_saga_ext::parse_saga_treasure_threshold_sacrifice`.
//!      * Validate `"brynhildr_exile_top_for_lore_turn"` via `w8_saga_ext::parse_brynhildr_exile_top_for_lore_turn`.
//!
//! 3. Zero modifications to existing files, zero `todo!()`/`unimplemented!()`,
//!    zero card-name dispatch, zero silent fallbacks.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list, exact_u32, has_exact_keys,
};
use super::saga::{
    READ_AHEAD_HANDLER_ID, READ_AHEAD_RULE_ID, SAGA_LORE_COUNTER,
    parse_combined_saga_chapter_event as saga_parse_combined_chapter, parse_read_ahead_handler,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub const MIN_SAGA_EXT_SCHEMA_VERSION: u16 = 6;

pub const OP_SEARCH: &str = "search";
pub const OP_RETURN_LINKED_EXILED_OBJECTS: &str = "return_linked_exiled_objects";
pub const OP_GRANT_SAGA_CREATURE_COHORT: &str = "grant_saga_creature_cohort";
pub const OP_SAGA_TREASURE_THRESHOLD_SACRIFICE: &str = "saga_treasure_threshold_sacrifice";
pub const OP_BRYNHILDR_EXILE_TOP_FOR_LORE_TURN: &str = "brynhildr_exile_top_for_lore_turn";

pub const SAGA_WAVE7_TOTAL: usize = 251;
pub const SAGA_WAVE7_LOWERED: usize = 21;
pub const SAGA_WAVE7_BLOCKED_NATIVE: usize = 127;
pub const SAGA_WAVE7_BLOCKED_UPSTREAM: usize = 103;

const LINKED_SEARCH_KEYS: &[&str] = &[
    "count",
    "destination",
    "linked_saga_library_phase",
    "op",
    "reveal",
    "schema_version",
    "selector",
    "shuffle_after",
    "zone",
];
const LINKED_RETURN_KEYS: &[&str] = &["linked_saga_library_phase", "op", "schema_version"];
const LINKED_COUNT_KEYS: &[&str] = &["maximum", "minimum"];

const COHORT_V1_FRAGMENT_KEYS: &[&str] = &[
    "duration",
    "fragment",
    "op",
    "player",
    "query",
    "schema_version",
];
const COHORT_COUNTER_KEYWORDS_KEYS: &[&str] = &[
    "counter",
    "duration",
    "keywords",
    "op",
    "player",
    "query",
    "schema_version",
];
const COHORT_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const COHORT_ACTIVATED_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "mana",
    "mana_ability",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
];

const THRESHOLD_SAC_KEYS: &[&str] = &["op", "player", "schema_version"];
const BRYNHILDR_KEYS: &[&str] = &["op", "player", "schema_version"];

// ---------------------------------------------------------------------------
// Gap taxonomy (Wave 7 final audit)
// ---------------------------------------------------------------------------

/// Closed taxonomy of Saga blocking categories observed in `np_project_v6_wave7_final/results.jsonl`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SagaGapCategory {
    TransformSagaDfc,
    ReadAheadEntryChoice,
    GrantSagaCreatureCohort,
    LinkedSagaLibraryPhase,
    SagaTreasureThresholdSacrifice,
    BrynhildrExileTopForLoreTurn,
    PlaceCountersOnTargets,
    DelayedTriggerWatcher,
    SourceZoneObjectModifier,
    CreaturePowerDamage,
    FixedHandInspection,
    GrantAbilityFragment,
    PublicQuantityBattlefield,
    CardSpecificLegacyOpcode,
    OtherUnsupportedOpcode,
    OtherNativeLoweringGap,
    UpstreamResidual,
}

impl SagaGapCategory {
    /// Whether this category represents a native Rust lowering/runtime gap
    /// rather than an upstream compiler residual.
    pub const fn is_native_gap(self) -> bool {
        !matches!(self, Self::UpstreamResidual)
    }

    /// Exact wave-7 blocked card count for this category.
    pub const fn wave7_count(self) -> usize {
        match self {
            Self::TransformSagaDfc => 44,
            Self::OtherNativeLoweringGap => 28,
            Self::CardSpecificLegacyOpcode => 10,
            Self::ReadAheadEntryChoice => 10,
            Self::OtherUnsupportedOpcode => 9,
            Self::PlaceCountersOnTargets => 6,
            Self::DelayedTriggerWatcher => 5,
            Self::SourceZoneObjectModifier => 3,
            Self::CreaturePowerDamage => 2,
            Self::FixedHandInspection => 2,
            Self::GrantAbilityFragment => 2,
            Self::PublicQuantityBattlefield => 2,
            Self::BrynhildrExileTopForLoreTurn => 1,
            Self::GrantSagaCreatureCohort => 1,
            Self::LinkedSagaLibraryPhase => 1,
            Self::SagaTreasureThresholdSacrifice => 1,
            Self::UpstreamResidual => 103,
        }
    }
}

/// Ordered list of all 16 native blocking categories in `np_project_v6_wave7_final/results.jsonl`.
pub const SAGA_NATIVE_GAP_CATEGORIES: &[SagaGapCategory] = &[
    SagaGapCategory::TransformSagaDfc,
    SagaGapCategory::OtherNativeLoweringGap,
    SagaGapCategory::CardSpecificLegacyOpcode,
    SagaGapCategory::ReadAheadEntryChoice,
    SagaGapCategory::OtherUnsupportedOpcode,
    SagaGapCategory::PlaceCountersOnTargets,
    SagaGapCategory::DelayedTriggerWatcher,
    SagaGapCategory::SourceZoneObjectModifier,
    SagaGapCategory::CreaturePowerDamage,
    SagaGapCategory::FixedHandInspection,
    SagaGapCategory::GrantAbilityFragment,
    SagaGapCategory::PublicQuantityBattlefield,
    SagaGapCategory::BrynhildrExileTopForLoreTurn,
    SagaGapCategory::GrantSagaCreatureCohort,
    SagaGapCategory::LinkedSagaLibraryPhase,
    SagaGapCategory::SagaTreasureThresholdSacrifice,
];

/// Returns the sum of all native gap counts (must equal `SAGA_WAVE7_BLOCKED_NATIVE == 127`).
pub fn wave7_native_gap_total() -> usize {
    SAGA_NATIVE_GAP_CATEGORIES
        .iter()
        .map(|cat| cat.wave7_count())
        .sum()
}

// ---------------------------------------------------------------------------
// Slice B Read Ahead entry-choice spec (CR 702.155 / CR 714.3b)
// ---------------------------------------------------------------------------

/// Validated Slice B entry-choice spec parsed from `replacement.entry.read-ahead.v1`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ReadAheadEntrySpec {
    pub handler_id: String,
    pub rule_id: String,
    pub counter_name: String,
    pub chapter_numbers: Vec<u8>,
}

impl ReadAheadEntrySpec {
    /// Minimum selectable initial lore counter count (always `1` per CR 714.3b).
    pub fn min_initial_counters(&self) -> u8 {
        self.chapter_numbers[0]
    }

    /// Maximum selectable initial lore counter count (the Saga's final chapter).
    pub fn max_initial_counters(&self) -> u8 {
        *self.chapter_numbers.last().unwrap_or(&1)
    }

    /// True when choosing `chosen` as the initial lore count is legal for this Saga.
    pub fn allows_initial_chapter(&self, chosen: u8) -> bool {
        self.chapter_numbers.binary_search(&chosen).is_ok()
    }
}

/// Strictly validate a `replacement.entry.read-ahead.v1` handler object by reusing
/// `lowering::saga::parse_read_ahead_handler`.
pub fn parse_read_ahead_entry_spec(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<ReadAheadEntrySpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "Read Ahead entry spec requires schema-v6",
        ));
    }
    let chapter_numbers = parse_read_ahead_handler(handler)?;
    Ok(ReadAheadEntrySpec {
        handler_id: READ_AHEAD_HANDLER_ID.to_string(),
        rule_id: READ_AHEAD_RULE_ID.to_string(),
        counter_name: SAGA_LORE_COUNTER.to_string(),
        chapter_numbers,
    })
}

// ---------------------------------------------------------------------------
// Combined chapter trigger spec (e.g. `saga.chapter.1_2` on Death in Heaven)
// ---------------------------------------------------------------------------

/// Validated single or combined chapter event specification.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct CombinedSagaChapterSpec {
    pub event: String,
    pub chapters: Vec<u8>,
}

impl CombinedSagaChapterSpec {
    pub fn is_combined(&self) -> bool {
        self.chapters.len() > 1
    }
}

/// Parse a `saga.chapter.<N>` or `saga.chapter.<A>_<B>` trigger event into a validated
/// [`CombinedSagaChapterSpec`] using `lowering::saga::parse_combined_saga_chapter_event`.
pub fn parse_combined_chapter_spec(
    event: &str,
    schema_version: u16,
) -> LoweringResult<CombinedSagaChapterSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "combined Saga chapter trigger requires schema-v6",
        ));
    }
    let chapters = saga_parse_combined_chapter(event)?;
    Ok(CombinedSagaChapterSpec {
        event: event.to_string(),
        chapters,
    })
}

// ---------------------------------------------------------------------------
// Linked Saga library-phase op spec (`linked_saga_library_phase`)
// ---------------------------------------------------------------------------

/// Exact closed phase enum for multi-chapter library-to-exile linked Saga chains.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedSagaLibraryPhase {
    Search,
    RevealAndLoseLife,
    EnterPermanents,
    OwnerHands,
}

impl LinkedSagaLibraryPhase {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "search" => Ok(Self::Search),
            "reveal_and_lose_life" => Ok(Self::RevealAndLoseLife),
            "enter_permanents" => Ok(Self::EnterPermanents),
            "owner_hands" => Ok(Self::OwnerHands),
            other => Err(LoweringError::native(format!(
                "unsupported linked_saga_library_phase `{other}`"
            ))),
        }
    }
}

/// Validated instruction spec for `linked_saga_library_phase` chapter ops.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum LinkedSagaLibraryOpSpec {
    SearchToExile {
        min_count: u32,
        max_count: u32,
        zone: String,
        destination: String,
        reveal: bool,
        shuffle_after: bool,
        op_schema_version: u32,
    },
    LinkedExileFollowup {
        phase: LinkedSagaLibraryPhase,
        op_schema_version: u32,
    },
}

/// Strictly validate a `linked_saga_library_phase` instruction node.
pub fn parse_linked_saga_library_op(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<LinkedSagaLibraryOpSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "linked_saga_library_phase requires schema-v6",
        ));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("linked_saga_library_phase instruction must be a JSON object")
    })?;
    let op = exact_str(
        obj.get("op")
            .ok_or_else(|| LoweringError::native("missing op"))?,
        "linked_saga_library_phase.op",
    )?;
    match op {
        OP_SEARCH => {
            let map = has_exact_keys(
                value,
                LINKED_SEARCH_KEYS,
                "linked_saga_library_phase.search",
            )?;
            let phase = LinkedSagaLibraryPhase::parse(exact_str(
                &map["linked_saga_library_phase"],
                "linked_saga_library_phase",
            )?)?;
            if phase != LinkedSagaLibraryPhase::Search {
                return Err(LoweringError::native(
                    "search op requires linked_saga_library_phase == \"search\"",
                ));
            }
            let op_schema_version = exact_u32(&map["schema_version"], "search.schema_version")?;
            if op_schema_version != 64 {
                return Err(LoweringError::native(format!(
                    "linked saga search requires op schema_version 64, got {op_schema_version}"
                )));
            }
            let count = has_exact_keys(&map["count"], LINKED_COUNT_KEYS, "search.count")?;
            let min_count = exact_u32(&count["minimum"], "search.count.minimum")?;
            let max_count = exact_u32(&count["maximum"], "search.count.maximum")?;
            if min_count == 0 || max_count < min_count {
                return Err(LoweringError::native(
                    "linked saga search count requires 1 <= minimum <= maximum",
                ));
            }
            let selector = map["selector"].as_object().ok_or_else(|| {
                LoweringError::native("linked saga search selector must be a JSON object")
            })?;
            if !selector.is_empty() {
                return Err(LoweringError::native(
                    "linked saga search selector carries unsupported filter keys",
                ));
            }
            let zone = exact_str(&map["zone"], "search.zone")?;
            let destination = exact_str(&map["destination"], "search.destination")?;
            if zone != "library" || destination != "exile" {
                return Err(LoweringError::native(
                    "linked saga search requires zone \"library\" and destination \"exile\"",
                ));
            }
            let reveal = exact_bool(&map["reveal"], "search.reveal")?;
            let shuffle_after = exact_bool(&map["shuffle_after"], "search.shuffle_after")?;
            Ok(LinkedSagaLibraryOpSpec::SearchToExile {
                min_count,
                max_count,
                zone: zone.to_string(),
                destination: destination.to_string(),
                reveal,
                shuffle_after,
                op_schema_version,
            })
        }
        OP_RETURN_LINKED_EXILED_OBJECTS => {
            let map = has_exact_keys(
                value,
                LINKED_RETURN_KEYS,
                "linked_saga_library_phase.return_linked_exiled_objects",
            )?;
            let phase = LinkedSagaLibraryPhase::parse(exact_str(
                &map["linked_saga_library_phase"],
                "linked_saga_library_phase",
            )?)?;
            if phase == LinkedSagaLibraryPhase::Search {
                return Err(LoweringError::native(
                    "return_linked_exiled_objects cannot use phase \"search\"",
                ));
            }
            let op_schema_version = exact_u32(
                &map["schema_version"],
                "return_linked_exiled_objects.schema_version",
            )?;
            if op_schema_version != 1 {
                return Err(LoweringError::native(format!(
                    "linked saga return phase requires op schema_version 1, got {op_schema_version}"
                )));
            }
            Ok(LinkedSagaLibraryOpSpec::LinkedExileFollowup {
                phase,
                op_schema_version,
            })
        }
        other => Err(LoweringError::native(format!(
            "unsupported linked_saga_library_phase op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// `grant_saga_creature_cohort` spec
// ---------------------------------------------------------------------------

/// Duration scope for `grant_saga_creature_cohort`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SagaCreatureCohortDuration {
    UntilEndOfTurn,
    UntilControllerNextTurn,
}

impl SagaCreatureCohortDuration {
    pub fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "until_end_of_turn" => Ok(Self::UntilEndOfTurn),
            "until_controller_next_turn" => Ok(Self::UntilControllerNextTurn),
            other => Err(LoweringError::native(format!(
                "unsupported grant_saga_creature_cohort duration `{other}`"
            ))),
        }
    }
}

/// Validated payload shape of `grant_saga_creature_cohort`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum SagaCreatureCohortPayload {
    GrantedActivatedMana {
        ability_id: String,
        semantic_key: String,
        tap_source: bool,
        mana_ability: bool,
        sorcery_speed: bool,
        output_count: usize,
    },
    CountersAndKeywords {
        counter_kind: String,
        counter_amount: u32,
        keywords: Vec<String>,
    },
}

/// Validated specification for `grant_saga_creature_cohort`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct SagaCreatureCohortSpec {
    pub op_schema_version: u32,
    pub player: String,
    pub duration: SagaCreatureCohortDuration,
    pub query: Map<String, Value>,
    pub payload: SagaCreatureCohortPayload,
}

/// Strictly validate a `grant_saga_creature_cohort` instruction node across both
/// corpus variants (granted activated mana ability and counters+keywords).
pub fn parse_grant_saga_creature_cohort(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<SagaCreatureCohortSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "grant_saga_creature_cohort requires schema-v6",
        ));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("grant_saga_creature_cohort instruction must be a JSON object")
    })?;
    let is_fragment = obj.contains_key("fragment");
    let map = if is_fragment {
        has_exact_keys(
            value,
            COHORT_V1_FRAGMENT_KEYS,
            "grant_saga_creature_cohort.fragment",
        )?
    } else {
        has_exact_keys(
            value,
            COHORT_COUNTER_KEYWORDS_KEYS,
            "grant_saga_creature_cohort.counters_keywords",
        )?
    };
    if exact_str(&map["op"], "grant_saga_creature_cohort.op")? != OP_GRANT_SAGA_CREATURE_COHORT {
        return Err(LoweringError::native(
            "expected op \"grant_saga_creature_cohort\"",
        ));
    }
    let op_schema_version = exact_u32(
        &map["schema_version"],
        "grant_saga_creature_cohort.schema_version",
    )?;
    if !matches!(op_schema_version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "grant_saga_creature_cohort requires op schema_version 1 or 2, got {op_schema_version}"
        )));
    }
    let player = exact_str(&map["player"], "grant_saga_creature_cohort.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "grant_saga_creature_cohort requires player \"$controller\", got {player:?}"
        )));
    }
    let duration = SagaCreatureCohortDuration::parse(exact_str(
        &map["duration"],
        "grant_saga_creature_cohort.duration",
    )?)?;
    let query = map["query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("grant_saga_creature_cohort.query must be an object"))?
        .clone();

    let payload = if is_fragment {
        let frag = has_exact_keys(
            &map["fragment"],
            COHORT_FRAGMENT_KEYS,
            "grant_saga_creature_cohort.fragment",
        )?;
        let frag_kind = exact_str(&frag["kind"], "fragment.kind")?;
        if frag_kind != "granted_activated" {
            return Err(LoweringError::native(format!(
                "unsupported cohort fragment kind `{frag_kind}`"
            )));
        }
        let val = has_exact_keys(
            &frag["value"],
            COHORT_ACTIVATED_VALUE_KEYS,
            "grant_saga_creature_cohort.fragment.value",
        )?;
        let val_schema = exact_u32(&val["schema_version"], "fragment.value.schema_version")?;
        if val_schema != 1 {
            return Err(LoweringError::native(format!(
                "cohort fragment value requires schema_version 1, got {val_schema}"
            )));
        }
        let ability_id = exact_str(&val["ability_id"], "fragment.value.ability_id")?.to_string();
        let semantic_key =
            exact_str(&val["semantic_key"], "fragment.value.semantic_key")?.to_string();
        let tap_source = exact_bool(&val["tap_source"], "fragment.value.tap_source")?;
        let mana_ability = exact_bool(&val["mana_ability"], "fragment.value.mana_ability")?;
        let sorcery_speed = exact_bool(&val["sorcery_speed"], "fragment.value.sorcery_speed")?;
        let outputs = val["fixed_mana_outputs"].as_array().ok_or_else(|| {
            LoweringError::native("fragment.value.fixed_mana_outputs must be an array")
        })?;
        if outputs.is_empty() {
            return Err(LoweringError::native(
                "fragment.value.fixed_mana_outputs must be non-empty",
            ));
        }
        SagaCreatureCohortPayload::GrantedActivatedMana {
            ability_id,
            semantic_key,
            tap_source,
            mana_ability,
            sorcery_speed,
            output_count: outputs.len(),
        }
    } else {
        let counter_obj = map["counter"].as_object().ok_or_else(|| {
            LoweringError::native("grant_saga_creature_cohort.counter must be an object")
        })?;
        if counter_obj.len() != 1 {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.counter must have exactly one entry",
            ));
        }
        let (counter_kind, raw_amount) = counter_obj
            .iter()
            .next()
            .ok_or_else(|| LoweringError::native("grant_saga_creature_cohort.counter is empty"))?;
        let counter_amount = exact_u32(raw_amount, "grant_saga_creature_cohort.counter.amount")?;
        if counter_amount == 0 {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.counter amount must be positive",
            ));
        }
        let keywords = exact_str_list(&map["keywords"], "grant_saga_creature_cohort.keywords")?
            .into_iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>();
        if keywords.is_empty() {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.keywords must be non-empty",
            ));
        }
        SagaCreatureCohortPayload::CountersAndKeywords {
            counter_kind: counter_kind.clone(),
            counter_amount,
            keywords,
        }
    };

    Ok(SagaCreatureCohortSpec {
        op_schema_version,
        player: player.to_string(),
        duration,
        query,
        payload,
    })
}

// ---------------------------------------------------------------------------
// `saga_treasure_threshold_sacrifice` & `brynhildr_exile_top_for_lore_turn`
// ---------------------------------------------------------------------------

/// Validated specification for `saga_treasure_threshold_sacrifice`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct SagaTreasureThresholdSacrificeSpec {
    pub op_schema_version: u32,
    pub player: String,
}

/// Strictly validate a `saga_treasure_threshold_sacrifice` instruction node.
pub fn parse_saga_treasure_threshold_sacrifice(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<SagaTreasureThresholdSacrificeSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "saga_treasure_threshold_sacrifice requires schema-v6",
        ));
    }
    let map = has_exact_keys(
        value,
        THRESHOLD_SAC_KEYS,
        "saga_treasure_threshold_sacrifice",
    )?;
    if exact_str(&map["op"], "saga_treasure_threshold_sacrifice.op")?
        != OP_SAGA_TREASURE_THRESHOLD_SACRIFICE
    {
        return Err(LoweringError::native(
            "expected op \"saga_treasure_threshold_sacrifice\"",
        ));
    }
    let op_schema_version = exact_u32(
        &map["schema_version"],
        "saga_treasure_threshold_sacrifice.schema_version",
    )?;
    if op_schema_version != 1 {
        return Err(LoweringError::native(format!(
            "saga_treasure_threshold_sacrifice requires op schema_version 1, got {op_schema_version}"
        )));
    }
    let player = exact_str(&map["player"], "saga_treasure_threshold_sacrifice.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "saga_treasure_threshold_sacrifice requires player \"$controller\", got {player:?}"
        )));
    }
    Ok(SagaTreasureThresholdSacrificeSpec {
        op_schema_version,
        player: player.to_string(),
    })
}

/// Validated specification for `brynhildr_exile_top_for_lore_turn`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct BrynhildrExileTopForLoreTurnSpec {
    pub op_schema_version: u32,
    pub player: String,
}

/// Strictly validate a `brynhildr_exile_top_for_lore_turn` instruction node.
pub fn parse_brynhildr_exile_top_for_lore_turn(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<BrynhildrExileTopForLoreTurnSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "brynhildr_exile_top_for_lore_turn requires schema-v6",
        ));
    }
    let map = has_exact_keys(value, BRYNHILDR_KEYS, "brynhildr_exile_top_for_lore_turn")?;
    if exact_str(&map["op"], "brynhildr_exile_top_for_lore_turn.op")?
        != OP_BRYNHILDR_EXILE_TOP_FOR_LORE_TURN
    {
        return Err(LoweringError::native(
            "expected op \"brynhildr_exile_top_for_lore_turn\"",
        ));
    }
    let op_schema_version = exact_u32(
        &map["schema_version"],
        "brynhildr_exile_top_for_lore_turn.schema_version",
    )?;
    if op_schema_version != 1 {
        return Err(LoweringError::native(format!(
            "brynhildr_exile_top_for_lore_turn requires op schema_version 1, got {op_schema_version}"
        )));
    }
    let player = exact_str(&map["player"], "brynhildr_exile_top_for_lore_turn.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "brynhildr_exile_top_for_lore_turn requires player \"$controller\", got {player:?}"
        )));
    }
    Ok(BrynhildrExileTopForLoreTurnSpec {
        op_schema_version,
        player: player.to_string(),
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn read_ahead_entry_spec_validates_and_rejects_bad_envelopes() {
        let handler = json!({
            "chapter_numbers": [1, 2, 3],
            "counter_name": "lore",
            "event": "zone.change",
            "handler_id": "replacement.entry.read-ahead.v1",
            "rule_id": "714.3b",
            "schema_version": 1
        });
        let spec = parse_read_ahead_entry_spec(&handler, 6).expect("valid read ahead");
        assert_eq!(spec.chapter_numbers, vec![1, 2, 3]);
        assert_eq!(spec.min_initial_counters(), 1);
        assert_eq!(spec.max_initial_counters(), 3);
        assert!(spec.allows_initial_chapter(2));
        assert!(!spec.allows_initial_chapter(4));

        assert!(parse_read_ahead_entry_spec(&handler, 5).is_err());

        let mut bad = handler.clone();
        bad["counter_name"] = json!("loyalty");
        assert!(parse_read_ahead_entry_spec(&bad, 6).is_err());
    }

    #[test]
    fn combined_chapter_event_parses_single_and_combined_and_rejects_invalid() {
        let combined = parse_combined_chapter_spec("saga.chapter.1_2", 6).expect("valid 1_2");
        assert_eq!(combined.chapters, vec![1, 2]);
        assert!(combined.is_combined());

        let single = parse_combined_chapter_spec("saga.chapter.3", 6).expect("valid 3");
        assert_eq!(single.chapters, vec![3]);
        assert!(!single.is_combined());

        assert!(parse_combined_chapter_spec("saga.chapter.1_2", 5).is_err());
        assert!(parse_combined_chapter_spec("saga.chapter.2_1", 6).is_err());
        assert!(parse_combined_chapter_spec("saga.chapter.0", 6).is_err());
    }

    #[test]
    fn linked_saga_library_phases_validate_exact_shapes_and_schema_gate() {
        let search = json!({
            "count": {"maximum": 1, "minimum": 1},
            "destination": "exile",
            "linked_saga_library_phase": "search",
            "op": "search",
            "reveal": false,
            "schema_version": 64,
            "selector": {},
            "shuffle_after": true,
            "zone": "library"
        });
        assert_eq!(
            parse_linked_saga_library_op(&search, 6).expect("valid search"),
            LinkedSagaLibraryOpSpec::SearchToExile {
                min_count: 1,
                max_count: 1,
                zone: "library".to_string(),
                destination: "exile".to_string(),
                reveal: false,
                shuffle_after: true,
                op_schema_version: 64,
            }
        );

        for (raw, expected) in [
            (
                "reveal_and_lose_life",
                LinkedSagaLibraryPhase::RevealAndLoseLife,
            ),
            ("enter_permanents", LinkedSagaLibraryPhase::EnterPermanents),
            ("owner_hands", LinkedSagaLibraryPhase::OwnerHands),
        ] {
            let followup = json!({
                "linked_saga_library_phase": raw,
                "op": "return_linked_exiled_objects",
                "schema_version": 1
            });
            assert_eq!(
                parse_linked_saga_library_op(&followup, 6).expect("valid followup"),
                LinkedSagaLibraryOpSpec::LinkedExileFollowup {
                    phase: expected,
                    op_schema_version: 1,
                }
            );
        }

        assert!(parse_linked_saga_library_op(&search, 5).is_err());
        let bad_followup = json!({
            "linked_saga_library_phase": "search",
            "op": "return_linked_exiled_objects",
            "schema_version": 1
        });
        assert!(parse_linked_saga_library_op(&bad_followup, 6).is_err());
    }

    #[test]
    fn grant_saga_creature_cohort_validates_v1_fragment_and_v2_counters_keywords() {
        let mana_grant = json!({
            "duration": "until_controller_next_turn",
            "fragment": {
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n2",
                    "cost_text": "{T}",
                    "effect_text": "Add one mana of any color.",
                    "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                    "mana": {},
                    "mana_ability": true,
                    "schema_version": 1,
                    "semantic_key": "9fe1f3ef-2c30-4ccc-9a67-5349e98e2502:ability:granted:front:n2",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            },
            "op": "grant_saga_creature_cohort",
            "player": "$controller",
            "query": {"types_all": ["creature"], "zones": ["battlefield"]},
            "schema_version": 1
        });
        let parsed_mana =
            parse_grant_saga_creature_cohort(&mana_grant, 6).expect("valid mana cohort");
        assert_eq!(
            parsed_mana.duration,
            SagaCreatureCohortDuration::UntilControllerNextTurn
        );
        assert!(matches!(
            parsed_mana.payload,
            SagaCreatureCohortPayload::GrantedActivatedMana {
                output_count: 5,
                tap_source: true,
                mana_ability: true,
                sorcery_speed: false,
                ..
            }
        ));

        let counters_kw = json!({
            "counter": {"+1/+1": 1},
            "duration": "until_end_of_turn",
            "keywords": ["Deathtouch"],
            "op": "grant_saga_creature_cohort",
            "player": "$controller",
            "query": {"types_all": ["artifact", "creature"], "zones": ["battlefield"]},
            "schema_version": 2
        });
        let parsed_ck =
            parse_grant_saga_creature_cohort(&counters_kw, 6).expect("valid counters+kw cohort");
        assert_eq!(
            parsed_ck.duration,
            SagaCreatureCohortDuration::UntilEndOfTurn
        );
        assert_eq!(
            parsed_ck.payload,
            SagaCreatureCohortPayload::CountersAndKeywords {
                counter_kind: "+1/+1".to_string(),
                counter_amount: 1,
                keywords: vec!["Deathtouch".to_string()],
            }
        );

        assert!(parse_grant_saga_creature_cohort(&counters_kw, 5).is_err());
    }

    #[test]
    fn threshold_sacrifice_and_brynhildr_and_gap_table_totals_match_wave7() {
        let threshold = json!({
            "op": "saga_treasure_threshold_sacrifice",
            "player": "$controller",
            "schema_version": 1
        });
        let parsed_t = parse_saga_treasure_threshold_sacrifice(&threshold, 6).expect("valid sac");
        assert_eq!(parsed_t.op_schema_version, 1);
        assert_eq!(parsed_t.player, "$controller");

        let brynhildr = json!({
            "op": "brynhildr_exile_top_for_lore_turn",
            "player": "$controller",
            "schema_version": 1
        });
        let parsed_b = parse_brynhildr_exile_top_for_lore_turn(&brynhildr, 6).expect("valid bryn");
        assert_eq!(parsed_b.op_schema_version, 1);
        assert_eq!(parsed_b.player, "$controller");

        let mut bad = brynhildr;
        bad["player"] = json!("$target.0");
        assert!(parse_brynhildr_exile_top_for_lore_turn(&bad, 6).is_err());

        assert_eq!(wave7_native_gap_total(), SAGA_WAVE7_BLOCKED_NATIVE);
        assert_eq!(
            SAGA_WAVE7_LOWERED + SAGA_WAVE7_BLOCKED_NATIVE + SAGA_WAVE7_BLOCKED_UPSTREAM,
            SAGA_WAVE7_TOTAL
        );
        assert_eq!(
            SagaGapCategory::UpstreamResidual.wave7_count(),
            SAGA_WAVE7_BLOCKED_UPSTREAM
        );
        assert!(!SagaGapCategory::UpstreamResidual.is_native_gap());
    }
}
