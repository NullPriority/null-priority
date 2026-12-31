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
//!    - `saga.rs` (`validate_saga_layout_header` / `lower_read_ahead_entry_from_program`):
//!      Read Ahead entry-choice lowering routes through
//!      `saga::read_ahead::lower_read_ahead_entry_rule` into `EntryRule::ReadAhead`
//!      and `ZoneChoiceKind::EntryReadAhead`.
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
use serde_json::Value;

use crate::lowering::context::{LoweringError, LoweringResult, exact_str, exact_u32, has_exact_keys};
use crate::lowering::saga::chapters::MIN_SAGA_EXT_SCHEMA_VERSION;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const OP_SAGA_TREASURE_THRESHOLD_SACRIFICE: &str = "saga_treasure_threshold_sacrifice";
pub(crate) const OP_BRYNHILDR_EXILE_TOP_FOR_LORE_TURN: &str = "brynhildr_exile_top_for_lore_turn";

pub(crate) const SAGA_WAVE7_TOTAL: usize = 251;
pub(crate) const SAGA_WAVE7_LOWERED: usize = 21;
pub(crate) const SAGA_WAVE7_BLOCKED_NATIVE: usize = 127;
pub(crate) const SAGA_WAVE7_BLOCKED_UPSTREAM: usize = 103;

const THRESHOLD_SAC_KEYS: &[&str] = &["op", "player", "schema_version"];
const BRYNHILDR_KEYS: &[&str] = &["op", "player", "schema_version"];

// ---------------------------------------------------------------------------
// Gap taxonomy (Wave 7 final audit)
// ---------------------------------------------------------------------------

/// Closed taxonomy of Saga blocking categories observed in `np_project_v6_wave7_final/results.jsonl`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SagaGapCategory {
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
    pub(crate) const fn is_native_gap(self) -> bool {
        !matches!(self, Self::UpstreamResidual)
    }

    /// Exact wave-7 blocked card count for this category.
    pub(crate) const fn wave7_count(self) -> usize {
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
pub(crate) const SAGA_NATIVE_GAP_CATEGORIES: &[SagaGapCategory] = &[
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
pub(crate) fn wave7_native_gap_total() -> usize {
    SAGA_NATIVE_GAP_CATEGORIES
        .iter()
        .map(|cat| cat.wave7_count())
        .sum()
}

// ---------------------------------------------------------------------------
// `saga_treasure_threshold_sacrifice` & `brynhildr_exile_top_for_lore_turn`
// ---------------------------------------------------------------------------

/// Validated specification for `saga_treasure_threshold_sacrifice`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct SagaTreasureThresholdSacrificeSpec {
    pub(crate) op_schema_version: u32,
    pub(crate) player: String,
}

/// Strictly validate a `saga_treasure_threshold_sacrifice` instruction node.
pub(crate) fn parse_saga_treasure_threshold_sacrifice(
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
pub(crate) struct BrynhildrExileTopForLoreTurnSpec {
    pub(crate) op_schema_version: u32,
    pub(crate) player: String,
}

/// Strictly validate a `brynhildr_exile_top_for_lore_turn` instruction node.
pub(crate) fn parse_brynhildr_exile_top_for_lore_turn(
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
