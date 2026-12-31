//! W8_HOOKLIST:
//! Additive Wave 8X-9 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `0`..`7`,
//! unclaimed across prior `w8_reports/*.json`, sorted ascending by `oracle_id`,
//! slice `[135:180]`), joined against `corpus_enriched_jsonl`
//! (45/45 matched; see `w8_reports/w8x_09_bulk_sing_19.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `last_rites_self_discard_strip_nonland` (oracle `3196e1f4...`) -> `LastRitesSelfDiscardStripNonlandSpec`
//!  2. `printed-keyword-list-v1` (oracle `3247fca3...`) -> `PrintedKeywordListV1Spec`
//!  3. `activation.catalog.pinned.v1` (oracle `332716fb...`) -> `ActivationCatalogPinnedV1Spec`
//!  4. `scry` (oracle `33747a34...`) -> `ScrySpec`
//!  5. `delayed_trigger` (oracle `3509171e...`) -> `DelayedTriggerSpec`
//!  6. `ability.activated.mana.fixed-output.v1` (oracle `359a570e...`) -> `AbilityActivatedManaFixedOutputV1Spec`
//!  7. `mixed_target_owner_library_position` (oracle `377179d5...`) -> `MixedTargetOwnerLibraryPositionSpec`
//!  8. `activation.catalog.pinned.v1` (oracle `377d9245...`) -> `ActivationCatalogPinnedV108Spec`
//!  9. `destroy_targets` (oracle `39050823...`) -> `DestroyTargetsSpec`
//! 10. `ability.activated.mana.fixed-output.v1` (oracle `392f6cd3...`) -> `AbilityActivatedManaFixedOutputV110Spec`
//! 11. `resolve_stack_counter_followup` (oracle `3966bd03...`) -> `ResolveStackCounterFollowupSpec`
//! 12. `creature_power_damage` (oracle `39ab72e2...`) -> `CreaturePowerDamageSpec`
//! 13. `ability.static.declaration-restriction.v1` (oracle `39b359c1...`) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 14. `ability.activated.mana.fixed-output.v1` (oracle `3a25d1e2...`) -> `AbilityActivatedManaFixedOutputV114Spec`
//! 15. `linked_exile_return` (oracle `3aeba3c2...`) -> `LinkedExileReturnSpec`
//! 16. `damage_each_opponent` (oracle `3b17da84...`) -> `DamageEachOpponentSpec`
//! 17. `reveal_until_opponent_creatures_goad_control` (oracle `3b21abb0...`) -> `RevealUntilOpponentCreaturesGoadControlSpec`
//! 18. `put_card_from_hand` (oracle `3b2e3deb...`) -> `PutCardFromHandSpec`
//! 19. `ability.static.self-cast-restriction.v1` (oracle `3ba50802...`) -> `AbilityStaticSelfCastRestrictionV1Spec`
//! 20. `create_token_batch` (oracle `3bb32408...`) -> `CreateTokenBatchSpec`
//! 21. `cast_discarded_card_after_source_counters` (oracle `3bba3b36...`) -> `CastDiscardedCardAfterSourceCountersSpec`
//! 22. `replacement.stack.additional-spell-copy.v1` (oracle `3ca8113b...`) -> `ReplacementStackAdditionalSpellCopyV1Spec`
//! 23. `ability.static.declaration-restriction.v1` (oracle `3cd13364...`) -> `AbilityStaticDeclarationRestrictionV123Spec`
//! 24. `choose_fame_or_fortune` (oracle `3d1b09a3...`) -> `ChooseFameOrFortuneSpec`
//! 25. `rule.permanent-face-up.attached-prohibition.v1` (oracle `3d240726...`) -> `RulePermanentFaceUpAttachedProhibitionV1Spec`
//! 26. `bioshift_move_plus_one_counters` (oracle `3da604fc...`) -> `BioshiftMovePlusOneCountersSpec`
//! 27. `continuous.attached.fixed-characteristics.v1` (oracle `3db40361...`) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//! 28. `place_counters` (oracle `3ed41d2d...`) -> `PlaceCountersSpec`
//! 29. `create_token` (oracle `3ee451e7...`) -> `CreateTokenSpec`
//! 30. `draw` (oracle `3f4d6f91...`) -> `DrawSpec`
//! 31. `order_library_top` (oracle `3f8e7a45...`) -> `OrderLibraryTopSpec`
//! 32. `choose_objects` (oracle `3fe61a65...`) -> `ChooseObjectsSpec`
//! 33. `activation.catalog.pinned.v1` (oracle `40fbcf4b...`) -> `ActivationCatalogPinnedV133Spec`
//! 34. `continuous.attached.fixed-characteristics.v1` (oracle `41074ef0...`) -> `ContinuousAttachedFixedCharacteristics34Spec`
//! 35. `activation.catalog.pinned.v1` (oracle `416f49e2...`) -> `ActivationCatalogPinnedV135Spec`
//! 36. `adjust_time_counters` (oracle `41ccd197...`) -> `AdjustTimeCountersSpec`
//! 37. `ability.activated.mana.fixed-output.v1` (oracle `41fbf835...`) -> `AbilityActivatedManaFixedOutputV137Spec`
//! 38. `search` (oracle `420c6dcf...`) -> `SearchSpec`
//! 39. `choose_objects` (oracle `43296f8b...`) -> `ChooseObjects39Spec`
//! 40. `cast_x_nonland_entry` (oracle `4345c359...`) -> `CastXNonlandEntrySpec`
//! 41. `activation.catalog.pinned.v1` (oracle `4380df08...`) -> `ActivationCatalogPinnedV141Spec`
//! 42. `activation.catalog.pinned.v1` (oracle `43b8456a...`) -> `ActivationCatalogPinnedV142Spec`
//! 43. `ability.static.query-characteristic-modifier.v1` (oracle `441b51b0...`) -> `AbilityStaticQueryCharacteristicModifierV1Spec`
//! 44. `modify_all_matching_permanents_until_end_of_turn` (oracle `44906d21...`) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 45. `apply_source_characteristics_until_end_of_turn` (oracle `44f3241f...`) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_19;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "last_rites_self_discard_strip_nonland" => super::w8_bulk_sing_19::parse_last_rites_self_discard_strip_nonland_spec(ctx.schema_version, node)
//!      - "printed-keyword-list-v1" => super::w8_bulk_sing_19::parse_printed_keyword_list_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "scry" => super::w8_bulk_sing_19::parse_scry_spec(ctx.schema_version, node)
//!      - "delayed_trigger" => super::w8_bulk_sing_19::parse_delayed_trigger_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_19::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "mixed_target_owner_library_position" => super::w8_bulk_sing_19::parse_mixed_target_owner_library_position_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_08_spec(ctx.schema_version, node)
//!      - "destroy_targets" => super::w8_bulk_sing_19::parse_destroy_targets_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_19::parse_ability_activated_mana_fixed_output_v1_10_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_sing_19::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_sing_19::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_sing_19::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_19::parse_ability_activated_mana_fixed_output_v1_14_spec(ctx.schema_version, node)
//!      - "linked_exile_return" => super::w8_bulk_sing_19::parse_linked_exile_return_spec(ctx.schema_version, node)
//!      - "damage_each_opponent" => super::w8_bulk_sing_19::parse_damage_each_opponent_spec(ctx.schema_version, node)
//!      - "reveal_until_opponent_creatures_goad_control" => super::w8_bulk_sing_19::parse_reveal_until_opponent_creatures_goad_control_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_sing_19::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "ability.static.self-cast-restriction.v1" => super::w8_bulk_sing_19::parse_ability_static_self_cast_restriction_v1_spec(ctx.schema_version, node)
//!      - "create_token_batch" => super::w8_bulk_sing_19::parse_create_token_batch_spec(ctx.schema_version, node)
//!      - "cast_discarded_card_after_source_counters" => super::w8_bulk_sing_19::parse_cast_discarded_card_after_source_counters_spec(ctx.schema_version, node)
//!      - "replacement.stack.additional-spell-copy.v1" => super::w8_bulk_sing_19::parse_replacement_stack_additional_spell_copy_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_sing_19::parse_ability_static_declaration_restriction_v1_23_spec(ctx.schema_version, node)
//!      - "choose_fame_or_fortune" => super::w8_bulk_sing_19::parse_choose_fame_or_fortune_spec(ctx.schema_version, node)
//!      - "rule.permanent-face-up.attached-prohibition.v1" => super::w8_bulk_sing_19::parse_rule_permanent_face_up_attached_prohibition_v1_spec(ctx.schema_version, node)
//!      - "bioshift_move_plus_one_counters" => super::w8_bulk_sing_19::parse_bioshift_move_plus_one_counters_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_sing_19::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_sing_19::parse_place_counters_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_19::parse_create_token_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_sing_19::parse_draw_spec(ctx.schema_version, node)
//!      - "order_library_top" => super::w8_bulk_sing_19::parse_order_library_top_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_sing_19::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_33_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_sing_19::parse_continuous_attached_fixed_characteristics_v1_34_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_35_spec(ctx.schema_version, node)
//!      - "adjust_time_counters" => super::w8_bulk_sing_19::parse_adjust_time_counters_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_19::parse_ability_activated_mana_fixed_output_v1_37_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_sing_19::parse_search_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_sing_19::parse_choose_objects_39_spec(ctx.schema_version, node)
//!      - "cast_x_nonland_entry" => super::w8_bulk_sing_19::parse_cast_x_nonland_entry_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_41_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_19::parse_activation_catalog_pinned_v1_42_spec(ctx.schema_version, node)
//!      - "ability.static.query-characteristic-modifier.v1" => super::w8_bulk_sing_19::parse_ability_static_query_characteristic_modifier_v_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_19::parse_modify_all_matching_permanents_until_end_of_tu_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_19::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_19_SCHEMA_VERSION: u16 = 6;

const K01_LAST_RITES_SELF_DISCARD_STRIP_NONLAND_KEYS: &[&str] = &["op", "player", "version"];
const K02_PRINTED_KEYWORD_LIST_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K03_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K04_SCRY_KEYS: &[&str] = &["count", "op", "player"];
const K05_DELAYED_TRIGGER_KEYS: &[&str] = &["controller", "next_creature_cast_entry_counter", "op"];
const K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K07_MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS: &[&str] = &["op", "schema_version", "target"];
const K08_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K09_DESTROY_TARGETS_KEYS: &[&str] = &["end_combat_block_counterparts", "op"];
const K10_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K11_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["followups", "op", "schema_version", "stack"];
const K12_CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["creature_power_bite_committed_excess_elf_warriors", "kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K13_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K15_LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "op", "phase", "spec"];
const K16_DAMAGE_EACH_OPPONENT_KEYS: &[&str] = &["amount", "op", "source"];
const K17_REVEAL_UNTIL_OPPONENT_CREATURES_GOAD_C_KEYS: &[&str] = &["op", "player", "schema_version"];
const K18_PUT_CARD_FROM_HAND_KEYS: &[&str] = &["followup", "op", "player", "query", "schema_version", "tapped"];
const K19_ABILITY_STATIC_SELF_CAST_RESTRICTION_V_KEYS: &[&str] = &["event", "handler_id", "intrinsic_condition_version", "schema_version", "source_condition"];
const K20_CREATE_TOKEN_BATCH_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K21_CAST_DISCARDED_CARD_AFTER_SOURCE_COUNT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K22_REPLACEMENT_STACK_ADDITIONAL_SPELL_COP_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K23_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K24_CHOOSE_FAME_OR_FORTUNE_KEYS: &[&str] = &["op", "player", "schema_version", "treasure"];
const K25_RULE_PERMANENT_FACE_UP_ATTACHED_PROHIB_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K26_BIOSHIFT_MOVE_PLUS_ONE_COUNTERS_KEYS: &[&str] = &["op", "player", "version"];
const K27_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K28_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "cast_spell_color_counter_version", "counter", "op", "source"];
const K29_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity", "tapped"];
const K30_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const K31_ORDER_LIBRARY_TOP_KEYS: &[&str] = &["count", "op", "paid_private_top_cycle", "player"];
const K32_CHOOSE_OBJECTS_KEYS: &[&str] = &["op", "opponent_upkeep_impulse_draw_replacement"];
const K33_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K34_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K35_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K36_ADJUST_TIME_COUNTERS_KEYS: &[&str] = &["amount", "direction", "op", "schema_version", "scope", "source"];
const K37_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K38_SEARCH_KEYS: &[&str] = &["count", "destination", "op", "paid_creature_entry_counter", "reveal", "schema_version", "selector", "shuffle_after", "zone"];
const K39_CHOOSE_OBJECTS_KEYS: &[&str] = &["op", "opponent_greatest_power_destruction", "player"];
const K40_CAST_X_NONLAND_ENTRY_KEYS: &[&str] = &["op", "player", "schema_version"];
const K41_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K43_ABILITY_STATIC_QUERY_CHARACTERISTIC_MO_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K44_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_E_KEYS: &[&str] = &["attack_food_stats_version", "food_followup", "op", "power", "predicate", "toughness"];
const K45_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LastRitesSelfDiscardStripNonlandSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScrySpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub controller: String,
    pub next_creature_cast_entry_counter: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MixedTargetOwnerLibraryPositionSpec {
    pub op: String,
    pub schema_version: i64,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV108Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpec {
    pub end_combat_block_counterparts: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV110Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub followups: Value,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub creature_power_bite_committed_excess_elf_warriors: i64,
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: Value,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV114Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilOpponentCreaturesGoadControlSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpec {
    pub followup: Value,
    pub op: String,
    pub player: String,
    pub query: Value,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticSelfCastRestrictionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub intrinsic_condition_version: i64,
    pub schema_version: i64,
    pub source_condition: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastDiscardedCardAfterSourceCountersSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementStackAdditionalSpellCopyV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV123Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFameOrFortuneSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub treasure: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RulePermanentFaceUpAttachedProhibitionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BioshiftMovePlusOneCountersSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub cast_spell_color_counter_version: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrderLibraryTopSpec {
    pub count: i64,
    pub op: String,
    pub paid_private_top_cycle: i64,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub op: String,
    pub opponent_upkeep_impulse_draw_replacement: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV133Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristics34Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV135Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdjustTimeCountersSpec {
    pub amount: i64,
    pub direction: String,
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV137Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub paid_creature_entry_counter: bool,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjects39Spec {
    pub op: String,
    pub opponent_greatest_power_destruction: i64,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXNonlandEntrySpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV141Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV142Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub attack_food_stats_version: i64,
    pub food_followup: Value,
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: i64,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

// ---------------------------------------------------------------------------
// Unified Dispatch Envelope
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkSing19Spec {
    LastRitesSelfDiscardStripNonland(LastRitesSelfDiscardStripNonlandSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    Scry(ScrySpec),
    DelayedTrigger(DelayedTriggerSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    MixedTargetOwnerLibraryPosition(MixedTargetOwnerLibraryPositionSpec),
    ActivationCatalogPinnedV108(ActivationCatalogPinnedV108Spec),
    DestroyTargets(DestroyTargetsSpec),
    AbilityActivatedManaFixedOutputV110(AbilityActivatedManaFixedOutputV110Spec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    AbilityActivatedManaFixedOutputV114(AbilityActivatedManaFixedOutputV114Spec),
    LinkedExileReturn(LinkedExileReturnSpec),
    DamageEachOpponent(DamageEachOpponentSpec),
    RevealUntilOpponentCreaturesGoadControl(RevealUntilOpponentCreaturesGoadControlSpec),
    PutCardFromHand(PutCardFromHandSpec),
    AbilityStaticSelfCastRestrictionV1(AbilityStaticSelfCastRestrictionV1Spec),
    CreateTokenBatch(CreateTokenBatchSpec),
    CastDiscardedCardAfterSourceCounters(CastDiscardedCardAfterSourceCountersSpec),
    ReplacementStackAdditionalSpellCopyV1(ReplacementStackAdditionalSpellCopyV1Spec),
    AbilityStaticDeclarationRestrictionV123(AbilityStaticDeclarationRestrictionV123Spec),
    ChooseFameOrFortune(ChooseFameOrFortuneSpec),
    RulePermanentFaceUpAttachedProhibitionV1(RulePermanentFaceUpAttachedProhibitionV1Spec),
    BioshiftMovePlusOneCounters(BioshiftMovePlusOneCountersSpec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    PlaceCounters(PlaceCountersSpec),
    CreateToken(CreateTokenSpec),
    Draw(DrawSpec),
    OrderLibraryTop(OrderLibraryTopSpec),
    ChooseObjects(ChooseObjectsSpec),
    ActivationCatalogPinnedV133(ActivationCatalogPinnedV133Spec),
    ContinuousAttachedFixedCharacteristics34(ContinuousAttachedFixedCharacteristics34Spec),
    ActivationCatalogPinnedV135(ActivationCatalogPinnedV135Spec),
    AdjustTimeCounters(AdjustTimeCountersSpec),
    AbilityActivatedManaFixedOutputV137(AbilityActivatedManaFixedOutputV137Spec),
    Search(SearchSpec),
    ChooseObjects39(ChooseObjects39Spec),
    CastXNonlandEntry(CastXNonlandEntrySpec),
    ActivationCatalogPinnedV141(ActivationCatalogPinnedV141Spec),
    ActivationCatalogPinnedV142(ActivationCatalogPinnedV142Spec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_last_rites_self_discard_strip_nonland_spec(schema_version: u16, node: &Value) -> LoweringResult<LastRitesSelfDiscardStripNonlandSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for last_rites_self_discard_strip_nonland",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for last_rites_self_discard_strip_nonland")
    })?;
    if !has_exact_keys(map, K01_LAST_RITES_SELF_DISCARD_STRIP_NONLAND_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for last_rites_self_discard_strip_nonland",
        ));
    }
    let spec: LastRitesSelfDiscardStripNonlandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid last_rites_self_discard_strip_nonland spec: {err}"))
    })?;
    if spec.op != "last_rites_self_discard_strip_nonland" {
        return Err(LoweringError::native(
            format!("unexpected op for last_rites_self_discard_strip_nonland: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for printed-keyword-list-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for printed-keyword-list-v1")
    })?;
    if !has_exact_keys(map, K02_PRINTED_KEYWORD_LIST_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for printed-keyword-list-v1",
        ));
    }
    let spec: PrintedKeywordListV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid printed-keyword-list-v1 spec: {err}"))
    })?;
    if spec.template_id != "printed-keyword-list-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for printed-keyword-list-v1: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K03_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_scry_spec(schema_version: u16, node: &Value) -> LoweringResult<ScrySpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for scry",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for scry")
    })?;
    if !has_exact_keys(map, K04_SCRY_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for scry",
        ));
    }
    let spec: ScrySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid scry spec: {err}"))
    })?;
    if spec.op != "scry" {
        return Err(LoweringError::native(
            format!("unexpected op for scry: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_delayed_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for delayed_trigger",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for delayed_trigger")
    })?;
    if !has_exact_keys(map, K05_DELAYED_TRIGGER_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for delayed_trigger",
        ));
    }
    let spec: DelayedTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid delayed_trigger spec: {err}"))
    })?;
    if spec.op != "delayed_trigger" {
        return Err(LoweringError::native(
            format!("unexpected op for delayed_trigger: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_mixed_target_owner_library_position_spec(schema_version: u16, node: &Value) -> LoweringResult<MixedTargetOwnerLibraryPositionSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for mixed_target_owner_library_position",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for mixed_target_owner_library_position")
    })?;
    if !has_exact_keys(map, K07_MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for mixed_target_owner_library_position",
        ));
    }
    let spec: MixedTargetOwnerLibraryPositionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid mixed_target_owner_library_position spec: {err}"))
    })?;
    if spec.op != "mixed_target_owner_library_position" {
        return Err(LoweringError::native(
            format!("unexpected op for mixed_target_owner_library_position: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_08_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV108Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K08_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV108Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_destroy_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy_targets")
    })?;
    if !has_exact_keys(map, K09_DESTROY_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy_targets",
        ));
    }
    let spec: DestroyTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy_targets spec: {err}"))
    })?;
    if spec.op != "destroy_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for destroy_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_10_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV110Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K10_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV110Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_resolve_stack_counter_followup_spec(schema_version: u16, node: &Value) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for resolve_stack_counter_followup",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for resolve_stack_counter_followup")
    })?;
    if !has_exact_keys(map, K11_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for resolve_stack_counter_followup",
        ));
    }
    let spec: ResolveStackCounterFollowupSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid resolve_stack_counter_followup spec: {err}"))
    })?;
    if spec.op != "resolve_stack_counter_followup" {
        return Err(LoweringError::native(
            format!("unexpected op for resolve_stack_counter_followup: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_creature_power_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for creature_power_damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for creature_power_damage")
    })?;
    if !has_exact_keys(map, K12_CREATURE_POWER_DAMAGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for creature_power_damage",
        ));
    }
    let spec: CreaturePowerDamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid creature_power_damage spec: {err}"))
    })?;
    if spec.op != "creature_power_damage" {
        return Err(LoweringError::native(
            format!("unexpected op for creature_power_damage: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.declaration-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K13_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.declaration-restriction.v1",
        ));
    }
    let spec: AbilityStaticDeclarationRestrictionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.declaration-restriction.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_14_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV114Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV114Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K15_LINKED_EXILE_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return",
        ));
    }
    let spec: LinkedExileReturnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(
            format!("unexpected op for linked_exile_return: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_damage_each_opponent_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageEachOpponentSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage_each_opponent",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_each_opponent")
    })?;
    if !has_exact_keys(map, K16_DAMAGE_EACH_OPPONENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage_each_opponent",
        ));
    }
    let spec: DamageEachOpponentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage_each_opponent spec: {err}"))
    })?;
    if spec.op != "damage_each_opponent" {
        return Err(LoweringError::native(
            format!("unexpected op for damage_each_opponent: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_reveal_until_opponent_creatures_goad_control_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealUntilOpponentCreaturesGoadControlSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for reveal_until_opponent_creatures_goad_control",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reveal_until_opponent_creatures_goad_control")
    })?;
    if !has_exact_keys(map, K17_REVEAL_UNTIL_OPPONENT_CREATURES_GOAD_C_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for reveal_until_opponent_creatures_goad_control",
        ));
    }
    let spec: RevealUntilOpponentCreaturesGoadControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reveal_until_opponent_creatures_goad_control spec: {err}"))
    })?;
    if spec.op != "reveal_until_opponent_creatures_goad_control" {
        return Err(LoweringError::native(
            format!("unexpected op for reveal_until_opponent_creatures_goad_control: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_put_card_from_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<PutCardFromHandSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for put_card_from_hand",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for put_card_from_hand")
    })?;
    if !has_exact_keys(map, K18_PUT_CARD_FROM_HAND_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for put_card_from_hand",
        ));
    }
    let spec: PutCardFromHandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid put_card_from_hand spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(
            format!("unexpected op for put_card_from_hand: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_self_cast_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticSelfCastRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.self-cast-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.self-cast-restriction.v1")
    })?;
    if !has_exact_keys(map, K19_ABILITY_STATIC_SELF_CAST_RESTRICTION_V_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.self-cast-restriction.v1",
        ));
    }
    let spec: AbilityStaticSelfCastRestrictionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.self-cast-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.self-cast-restriction.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.self-cast-restriction.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_batch_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token_batch",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_batch")
    })?;
    if !has_exact_keys(map, K20_CREATE_TOKEN_BATCH_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token_batch",
        ));
    }
    let spec: CreateTokenBatchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token_batch spec: {err}"))
    })?;
    if spec.op != "create_token_batch" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token_batch: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_cast_discarded_card_after_source_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<CastDiscardedCardAfterSourceCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for cast_discarded_card_after_source_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for cast_discarded_card_after_source_counters")
    })?;
    if !has_exact_keys(map, K21_CAST_DISCARDED_CARD_AFTER_SOURCE_COUNT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for cast_discarded_card_after_source_counters",
        ));
    }
    let spec: CastDiscardedCardAfterSourceCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid cast_discarded_card_after_source_counters spec: {err}"))
    })?;
    if spec.op != "cast_discarded_card_after_source_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for cast_discarded_card_after_source_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_replacement_stack_additional_spell_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementStackAdditionalSpellCopyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.stack.additional-spell-copy.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.stack.additional-spell-copy.v1")
    })?;
    if !has_exact_keys(map, K22_REPLACEMENT_STACK_ADDITIONAL_SPELL_COP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.stack.additional-spell-copy.v1",
        ));
    }
    let spec: ReplacementStackAdditionalSpellCopyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.stack.additional-spell-copy.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.stack.additional-spell-copy.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for replacement.stack.additional-spell-copy.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_23_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV123Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.declaration-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K23_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.declaration-restriction.v1",
        ));
    }
    let spec: AbilityStaticDeclarationRestrictionV123Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.declaration-restriction.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_fame_or_fortune_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseFameOrFortuneSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_fame_or_fortune",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_fame_or_fortune")
    })?;
    if !has_exact_keys(map, K24_CHOOSE_FAME_OR_FORTUNE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_fame_or_fortune",
        ));
    }
    let spec: ChooseFameOrFortuneSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_fame_or_fortune spec: {err}"))
    })?;
    if spec.op != "choose_fame_or_fortune" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_fame_or_fortune: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_rule_permanent_face_up_attached_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RulePermanentFaceUpAttachedProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for rule.permanent-face-up.attached-prohibition.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for rule.permanent-face-up.attached-prohibition.v1")
    })?;
    if !has_exact_keys(map, K25_RULE_PERMANENT_FACE_UP_ATTACHED_PROHIB_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for rule.permanent-face-up.attached-prohibition.v1",
        ));
    }
    let spec: RulePermanentFaceUpAttachedProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid rule.permanent-face-up.attached-prohibition.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.permanent-face-up.attached-prohibition.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for rule.permanent-face-up.attached-prohibition.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_bioshift_move_plus_one_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<BioshiftMovePlusOneCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for bioshift_move_plus_one_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for bioshift_move_plus_one_counters")
    })?;
    if !has_exact_keys(map, K26_BIOSHIFT_MOVE_PLUS_ONE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for bioshift_move_plus_one_counters",
        ));
    }
    let spec: BioshiftMovePlusOneCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid bioshift_move_plus_one_counters spec: {err}"))
    })?;
    if spec.op != "bioshift_move_plus_one_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for bioshift_move_plus_one_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous.attached.fixed-characteristics.v1")
    })?;
    if !has_exact_keys(map, K27_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let spec: ContinuousAttachedFixedCharacteristicsV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous.attached.fixed-characteristics.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.attached.fixed-characteristics.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous.attached.fixed-characteristics.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K28_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K29_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K30_DRAW_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw",
        ));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(
            format!("unexpected op for draw: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_order_library_top_spec(schema_version: u16, node: &Value) -> LoweringResult<OrderLibraryTopSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for order_library_top",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for order_library_top")
    })?;
    if !has_exact_keys(map, K31_ORDER_LIBRARY_TOP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for order_library_top",
        ));
    }
    let spec: OrderLibraryTopSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid order_library_top spec: {err}"))
    })?;
    if spec.op != "order_library_top" {
        return Err(LoweringError::native(
            format!("unexpected op for order_library_top: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_objects",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K32_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_objects",
        ));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_objects: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_33_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV133Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K33_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV133Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_attached_fixed_characteristics_v1_34_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristics34Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous.attached.fixed-characteristics.v1")
    })?;
    if !has_exact_keys(map, K34_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let spec: ContinuousAttachedFixedCharacteristics34Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous.attached.fixed-characteristics.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.attached.fixed-characteristics.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous.attached.fixed-characteristics.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_35_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV135Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K35_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV135Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_adjust_time_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<AdjustTimeCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for adjust_time_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for adjust_time_counters")
    })?;
    if !has_exact_keys(map, K36_ADJUST_TIME_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for adjust_time_counters",
        ));
    }
    let spec: AdjustTimeCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid adjust_time_counters spec: {err}"))
    })?;
    if spec.op != "adjust_time_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for adjust_time_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_37_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV137Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K37_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV137Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for search",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for search")
    })?;
    if !has_exact_keys(map, K38_SEARCH_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for search",
        ));
    }
    let spec: SearchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid search spec: {err}"))
    })?;
    if spec.op != "search" {
        return Err(LoweringError::native(
            format!("unexpected op for search: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_objects_39_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjects39Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_objects",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K39_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_objects",
        ));
    }
    let spec: ChooseObjects39Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_objects: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_cast_x_nonland_entry_spec(schema_version: u16, node: &Value) -> LoweringResult<CastXNonlandEntrySpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for cast_x_nonland_entry",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for cast_x_nonland_entry")
    })?;
    if !has_exact_keys(map, K40_CAST_X_NONLAND_ENTRY_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for cast_x_nonland_entry",
        ));
    }
    let spec: CastXNonlandEntrySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid cast_x_nonland_entry spec: {err}"))
    })?;
    if spec.op != "cast_x_nonland_entry" {
        return Err(LoweringError::native(
            format!("unexpected op for cast_x_nonland_entry: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_41_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV141Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K41_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV141Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_42_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV142Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K42_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV142Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_query_characteristic_modifier_v_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.query-characteristic-modifier.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.query-characteristic-modifier.v1")
    })?;
    if !has_exact_keys(map, K43_ABILITY_STATIC_QUERY_CHARACTERISTIC_MO_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.query-characteristic-modifier.v1",
        ));
    }
    let spec: AbilityStaticQueryCharacteristicModifierV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.query-characteristic-modifier.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.query-characteristic-modifier.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.query-characteristic-modifier.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_modify_all_matching_permanents_until_end_of_tu_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_all_matching_permanents_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K44_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_E_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let spec: ModifyAllMatchingPermanentsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid modify_all_matching_permanents_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for modify_all_matching_permanents_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K45_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn dispatch_w8_bulk_sing_19(schema_version: u16, tag: &str, node: &Value) -> LoweringResult<W8BulkSing19Spec> {
    if schema_version < MIN_W8_BULK_SING_19_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for w8_bulk_sing_19 dispatch",
        ));
    }
    match tag {
        "last_rites_self_discard_strip_nonland" => Ok(W8BulkSing19Spec::LastRitesSelfDiscardStripNonland(parse_last_rites_self_discard_strip_nonland_spec(schema_version, node)?)),
        "printed-keyword-list-v1" => Ok(W8BulkSing19Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?)),
        "activation.catalog.pinned.v1" => {
            let map = node.as_object().ok_or_else(|| LoweringError::native("expected object payload"))?;
            if has_exact_keys(map, K03_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV1(spec));
                }
            }
            else if has_exact_keys(map, K08_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_08_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV108(spec));
                }
            }
            else if has_exact_keys(map, K33_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_33_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV133(spec));
                }
            }
            else if has_exact_keys(map, K35_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_35_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV135(spec));
                }
            }
            else if has_exact_keys(map, K41_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_41_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV141(spec));
                }
            }
            else if has_exact_keys(map, K42_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
                if let Ok(spec) = parse_activation_catalog_pinned_v1_42_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ActivationCatalogPinnedV142(spec));
                }
            }
            Err(LoweringError::native("no matching exact-key schema for activation.catalog.pinned.v1"))
        }
        "scry" => Ok(W8BulkSing19Spec::Scry(parse_scry_spec(schema_version, node)?)),
        "delayed_trigger" => Ok(W8BulkSing19Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, node)?)),
        "ability.activated.mana.fixed-output.v1" => {
            let map = node.as_object().ok_or_else(|| LoweringError::native("expected object payload"))?;
            if has_exact_keys(map, K06_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
                if let Ok(spec) = parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityActivatedManaFixedOutputV1(spec));
                }
            }
            else if has_exact_keys(map, K10_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
                if let Ok(spec) = parse_ability_activated_mana_fixed_output_v1_10_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityActivatedManaFixedOutputV110(spec));
                }
            }
            else if has_exact_keys(map, K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
                if let Ok(spec) = parse_ability_activated_mana_fixed_output_v1_14_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityActivatedManaFixedOutputV114(spec));
                }
            }
            else if has_exact_keys(map, K37_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
                if let Ok(spec) = parse_ability_activated_mana_fixed_output_v1_37_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityActivatedManaFixedOutputV137(spec));
                }
            }
            Err(LoweringError::native("no matching exact-key schema for ability.activated.mana.fixed-output.v1"))
        }
        "mixed_target_owner_library_position" => Ok(W8BulkSing19Spec::MixedTargetOwnerLibraryPosition(parse_mixed_target_owner_library_position_spec(schema_version, node)?)),
        "destroy_targets" => Ok(W8BulkSing19Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?)),
        "resolve_stack_counter_followup" => Ok(W8BulkSing19Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, node)?)),
        "creature_power_damage" => Ok(W8BulkSing19Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, node)?)),
        "ability.static.declaration-restriction.v1" => {
            let map = node.as_object().ok_or_else(|| LoweringError::native("expected object payload"))?;
            if has_exact_keys(map, K13_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS) {
                if let Ok(spec) = parse_ability_static_declaration_restriction_v1_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityStaticDeclarationRestrictionV1(spec));
                }
            }
            else if has_exact_keys(map, K23_ABILITY_STATIC_DECLARATION_RESTRICTION_KEYS) {
                if let Ok(spec) = parse_ability_static_declaration_restriction_v1_23_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::AbilityStaticDeclarationRestrictionV123(spec));
                }
            }
            Err(LoweringError::native("no matching exact-key schema for ability.static.declaration-restriction.v1"))
        }
        "linked_exile_return" => Ok(W8BulkSing19Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?)),
        "damage_each_opponent" => Ok(W8BulkSing19Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, node)?)),
        "reveal_until_opponent_creatures_goad_control" => Ok(W8BulkSing19Spec::RevealUntilOpponentCreaturesGoadControl(parse_reveal_until_opponent_creatures_goad_control_spec(schema_version, node)?)),
        "put_card_from_hand" => Ok(W8BulkSing19Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, node)?)),
        "ability.static.self-cast-restriction.v1" => Ok(W8BulkSing19Spec::AbilityStaticSelfCastRestrictionV1(parse_ability_static_self_cast_restriction_v1_spec(schema_version, node)?)),
        "create_token_batch" => Ok(W8BulkSing19Spec::CreateTokenBatch(parse_create_token_batch_spec(schema_version, node)?)),
        "cast_discarded_card_after_source_counters" => Ok(W8BulkSing19Spec::CastDiscardedCardAfterSourceCounters(parse_cast_discarded_card_after_source_counters_spec(schema_version, node)?)),
        "replacement.stack.additional-spell-copy.v1" => Ok(W8BulkSing19Spec::ReplacementStackAdditionalSpellCopyV1(parse_replacement_stack_additional_spell_copy_v1_spec(schema_version, node)?)),
        "choose_fame_or_fortune" => Ok(W8BulkSing19Spec::ChooseFameOrFortune(parse_choose_fame_or_fortune_spec(schema_version, node)?)),
        "rule.permanent-face-up.attached-prohibition.v1" => Ok(W8BulkSing19Spec::RulePermanentFaceUpAttachedProhibitionV1(parse_rule_permanent_face_up_attached_prohibition_v1_spec(schema_version, node)?)),
        "bioshift_move_plus_one_counters" => Ok(W8BulkSing19Spec::BioshiftMovePlusOneCounters(parse_bioshift_move_plus_one_counters_spec(schema_version, node)?)),
        "continuous.attached.fixed-characteristics.v1" => {
            let map = node.as_object().ok_or_else(|| LoweringError::native("expected object payload"))?;
            if has_exact_keys(map, K27_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS) {
                if let Ok(spec) = parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ContinuousAttachedFixedCharacteristicsV1(spec));
                }
            }
            else if has_exact_keys(map, K34_CONTINUOUS_ATTACHED_FIXED_CHARACTERIST_KEYS) {
                if let Ok(spec) = parse_continuous_attached_fixed_characteristics_v1_34_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ContinuousAttachedFixedCharacteristics34(spec));
                }
            }
            Err(LoweringError::native("no matching exact-key schema for continuous.attached.fixed-characteristics.v1"))
        }
        "place_counters" => Ok(W8BulkSing19Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?)),
        "create_token" => Ok(W8BulkSing19Spec::CreateToken(parse_create_token_spec(schema_version, node)?)),
        "draw" => Ok(W8BulkSing19Spec::Draw(parse_draw_spec(schema_version, node)?)),
        "order_library_top" => Ok(W8BulkSing19Spec::OrderLibraryTop(parse_order_library_top_spec(schema_version, node)?)),
        "choose_objects" => {
            let map = node.as_object().ok_or_else(|| LoweringError::native("expected object payload"))?;
            if has_exact_keys(map, K32_CHOOSE_OBJECTS_KEYS) {
                if let Ok(spec) = parse_choose_objects_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ChooseObjects(spec));
                }
            }
            else if has_exact_keys(map, K39_CHOOSE_OBJECTS_KEYS) {
                if let Ok(spec) = parse_choose_objects_39_spec(schema_version, node) {
                    return Ok(W8BulkSing19Spec::ChooseObjects39(spec));
                }
            }
            Err(LoweringError::native("no matching exact-key schema for choose_objects"))
        }
        "adjust_time_counters" => Ok(W8BulkSing19Spec::AdjustTimeCounters(parse_adjust_time_counters_spec(schema_version, node)?)),
        "search" => Ok(W8BulkSing19Spec::Search(parse_search_spec(schema_version, node)?)),
        "cast_x_nonland_entry" => Ok(W8BulkSing19Spec::CastXNonlandEntry(parse_cast_x_nonland_entry_spec(schema_version, node)?)),
        "ability.static.query-characteristic-modifier.v1" => Ok(W8BulkSing19Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v_spec(schema_version, node)?)),
        "modify_all_matching_permanents_until_end_of_turn" => Ok(W8BulkSing19Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_tu_spec(schema_version, node)?)),
        "apply_source_characteristics_until_end_of_turn" => Ok(W8BulkSing19Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?)),
        other => Err(LoweringError::native(format!("unknown w8_bulk_sing_19 tag: {other}"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let n = json!({
        "op": "last_rites_self_discard_strip_nonland",
        "player": "$controller",
        "version": 1
});
        assert!(parse_last_rites_self_discard_strip_nonland_spec(5, &n).is_err());
        assert!(parse_last_rites_self_discard_strip_nonland_spec(0, &n).is_err());
        assert!(dispatch_w8_bulk_sing_19(5, "last_rites_self_discard_strip_nonland", &n).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let n = json!({
        "authored_by": "oracle-ir-v1301",
        "capability_closure_fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa",
        "capability_profile": "commander_review",
        "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
        "dependency_trust": "capability_closure_verified",
        "face_id": "front",
        "review_status": "capability_closure_verified",
        "semantic_hash": "3a7bdc9181c4e349717e1509d474c5e71ecc360cbe506c32bdfad7c04d5c9960",
        "source_oracle_hash": "c05e9c9fc3f1abc288d228e9d4768628252733060a828cfc15e0c2682fd30c7a",
        "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
        "source_span": {
                "end": 10,
                "line": 1,
                "start": 0
        },
        "template_id": "printed-keyword-list-v1",
        "__unexpected_extra_key__": true
});
        assert!(parse_printed_keyword_list_v1_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let n = json!({
        "player": "$controller",
        "version": 1
});
        assert!(parse_last_rites_self_discard_strip_nonland_spec(6, &n).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_activation_catalog_pinned_v1_spec(6, &json!(null)).is_err());
        assert!(parse_activation_catalog_pinned_v1_spec(6, &json!([])).is_err());
        assert!(parse_activation_catalog_pinned_v1_spec(6, &json!("bad")).is_err());
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        let n = json!({
        "count": 2,
        "op": "__wrong_tag__",
        "player": "$controller"
});
        assert!(parse_scry_spec(6, &n).is_err());
        assert!(dispatch_w8_bulk_sing_19(6, "__unknown_tag__", &n).is_err());
    }

    #[test]
    fn parses_group_1_to_9() {
        let n1 = json!({
        "op": "last_rites_self_discard_strip_nonland",
        "player": "$controller",
        "version": 1
});
        let s1 = parse_last_rites_self_discard_strip_nonland_spec(6, &n1).expect("last_rites_self_discard_strip_nonland");
        assert_eq!(s1.op, "last_rites_self_discard_strip_nonland");
        let n2 = json!({
        "authored_by": "oracle-ir-v1301",
        "capability_closure_fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa",
        "capability_profile": "commander_review",
        "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
        "dependency_trust": "capability_closure_verified",
        "face_id": "front",
        "review_status": "capability_closure_verified",
        "semantic_hash": "3a7bdc9181c4e349717e1509d474c5e71ecc360cbe506c32bdfad7c04d5c9960",
        "source_oracle_hash": "c05e9c9fc3f1abc288d228e9d4768628252733060a828cfc15e0c2682fd30c7a",
        "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
        "source_span": {
                "end": 10,
                "line": 1,
                "start": 0
        },
        "template_id": "printed-keyword-list-v1"
});
        let s2 = parse_printed_keyword_list_v1_spec(6, &n2).expect("printed-keyword-list-v1");
        assert_eq!(s2.template_id, "printed-keyword-list-v1");
        let n3 = json!({
        "ability": {
                "ability_id": "ab4",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "332716fb-cc1c-4a6f-b7d4-bd7f13cfa438:ability:ab4",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "Sacrifice this Aura",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Target creature gains protection from the chosen color until end of turn.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 3,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Sacrifice this Aura: Target creature gains protection from the chosen color until end of turn.",
                "sacrifice_source": true,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                        "categories": [
                                "permanent"
                        ],
                        "count": 1,
                        "types_any": [
                                "creature"
                        ],
                        "zones": [
                                "battlefield"
                        ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "schema_version": 1
});
        let s3 = parse_activation_catalog_pinned_v1_spec(6, &n3).expect("activation.catalog.pinned.v1");
        assert_eq!(s3.handler_id, "activation.catalog.pinned.v1");
        let n4 = json!({
        "count": 2,
        "op": "scry",
        "player": "$controller"
});
        let s4 = parse_scry_spec(6, &n4).expect("scry");
        assert_eq!(s4.op, "scry");
        let n5 = json!({
        "controller": "$controller",
        "next_creature_cast_entry_counter": 1,
        "op": "delayed_trigger"
});
        let s5 = parse_delayed_trigger_spec(6, &n5).expect("delayed_trigger");
        assert_eq!(s5.op, "delayed_trigger");
        let n6 = json!({
        "ability": {
                "ability_id": "ab1",
                "cost_text": "{T}",
                "effect_text": "Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.",
                "life_payment": 0,
                "line_index": 0,
                "mana_cost": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "modes": [
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 1,
                                        "G": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                }
                        }
                ],
                "oracle_line": "{T}: Add {C}. Spend this mana only to cast a colorless spell or to activate an ability.",
                "sacrifice_source": false,
                "spend_restriction": "colorless_spell_or_ability",
                "tap_source": true
        },
        "event": "activate",
        "handler_id": "ability.activated.mana.fixed-output.v1",
        "schema_version": 1
});
        let s6 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n6).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s6.handler_id, "ability.activated.mana.fixed-output.v1");
        let n7 = json!({
        "op": "mixed_target_owner_library_position",
        "schema_version": 1,
        "target": "$target.0"
});
        let s7 = parse_mixed_target_owner_library_position_spec(6, &n7).expect("mixed_target_owner_library_position");
        assert_eq!(s7.op, "mixed_target_owner_library_position");
        let n8 = json!({
        "ability": {
                "ability_id": "ab1",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "377d9245-9a70-4e35-9ed1-308565fc1acc:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "This artifact deals 1 damage to target player or planeswalker. It deals 3 damage instead if you control artifacts named Crown of Empires and Throne of Empires.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 0,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{T}: This artifact deals 1 damage to target player or planeswalker. It deals 3 damage instead if you control artifacts named Crown of Empires and Throne of Empires.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "schema_version": 1
});
        let s8 = parse_activation_catalog_pinned_v1_08_spec(6, &n8).expect("activation.catalog.pinned.v1");
        assert_eq!(s8.handler_id, "activation.catalog.pinned.v1");
        let n9 = json!({
        "end_combat_block_counterparts": {
                "op": "resolve_end_combat_block_counterparts",
                "result": "destroy",
                "schema_version": 1,
                "source": "$source"
        },
        "op": "destroy_targets"
});
        let s9 = parse_destroy_targets_spec(6, &n9).expect("destroy_targets");
        assert_eq!(s9.op, "destroy_targets");
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
        "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add {R}{R}. Spend this mana only to cast Dwarf, Equipment, and Saga spells.",
                "life_payment": 0,
                "line_index": 1,
                "mana_cost": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "modes": [
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 0,
                                        "R": 2,
                                        "U": 0,
                                        "W": 0
                                }
                        }
                ],
                "oracle_line": "{T}: Add {R}{R}. Spend this mana only to cast Dwarf, Equipment, and Saga spells.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|spell.subtypes_any=dwarf,equipment,saga",
                "tap_source": true
        },
        "event": "activate",
        "handler_id": "ability.activated.mana.fixed-output.v1",
        "schema_version": 1
});
        let s10 = parse_ability_activated_mana_fixed_output_v1_10_spec(6, &n10).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s10.handler_id, "ability.activated.mana.fixed-output.v1");
        let n11 = json!({
        "followups": [
                {
                        "actor": "$controller",
                        "op": "prohibit_casting_until_end_of_turn",
                        "player": "$target.current_controller.0",
                        "restriction": {
                                "player_scope": "target",
                                "schema_version": 1,
                                "spell_kind": "any"
                        }
                }
        ],
        "op": "resolve_stack_counter_followup",
        "schema_version": 1,
        "stack": "$target.0"
});
        let s11 = parse_resolve_stack_counter_followup_spec(6, &n11).expect("resolve_stack_counter_followup");
        assert_eq!(s11.op, "resolve_stack_counter_followup");
        let n12 = json!({
        "creature_power_bite_committed_excess_elf_warriors": 1,
        "kind": "bite",
        "op": "creature_power_damage",
        "source": "$target.0",
        "source_lki": null,
        "target": "$target.1",
        "target_must_be_creature": true
});
        let s12 = parse_creature_power_damage_spec(6, &n12).expect("creature_power_damage");
        assert_eq!(s12.op, "creature_power_damage");
        let n13 = json!({
        "event": "combat.declaration",
        "fragment": {
                "kind": "declaration_restriction",
                "value": {
                        "applies_when_condition": true,
                        "condition": {
                                "compare_player": null,
                                "exclude_source": true,
                                "kind": "battlefield_count",
                                "maximum": 0,
                                "minimum": 0,
                                "player": "source_controller",
                                "predicates_any": [
                                        {
                                                "additional_stats": [],
                                                "colors_any": [],
                                                "colors_none": [],
                                                "enchanted": null,
                                                "goaded": null,
                                                "has_any_counter": null,
                                                "keywords_any": [],
                                                "keywords_none": [],
                                                "stat": null,
                                                "subtypes_any": [],
                                                "subtypes_none": [],
                                                "supertypes_any": [],
                                                "supertypes_none": [],
                                                "tapped": null,
                                                "token": null,
                                                "types_any": [
                                                        "Creature"
                                                ],
                                                "types_none": []
                                        }
                                ]
                        },
                        "count": 0,
                        "declarations": [
                                "block"
                        ],
                        "includes_planeswalkers": false,
                        "matching": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "mode": "prohibit",
                        "opposing": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "option_relation": null,
                        "scope": "source_option",
                        "subject": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "template_id": "intrinsic-no-other-creature-evasion-v1"
                }
        },
        "handler_id": "ability.static.declaration-restriction.v1",
        "schema_version": 1
});
        let s13 = parse_ability_static_declaration_restriction_v1_spec(6, &n13).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s13.handler_id, "ability.static.declaration-restriction.v1");
        let n14 = json!({
        "ability": {
                "ability_id": "ab3",
                "cost_text": "Pay 1 life",
                "effect_text": "Add {C}. Spend this mana only to cast a spell from your graveyard.",
                "life_payment": 1,
                "line_index": 2,
                "mana_cost": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "modes": [
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 1,
                                        "G": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                }
                        }
                ],
                "oracle_line": "Pay 1 life: Add {C}. Spend this mana only to cast a spell from your graveyard.",
                "sacrifice_source": false,
                "spend_restriction": "graveyard_spell_only",
                "tap_source": false
        },
        "event": "activate",
        "handler_id": "ability.activated.mana.fixed-output.v1",
        "schema_version": 1
});
        let s14 = parse_ability_activated_mana_fixed_output_v1_14_spec(6, &n14).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s14.handler_id, "ability.activated.mana.fixed-output.v1");
        let n15 = json!({
        "binding_id": "blink:c89dfb25f6b7e85e4e74bde7",
        "op": "linked_exile_return",
        "phase": "return",
        "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 12,
                "tapped": false,
                "timing": "next_end_step"
        }
});
        let s15 = parse_linked_exile_return_spec(6, &n15).expect("linked_exile_return");
        assert_eq!(s15.op, "linked_exile_return");
        let n16 = json!({
        "amount": 1,
        "op": "damage_each_opponent",
        "source": "$source"
});
        let s16 = parse_damage_each_opponent_spec(6, &n16).expect("damage_each_opponent");
        assert_eq!(s16.op, "damage_each_opponent");
        let n17 = json!({
        "op": "reveal_until_opponent_creatures_goad_control",
        "player": "$controller",
        "schema_version": 1
});
        let s17 = parse_reveal_until_opponent_creatures_goad_control_spec(6, &n17).expect("reveal_until_opponent_creatures_goad_control");
        assert_eq!(s17.op, "reveal_until_opponent_creatures_goad_control");
        let n18 = json!({
        "followup": {
                "departure": "bottom_then_reflexive_draw",
                "end_step": "next",
                "haste_duration": "zone_object",
                "reflexive": {
                        "effects": [
                                {
                                        "count": 1,
                                        "op": "draw",
                                        "player": "$controller",
                                        "private": true
                                }
                        ],
                        "kind": "reflexive_trigger_program",
                        "mechanic_ids": [
                                "cr-121-drawing-a-card"
                        ],
                        "schema_version": 1,
                        "target_schema": null
                }
        },
        "op": "put_card_from_hand",
        "player": "$controller",
        "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "creature"
                ],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "schema_version": 7,
        "tapped": false
});
        let s18 = parse_put_card_from_hand_spec(6, &n18).expect("put_card_from_hand");
        assert_eq!(s18.op, "put_card_from_hand");
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
        "event": "cast.restriction",
        "handler_id": "ability.static.self-cast-restriction.v1",
        "intrinsic_condition_version": 3,
        "schema_version": 1,
        "source_condition": {
                "amount": null,
                "counter_name": null,
                "kind": "controller_turn",
                "schema_version": 1
        }
});
        let s19 = parse_ability_static_self_cast_restriction_v1_spec(6, &n19).expect("ability.static.self-cast-restriction.v1");
        assert_eq!(s19.handler_id, "ability.static.self-cast-restriction.v1");
        let n20 = json!({
        "controller": "$controller",
        "copy_batch": {
                "kind": "announced_opponent_creatures",
                "schema_version": 2
        },
        "op": "create_token_batch"
});
        let s20 = parse_create_token_batch_spec(6, &n20).expect("create_token_batch");
        assert_eq!(s20.op, "create_token_batch");
        let n21 = json!({
        "op": "cast_discarded_card_after_source_counters",
        "player": "$controller",
        "schema_version": 1
});
        let s21 = parse_cast_discarded_card_after_source_counters_spec(6, &n21).expect("cast_discarded_card_after_source_counters");
        assert_eq!(s21.op, "cast_discarded_card_after_source_counters");
        let n22 = json!({
        "event": "stack.copy.spell",
        "handler_id": "replacement.stack.additional-spell-copy.v1",
        "schema_version": 1
});
        let s22 = parse_replacement_stack_additional_spell_copy_v1_spec(6, &n22).expect("replacement.stack.additional-spell-copy.v1");
        assert_eq!(s22.handler_id, "replacement.stack.additional-spell-copy.v1");
        let n23 = json!({
        "event": "combat.declaration",
        "fragment": {
                "kind": "declaration_restriction",
                "value": {
                        "applies_when_condition": true,
                        "condition": null,
                        "count": 2,
                        "declarations": [
                                "block"
                        ],
                        "includes_planeswalkers": false,
                        "matching": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "mode": "minimum_total_selections",
                        "opposing": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "option_relation": null,
                        "scope": "self",
                        "subject": {
                                "additional_stats": [],
                                "colors_any": [],
                                "colors_none": [],
                                "enchanted": null,
                                "goaded": null,
                                "has_any_counter": null,
                                "keywords_any": [],
                                "keywords_none": [],
                                "stat": null,
                                "subtypes_any": [],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                        },
                        "template_id": "intrinsic-block-not-alone-v1"
                }
        },
        "handler_id": "ability.static.declaration-restriction.v1",
        "schema_version": 1
});
        let s23 = parse_ability_static_declaration_restriction_v1_23_spec(6, &n23).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s23.handler_id, "ability.static.declaration-restriction.v1");
        let n24 = json!({
        "op": "choose_fame_or_fortune",
        "player": "$controller",
        "schema_version": 1,
        "treasure": {
                "characteristics": {
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                        "literal_token_name_version": 1,
                        "type_line": "Token Artifact \u{2014} Treasure"
                },
                "controller": "$controller",
                "name": "Treasure Token",
                "op": "create_token",
                "quantity": 1
        }
});
        let s24 = parse_choose_fame_or_fortune_spec(6, &n24).expect("choose_fame_or_fortune");
        assert_eq!(s24.op, "choose_fame_or_fortune");
        let n25 = json!({
        "event": "permanent.face_up.admission",
        "handler_id": "rule.permanent-face-up.attached-prohibition.v1",
        "schema_version": 1
});
        let s25 = parse_rule_permanent_face_up_attached_prohibition_v1_spec(6, &n25).expect("rule.permanent-face-up.attached-prohibition.v1");
        assert_eq!(s25.handler_id, "rule.permanent-face-up.attached-prohibition.v1");
        let n26 = json!({
        "op": "bioshift_move_plus_one_counters",
        "player": "$controller",
        "version": 1
});
        let s26 = parse_bioshift_move_plus_one_counters_spec(6, &n26).expect("bioshift_move_plus_one_counters");
        assert_eq!(s26.op, "bioshift_move_plus_one_counters");
        let n27 = json!({
        "condition": {
                "relation": "source_attached_object",
                "types_all": [
                        "creature"
                ]
        },
        "event": "characteristics.evaluate",
        "handler_id": "continuous.attached.fixed-characteristics.v1",
        "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 0,
                "quantity": {
                        "counter_name": "rev",
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": null,
                        "schema_version": 1,
                        "scope": "source_counter"
                },
                "quantity_power": 1,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
        },
        "schema_version": 1
});
        let s27 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n27).expect("continuous.attached.fixed-characteristics.v1");
        assert_eq!(s27.handler_id, "continuous.attached.fixed-characteristics.v1");
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
        "amount": 1,
        "card": "$source.zone_object",
        "cast_spell_color_counter_version": 1,
        "counter": "+1/+1",
        "op": "place_counters",
        "source": "$source"
});
        let s28 = parse_place_counters_spec(6, &n28).expect("place_counters");
        assert_eq!(s28.op, "place_counters");
        let n29 = json!({
        "characteristics": {
                "colors": [
                        "W"
                ],
                "keywords": [
                        "Flying"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Spirit"
        },
        "controller": "$controller",
        "name": "Spirit Token",
        "op": "create_token",
        "quantity": 1,
        "tapped": true
});
        let s29 = parse_create_token_spec(6, &n29).expect("create_token");
        assert_eq!(s29.op, "create_token");
        let n30 = json!({
        "count": 1,
        "op": "draw",
        "player": "$controller",
        "private": true
});
        let s30 = parse_draw_spec(6, &n30).expect("draw");
        assert_eq!(s30.op, "draw");
        let n31 = json!({
        "count": 5,
        "op": "order_library_top",
        "paid_private_top_cycle": 1,
        "player": "$controller"
});
        let s31 = parse_order_library_top_spec(6, &n31).expect("order_library_top");
        assert_eq!(s31.op, "order_library_top");
        let n32 = json!({
        "op": "choose_objects",
        "opponent_upkeep_impulse_draw_replacement": 1
});
        let s32 = parse_choose_objects_spec(6, &n32).expect("choose_objects");
        assert_eq!(s32.op, "choose_objects");
        let n33 = json!({
        "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "40fbcf4b-d79e-4e6b-bcec-1d1544b3c4a2:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "Remove a fade counter from this enchantment",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Target opponent exiles a card from their hand. Activate only as a sorcery.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Remove a fade counter from this enchantment: Target opponent exiles a card from their hand. Activate only as a sorcery.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": true,
                "source_counter_removal_cost": {
                        "amount": 1,
                        "counter_name": "fade",
                        "schema_version": 1
                },
                "tap_source": false,
                "target_schema": {
                        "categories": [
                                "player"
                        ],
                        "count": 1,
                        "player_relation": "opponent",
                        "zones": [
                                "player"
                        ]
                },
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "schema_version": 1
});
        let s33 = parse_activation_catalog_pinned_v1_33_spec(6, &n33).expect("activation.catalog.pinned.v1");
        assert_eq!(s33.handler_id, "activation.catalog.pinned.v1");
        let n34 = json!({
        "condition": {
                "relation": "source_attached_object",
                "types_all": [
                        "creature"
                ]
        },
        "event": "characteristics.evaluate",
        "handler_id": "continuous.attached.fixed-characteristics.v1",
        "modifier": {
                "add_abilities": [
                        "Artifact Landwalk"
                ],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 2,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
        },
        "schema_version": 1
});
        let s34 = parse_continuous_attached_fixed_characteristics_v1_34_spec(6, &n34).expect("continuous.attached.fixed-characteristics.v1");
        assert_eq!(s34.handler_id, "continuous.attached.fixed-characteristics.v1");
        let n35 = json!({
        "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "416f49e2-feb1-43e7-befc-b0e02181b202:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{1}{W}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Equipped creature phases out.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 1,
                        "R": 0,
                        "U": 0,
                        "W": 1
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "Astral Projection \u{2014} {1}{W}: Equipped creature phases out.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "schema_version": 1
});
        let s35 = parse_activation_catalog_pinned_v1_35_spec(6, &n35).expect("activation.catalog.pinned.v1");
        assert_eq!(s35.handler_id, "activation.catalog.pinned.v1");
        let n36 = json!({
        "amount": 2,
        "direction": "remove",
        "op": "adjust_time_counters",
        "schema_version": 1,
        "scope": "each",
        "source": "$source"
});
        let s36 = parse_adjust_time_counters_spec(6, &n36).expect("adjust_time_counters");
        assert_eq!(s36.op, "adjust_time_counters");
    }

    #[test]
    fn parses_group_37_to_45() {
        let n37 = json!({
        "ability": {
                "ability_id": "ab3",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color. Spend this mana only to cast a Cleric, Rogue, Warrior, or Wizard spell or to activate an ability of a Cleric, Rogue, Warrior, or Wizard.",
                "life_payment": 0,
                "line_index": 2,
                "mana_cost": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "modes": [
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 1
                                }
                        },
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 0,
                                        "R": 0,
                                        "U": 1,
                                        "W": 0
                                }
                        },
                        {
                                "bundle": {
                                        "B": 1,
                                        "C": 0,
                                        "G": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                }
                        },
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 0,
                                        "R": 1,
                                        "U": 0,
                                        "W": 0
                                }
                        },
                        {
                                "bundle": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 1,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                }
                        }
                ],
                "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Cleric, Rogue, Warrior, or Wizard spell or to activate an ability of a Cleric, Rogue, Warrior, or Wizard.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|ability.subtypes_any=cleric,rogue,warrior,wizard|spell.subtypes_any=cleric,rogue,warrior,wizard",
                "tap_source": true
        },
        "event": "activate",
        "handler_id": "ability.activated.mana.fixed-output.v1",
        "schema_version": 1
});
        let s37 = parse_ability_activated_mana_fixed_output_v1_37_spec(6, &n37).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s37.handler_id, "ability.activated.mana.fixed-output.v1");
        let n38 = json!({
        "count": {
                "maximum": 1,
                "minimum": 1
        },
        "destination": "battlefield",
        "op": "search",
        "paid_creature_entry_counter": true,
        "reveal": false,
        "schema_version": 26,
        "selector": {
                "types": [
                        "creature"
                ]
        },
        "shuffle_after": true,
        "zone": "library"
});
        let s38 = parse_search_spec(6, &n38).expect("search");
        assert_eq!(s38.op, "search");
        let n39 = json!({
        "op": "choose_objects",
        "opponent_greatest_power_destruction": 1,
        "player": "$controller"
});
        let s39 = parse_choose_objects_39_spec(6, &n39).expect("choose_objects");
        assert_eq!(s39.op, "choose_objects");
        let n40 = json!({
        "op": "cast_x_nonland_entry",
        "player": "$controller",
        "schema_version": 1
});
        let s40 = parse_cast_x_nonland_entry_spec(6, &n40).expect("cast_x_nonland_entry");
        assert_eq!(s40.op, "cast_x_nonland_entry");
        let n41 = json!({
        "ability": {
                "ability_id": "ab1",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "4380df08-7be4-48ca-9783-d644fd2ea27d:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Draw a card, then discard a card. If you discarded an instant or sorcery card this way, each opponent loses 1 life and you gain 1 life.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 0,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{T}: Draw a card, then discard a card. If you discarded an instant or sorcery card this way, each opponent loses 1 life and you gain 1 life.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "schema_version": 1
});
        let s41 = parse_activation_catalog_pinned_v1_41_spec(6, &n41).expect("activation.catalog.pinned.v1");
        assert_eq!(s41.handler_id, "activation.catalog.pinned.v1");
        let n42 = json!({
        "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "announced_x_symbols": 1,
                "builtin_semantic_key": "43b8456a-3333-4936-a09c-324327619c36:ability:ab2",
                "choices": [
                        {
                                "another": true,
                                "card_type": null,
                                "count": 1,
                                "kind": "sacrifice_one",
                                "predicate": {
                                        "colors_all": [],
                                        "colors_any": [],
                                        "controller": "$actor",
                                        "exclude_ref": null,
                                        "excluded_types": [],
                                        "include_phased_out": false,
                                        "keywords_all": [],
                                        "known_to_actor": true,
                                        "owner": null,
                                        "subtypes_all": [],
                                        "supertypes_all": [],
                                        "tapped": null,
                                        "token": null,
                                        "types_all": [],
                                        "types_any": [
                                                "creature"
                                        ],
                                        "zones": [
                                                "battlefield"
                                        ]
                                },
                                "zone": "battlefield"
                        }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{X}{B/G}, {T}, Sacrifice another creature",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Search your library for a creature card with mana value X or less, put it onto the battlefield, then shuffle. Activate only as a sorcery.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 1,
                "loyalty_delta": null,
                "mana": {
                        "B": 0,
                        "C": 0,
                        "G": 0,
                        "GENERIC": 0,
                        "R": 0,
                        "U": 0,
                        "W": 0
                },
                "mana_ability": false,
                "mana_cost_options": [
                        {
                                "id": "complex-1",
                                "life_payment": 0,
                                "requirements": {
                                        "B": 0,
                                        "C": 0,
                                        "G": 1,
                                        "GENERIC": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                },
                                "schema_version": 1,
                                "snow_payment": 0
                        },
                        {
                                "id": "complex-2",
                                "life_payment": 0,
                                "requirements": {
                                        "B": 1,
                                        "C": 0,
                                        "G": 0,
                                        "GENERIC": 0,
                                        "R": 0,
                                        "U": 0,
                                        "W": 0
                                },
                                "schema_version": 1,
                                "snow_payment": 0
                        }
                ],
                "mana_spend_restriction": null,
                "oracle_line": "{X}{B/G}, {T}, Sacrifice another creature: Search your library for a creature card with mana value X or less, put it onto the battlefield, then shuffle. Activate only as a sorcery.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": true,
                "tap_source": true,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": [
                        "battlefield"
                ]
        },
        "event": "activate",
        "handler_id": "activation.catalog.pinned.v1",
        "requires_complete_card_program": true,
        "schema_version": 1
});
        let s42 = parse_activation_catalog_pinned_v1_42_spec(6, &n42).expect("activation.catalog.pinned.v1");
        assert_eq!(s42.handler_id, "activation.catalog.pinned.v1");
        let n43 = json!({
        "event": "continuous",
        "fragment": {
                "kind": "query_characteristic_modifier",
                "value": {
                        "add_abilities": [],
                        "calculation": "per_matching_object",
                        "minimum_count": 0,
                        "power": 1,
                        "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "query": {
                                        "colors_all": [],
                                        "colors_any": [],
                                        "controller": null,
                                        "exclude_ref": null,
                                        "excluded_types": [],
                                        "include_phased_out": false,
                                        "keywords_all": [],
                                        "known_to_actor": null,
                                        "owner": null,
                                        "subtypes_all": [],
                                        "supertypes_all": [],
                                        "tapped": null,
                                        "token": null,
                                        "types_all": [
                                                "creature"
                                        ],
                                        "types_any": [],
                                        "zones": [
                                                "battlefield"
                                        ]
                                },
                                "schema_version": 1,
                                "scope": "controller_zone"
                        },
                        "schema_version": 1,
                        "toughness": 1
                }
        },
        "handler_id": "ability.static.query-characteristic-modifier.v1",
        "schema_version": 1
});
        let s43 = parse_ability_static_query_characteristic_modifier_v_spec(6, &n43).expect("ability.static.query-characteristic-modifier.v1");
        assert_eq!(s43.handler_id, "ability.static.query-characteristic-modifier.v1");
        let n44 = json!({
        "attack_food_stats_version": 1,
        "food_followup": {
                "entry_query": {
                        "artifact_subtype": "food",
                        "event": "artifact_subtype_entered",
                        "excluded_types": [],
                        "reduction": "count",
                        "relation": "controller",
                        "schema_version": 12,
                        "types_all": [],
                        "types_any": []
                },
                "power": 2,
                "toughness": 2,
                "untap": true
        },
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "power": 1,
        "predicate": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "state_predicate": {
                        "attacking": true,
                        "blocking": null,
                        "counter_name": null,
                        "enchanted": null,
                        "entered_this_turn": false,
                        "equipped": null,
                        "minimum_counter_count": null,
                        "modified": null,
                        "monstrous": null,
                        "tapped": null
                },
                "subtypes_all": [],
                "subtypes_any": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "creature"
                ],
                "types_any": [],
                "zones": [
                        "battlefield"
                ]
        },
        "toughness": 1
});
        let s44 = parse_modify_all_matching_permanents_until_end_of_tu_spec(6, &n44).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s44.op, "modify_all_matching_permanents_until_end_of_turn");
        let n45 = json!({
        "base_power": null,
        "base_toughness": null,
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "power": 2,
        "set_card_types": null,
        "set_colors": null,
        "set_subtypes": null,
        "toughness": 2
});
        let s45 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n45).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s45.op, "apply_source_characteristics_until_end_of_turn");
    }

}
