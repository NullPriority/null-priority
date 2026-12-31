//! W8_HOOKLIST:
//! Additive Wave 9B-14 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `0`..`7`,
//! sorted ascending by `oracle_id`, slice `[225:270]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9b_14_bulk_sing_24.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `create_token` (oracle `35807c14...`) -> `CreateToken01Spec`
//!  2. `ability.activated.mana.fixed-output.v1` (oracle `359a570e...`) -> `AbilityActivatedManaFixedOutputV102Spec`
//!  3. `ability.trigger.ward.fixed-nonmana.v1` (oracle `35b3ae1c...`) -> `AbilityTriggerWardFixedNonmanaV1Spec`
//!  4. `resolve_stack_counter_followup` (oracle `35e2f82e...`) -> `ResolveStackCounterFollowup04Spec`
//!  5. `activation.catalog.pinned.v1` (oracle `367faa8c...`) -> `ActivationCatalogPinnedV105Spec`
//!  6. `ability.activated.mana.spend-rule.v4` (oracle `36937483...`) -> `AbilityActivatedManaSpendRuleV4Spec`
//!  7. `activation.catalog.pinned.v1` (oracle `36b19ec0...`) -> `ActivationCatalogPinnedV107Spec`
//!  8. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `36d641d4...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//!  9. `apply_if_public_condition` (oracle `3708eaae...`) -> `ApplyIfPublicConditionSpec`
//! 10. `choose_objects` (oracle `370c5e5f...`) -> `ChooseObjectsSpec`
//! 11. `ability.static.declaration-restriction.v1` (oracle `37165859...`) -> `AbilityStaticDeclarationRestrictionV111Spec`
//! 12. `phase_out_permanent` (oracle `371c993a...`) -> `PhaseOutPermanentSpec`
//! 13. `damage_fixed_set` (oracle `37331d0e...`) -> `DamageFixedSetSpec`
//! 14. `mixed_target_owner_library_position` (oracle `377179d5...`) -> `MixedTargetOwnerLibraryPositionSpec`
//! 15. `activation.catalog.pinned.v1` (oracle `377d9245...`) -> `ActivationCatalogPinnedV115Spec`
//! 16. `activation.catalog.pinned.v1` (oracle `37a40a53...`) -> `ActivationCatalogPinnedV116Spec`
//! 17. `creature_power_damage` (oracle `3836cf33...`) -> `CreaturePowerDamage17Spec`
//! 18. `choose_cards_apnap` (oracle `3891a3b6...`) -> `ChooseCardsApnapSpec`
//! 19. `prevention.damage.all.v1` (oracle `38a71429...`) -> `PreventionDamageAllV1Spec`
//! 20. `activation.catalog.pinned.v1` (oracle `38c83332...`) -> `ActivationCatalogPinnedV120Spec`
//! 21. `destroy_targets` (oracle `39050823...`) -> `DestroyTargetsSpec`
//! 22. `ability.activated.mana.fixed-output.v1` (oracle `392f6cd3...`) -> `AbilityActivatedManaFixedOutputV122Spec`
//! 23. `resolve_stack_counter_followup` (oracle `3966bd03...`) -> `ResolveStackCounterFollowup23Spec`
//! 24. `creature_power_damage` (oracle `39ab72e2...`) -> `CreaturePowerDamage24Spec`
//! 25. `ability.static.declaration-restriction.v1` (oracle `39b359c1...`) -> `AbilityStaticDeclarationRestrictionV125Spec`
//! 26. `ability.activated.mana.fixed-output.v1` (oracle `3a25d1e2...`) -> `AbilityActivatedManaFixedOutputV126Spec`
//! 27. `etb_each_opponent_party_drain` (oracle `3a3cb6fe...`) -> `EtbEachOpponentPartyDrainSpec`
//! 28. `linked_exile_return` (oracle `3aeba3c2...`) -> `LinkedExileReturnSpec`
//! 29. `damage_each_opponent` (oracle `3b17da84...`) -> `DamageEachOpponentSpec`
//! 30. `reveal_until_opponent_creatures_goad_control` (oracle `3b21abb0...`) -> `RevealUntilOpponentCreaturesGoadControlSpec`
//! 31. `put_card_from_hand` (oracle `3b2e3deb...`) -> `PutCardFromHandSpec`
//! 32. `grim_contest_toughness_mutual_damage` (oracle `3b78f940...`) -> `GrimContestToughnessMutualDamageSpec`
//! 33. `ability.static.self-cast-restriction.v1` (oracle `3ba50802...`) -> `AbilityStaticSelfCastRestrictionV1Spec`
//! 34. `create_token_batch` (oracle `3bb32408...`) -> `CreateTokenBatchSpec`
//! 35. `place_counters` (oracle `3bba3b36...`) -> `PlaceCounters35Spec`
//! 36. `replacement.stack.additional-spell-copy.v1` (oracle `3ca8113b...`) -> `ReplacementStackAdditionalSpellCopyV1Spec`
//! 37. `ability.static.declaration-restriction.v1` (oracle `3cd13364...`) -> `AbilityStaticDeclarationRestrictionV137Spec`
//! 38. `choose_fame_or_fortune` (oracle `3d1b09a3...`) -> `ChooseFameOrFortuneSpec`
//! 39. `rule.permanent-face-up.attached-prohibition.v1` (oracle `3d240726...`) -> `RulePermanentFaceUpAttachedProhibitionV1Spec`
//! 40. `bioshift_move_plus_one_counters` (oracle `3da604fc...`) -> `BioshiftMovePlusOneCountersSpec`
//! 41. `continuous.attached.fixed-characteristics.v1` (oracle `3db40361...`) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//! 42. `reanimate` (oracle `3e5cd60f...`) -> `ReanimateSpec`
//! 43. `place_counters` (oracle `3ed41d2d...`) -> `PlaceCounters43Spec`
//! 44. `create_token` (oracle `3ee451e7...`) -> `CreateToken44Spec`
//! 45. `draw` (oracle `3f4d6f91...`) -> `DrawSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_24;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "create_token#01" => super::w8_bulk_sing_24::parse_create_token_01_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#02" => super::w8_bulk_sing_24::parse_ability_activated_mana_fixed_output_v1_02_spec(ctx.schema_version, node)
//!      - "ability.trigger.ward.fixed-nonmana.v1" => super::w8_bulk_sing_24::parse_ability_trigger_ward_fixed_nonmana_v1_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup#04" => super::w8_bulk_sing_24::parse_resolve_stack_counter_followup_04_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#05" => super::w8_bulk_sing_24::parse_activation_catalog_pinned_v1_05_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.spend-rule.v4" => super::w8_bulk_sing_24::parse_ability_activated_mana_spend_rule_v4_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#07" => super::w8_bulk_sing_24::parse_activation_catalog_pinned_v1_07_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_24::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_sing_24::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_sing_24::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1#11" => super::w8_bulk_sing_24::parse_ability_static_declaration_restriction_v1_11_spec(ctx.schema_version, node)
//!      - "phase_out_permanent" => super::w8_bulk_sing_24::parse_phase_out_permanent_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_sing_24::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "mixed_target_owner_library_position" => super::w8_bulk_sing_24::parse_mixed_target_owner_library_position_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#15" => super::w8_bulk_sing_24::parse_activation_catalog_pinned_v1_15_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#16" => super::w8_bulk_sing_24::parse_activation_catalog_pinned_v1_16_spec(ctx.schema_version, node)
//!      - "creature_power_damage#17" => super::w8_bulk_sing_24::parse_creature_power_damage_17_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_sing_24::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "prevention.damage.all.v1" => super::w8_bulk_sing_24::parse_prevention_damage_all_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#20" => super::w8_bulk_sing_24::parse_activation_catalog_pinned_v1_20_spec(ctx.schema_version, node)
//!      - "destroy_targets" => super::w8_bulk_sing_24::parse_destroy_targets_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#22" => super::w8_bulk_sing_24::parse_ability_activated_mana_fixed_output_v1_22_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup#23" => super::w8_bulk_sing_24::parse_resolve_stack_counter_followup_23_spec(ctx.schema_version, node)
//!      - "creature_power_damage#24" => super::w8_bulk_sing_24::parse_creature_power_damage_24_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1#25" => super::w8_bulk_sing_24::parse_ability_static_declaration_restriction_v1_25_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#26" => super::w8_bulk_sing_24::parse_ability_activated_mana_fixed_output_v1_26_spec(ctx.schema_version, node)
//!      - "etb_each_opponent_party_drain" => super::w8_bulk_sing_24::parse_etb_each_opponent_party_drain_spec(ctx.schema_version, node)
//!      - "linked_exile_return" => super::w8_bulk_sing_24::parse_linked_exile_return_spec(ctx.schema_version, node)
//!      - "damage_each_opponent" => super::w8_bulk_sing_24::parse_damage_each_opponent_spec(ctx.schema_version, node)
//!      - "reveal_until_opponent_creatures_goad_control" => super::w8_bulk_sing_24::parse_reveal_until_opponent_creatures_goad_control_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_sing_24::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "grim_contest_toughness_mutual_damage" => super::w8_bulk_sing_24::parse_grim_contest_toughness_mutual_damage_spec(ctx.schema_version, node)
//!      - "ability.static.self-cast-restriction.v1" => super::w8_bulk_sing_24::parse_ability_static_self_cast_restriction_v1_spec(ctx.schema_version, node)
//!      - "create_token_batch" => super::w8_bulk_sing_24::parse_create_token_batch_spec(ctx.schema_version, node)
//!      - "place_counters#35" => super::w8_bulk_sing_24::parse_place_counters_35_spec(ctx.schema_version, node)
//!      - "replacement.stack.additional-spell-copy.v1" => super::w8_bulk_sing_24::parse_replacement_stack_additional_spell_copy_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1#37" => super::w8_bulk_sing_24::parse_ability_static_declaration_restriction_v1_37_spec(ctx.schema_version, node)
//!      - "choose_fame_or_fortune" => super::w8_bulk_sing_24::parse_choose_fame_or_fortune_spec(ctx.schema_version, node)
//!      - "rule.permanent-face-up.attached-prohibition.v1" => super::w8_bulk_sing_24::parse_rule_permanent_face_up_attached_prohibition_v1_spec(ctx.schema_version, node)
//!      - "bioshift_move_plus_one_counters" => super::w8_bulk_sing_24::parse_bioshift_move_plus_one_counters_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_sing_24::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_sing_24::parse_reanimate_spec(ctx.schema_version, node)
//!      - "place_counters#43" => super::w8_bulk_sing_24::parse_place_counters_43_spec(ctx.schema_version, node)
//!      - "create_token#44" => super::w8_bulk_sing_24::parse_create_token_44_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_sing_24::parse_draw_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_24_SCHEMA_VERSION: u16 = 6;

const K01_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K03_ABILITY_TRIGGER_WARD_FIXED_NONMANA_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K04_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K05_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K06_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K07_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K08_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K09_APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K10_CHOOSE_OBJECTS_KEYS: &[&str] = &["card", "colored_hand_reveal_shrink", "colored_hand_reveal_shrink_version", "op"];
const K11_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K12_PHASE_OUT_PERMANENT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const K13_DAMAGE_FIXED_SET_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K14_MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS: &[&str] = &["op", "schema_version", "target"];
const K15_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K16_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K17_CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K18_CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "grant_linked_normal_play", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const K19_PREVENTION_DAMAGE_ALL_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K20_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K21_DESTROY_TARGETS_KEYS: &[&str] = &["end_combat_block_counterparts", "op"];
const K22_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K23_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["followups", "op", "schema_version", "stack"];
const K24_CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["creature_power_bite_committed_excess_elf_warriors", "kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K25_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K26_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K27_ETB_EACH_OPPONENT_PARTY_DRAIN_KEYS: &[&str] = &["etb_each_opponent_effect", "etb_each_opponent_effect_version", "op"];
const K28_LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K29_DAMAGE_EACH_OPPONENT_KEYS: &[&str] = &["amount", "op", "source"];
const K30_REVEAL_UNTIL_OPPONENT_CREATURES_GOAD_CONTROL_KEYS: &[&str] = &["op", "player", "schema_version"];
const K31_PUT_CARD_FROM_HAND_KEYS: &[&str] = &["followup", "op", "player", "query", "schema_version", "tapped"];
const K32_GRIM_CONTEST_TOUGHNESS_MUTUAL_DAMAGE_KEYS: &[&str] = &["op", "player"];
const K33_ABILITY_STATIC_SELF_CAST_RESTRICTION_V1_KEYS: &[&str] = &["event", "handler_id", "intrinsic_condition_version", "schema_version", "source_condition"];
const K34_CREATE_TOKEN_BATCH_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K35_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K36_REPLACEMENT_STACK_ADDITIONAL_SPELL_COPY_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K37_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K38_CHOOSE_FAME_OR_FORTUNE_KEYS: &[&str] = &["op", "player", "schema_version", "treasure"];
const K39_RULE_PERMANENT_FACE_UP_ATTACHED_PROHIBITION_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K40_BIOSHIFT_MOVE_PLUS_ONE_COUNTERS_KEYS: &[&str] = &["op", "player", "version"];
const K41_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K42_REANIMATE_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K43_PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "cast_spell_color_counter_version", "counter", "op", "source"];
const K44_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity", "tapped"];
const K45_DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken01Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV102Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedNonmanaV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowup04Spec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV105Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV107Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: Value,
    pub effects: Value,
    pub mechanic_ids: Value,
    pub op: String,
    pub otherwise_effects: Value,
    pub otherwise_mechanic_ids: Value,
    pub player: String,
    pub prefix_mechanic_ids: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub card: String,
    pub colored_hand_reveal_shrink: Value,
    pub colored_hand_reveal_shrink_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV111Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: Value,
    pub op: String,
    pub source: String,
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
pub struct ActivationCatalogPinnedV115Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV116Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamage17Spec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: Value,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub grant_linked_normal_play: bool,
    pub hidden: bool,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV120Spec {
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
pub struct AbilityActivatedManaFixedOutputV122Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowup23Spec {
    pub followups: Value,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamage24Spec {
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
pub struct AbilityStaticDeclarationRestrictionV125Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV126Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachOpponentPartyDrainSpec {
    pub etb_each_opponent_effect: Value,
    pub etb_each_opponent_effect_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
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
pub struct GrimContestToughnessMutualDamageSpec {
    pub op: String,
    pub player: String,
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
pub struct PlaceCounters35Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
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
pub struct AbilityStaticDeclarationRestrictionV137Spec {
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
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters43Spec {
    pub amount: i64,
    pub card: String,
    pub cast_spell_color_counter_version: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken44Spec {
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

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_create_token_01_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken01Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K01_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken01Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(format!(
            "unexpected op for create_token: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_02_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV102Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV102Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.activated.mana.fixed-output.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_ability_trigger_ward_fixed_nonmana_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityTriggerWardFixedNonmanaV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.trigger.ward.fixed-nonmana.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.trigger.ward.fixed-nonmana.v1")
    })?;
    if !has_exact_keys(map, K03_ABILITY_TRIGGER_WARD_FIXED_NONMANA_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.trigger.ward.fixed-nonmana.v1",
        ));
    }
    let spec: AbilityTriggerWardFixedNonmanaV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.trigger.ward.fixed-nonmana.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.trigger.ward.fixed-nonmana.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.trigger.ward.fixed-nonmana.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_resolve_stack_counter_followup_04_spec(schema_version: u16, node: &Value) -> LoweringResult<ResolveStackCounterFollowup04Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for resolve_stack_counter_followup",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for resolve_stack_counter_followup")
    })?;
    if !has_exact_keys(map, K04_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for resolve_stack_counter_followup",
        ));
    }
    let spec: ResolveStackCounterFollowup04Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid resolve_stack_counter_followup spec: {err}"))
    })?;
    if spec.op != "resolve_stack_counter_followup" {
        return Err(LoweringError::native(format!(
            "unexpected op for resolve_stack_counter_followup: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_05_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV105Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K05_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV105Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activation.catalog.pinned.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_spend_rule_v4_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaSpendRuleV4Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.spend-rule.v4",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.spend-rule.v4")
    })?;
    if !has_exact_keys(map, K06_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.spend-rule.v4",
        ));
    }
    let spec: AbilityActivatedManaSpendRuleV4Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.spend-rule.v4 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.spend-rule.v4" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.activated.mana.spend-rule.v4: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_07_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV107Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K07_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV107Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activation.catalog.pinned.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.zone.dynamic-self-entry-counter.v1")
    })?;
    if !has_exact_keys(map, K08_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let spec: ReplacementZoneDynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.zone.dynamic-self-entry-counter.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for replacement.zone.dynamic-self-entry-counter.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_if_public_condition",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_if_public_condition")
    })?;
    if !has_exact_keys(map, K09_APPLY_IF_PUBLIC_CONDITION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_if_public_condition",
        ));
    }
    let spec: ApplyIfPublicConditionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_if_public_condition spec: {err}"))
    })?;
    if spec.op != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "unexpected op for apply_if_public_condition: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_choose_objects_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_objects",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_objects")
    })?;
    if !has_exact_keys(map, K10_CHOOSE_OBJECTS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_objects",
        ));
    }
    let spec: ChooseObjectsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_objects spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(format!(
            "unexpected op for choose_objects: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_11_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV111Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.declaration-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K11_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.declaration-restriction.v1",
        ));
    }
    let spec: AbilityStaticDeclarationRestrictionV111Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.static.declaration-restriction.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_phase_out_permanent_spec(schema_version: u16, node: &Value) -> LoweringResult<PhaseOutPermanentSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for phase_out_permanent",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for phase_out_permanent")
    })?;
    if !has_exact_keys(map, K12_PHASE_OUT_PERMANENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for phase_out_permanent",
        ));
    }
    let spec: PhaseOutPermanentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid phase_out_permanent spec: {err}"))
    })?;
    if spec.op != "phase_out_permanent" {
        return Err(LoweringError::native(format!(
            "unexpected op for phase_out_permanent: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage_fixed_set",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_fixed_set")
    })?;
    if !has_exact_keys(map, K13_DAMAGE_FIXED_SET_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage_fixed_set",
        ));
    }
    let spec: DamageFixedSetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage_fixed_set spec: {err}"))
    })?;
    if spec.op != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "unexpected op for damage_fixed_set: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_mixed_target_owner_library_position_spec(schema_version: u16, node: &Value) -> LoweringResult<MixedTargetOwnerLibraryPositionSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for mixed_target_owner_library_position",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for mixed_target_owner_library_position")
    })?;
    if !has_exact_keys(map, K14_MIXED_TARGET_OWNER_LIBRARY_POSITION_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for mixed_target_owner_library_position",
        ));
    }
    let spec: MixedTargetOwnerLibraryPositionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid mixed_target_owner_library_position spec: {err}"))
    })?;
    if spec.op != "mixed_target_owner_library_position" {
        return Err(LoweringError::native(format!(
            "unexpected op for mixed_target_owner_library_position: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_15_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV115Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K15_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV115Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activation.catalog.pinned.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_16_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV116Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K16_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV116Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activation.catalog.pinned.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_creature_power_damage_17_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamage17Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for creature_power_damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for creature_power_damage")
    })?;
    if !has_exact_keys(map, K17_CREATURE_POWER_DAMAGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for creature_power_damage",
        ));
    }
    let spec: CreaturePowerDamage17Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid creature_power_damage spec: {err}"))
    })?;
    if spec.op != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "unexpected op for creature_power_damage: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_cards_apnap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap")
    })?;
    if !has_exact_keys(map, K18_CHOOSE_CARDS_APNAP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_cards_apnap",
        ));
    }
    let spec: ChooseCardsApnapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_cards_apnap spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "unexpected op for choose_cards_apnap: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_prevention_damage_all_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PreventionDamageAllV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for prevention.damage.all.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for prevention.damage.all.v1")
    })?;
    if !has_exact_keys(map, K19_PREVENTION_DAMAGE_ALL_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for prevention.damage.all.v1",
        ));
    }
    let spec: PreventionDamageAllV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid prevention.damage.all.v1 spec: {err}"))
    })?;
    if spec.handler_id != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for prevention.damage.all.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_20_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV120Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K20_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV120Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activation.catalog.pinned.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_destroy_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy_targets")
    })?;
    if !has_exact_keys(map, K21_DESTROY_TARGETS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy_targets",
        ));
    }
    let spec: DestroyTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy_targets spec: {err}"))
    })?;
    if spec.op != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "unexpected op for destroy_targets: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_22_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV122Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K22_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV122Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.activated.mana.fixed-output.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_resolve_stack_counter_followup_23_spec(schema_version: u16, node: &Value) -> LoweringResult<ResolveStackCounterFollowup23Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for resolve_stack_counter_followup",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for resolve_stack_counter_followup")
    })?;
    if !has_exact_keys(map, K23_RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for resolve_stack_counter_followup",
        ));
    }
    let spec: ResolveStackCounterFollowup23Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid resolve_stack_counter_followup spec: {err}"))
    })?;
    if spec.op != "resolve_stack_counter_followup" {
        return Err(LoweringError::native(format!(
            "unexpected op for resolve_stack_counter_followup: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_creature_power_damage_24_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamage24Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for creature_power_damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for creature_power_damage")
    })?;
    if !has_exact_keys(map, K24_CREATURE_POWER_DAMAGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for creature_power_damage",
        ));
    }
    let spec: CreaturePowerDamage24Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid creature_power_damage spec: {err}"))
    })?;
    if spec.op != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "unexpected op for creature_power_damage: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_25_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV125Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.declaration-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K25_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.declaration-restriction.v1",
        ));
    }
    let spec: AbilityStaticDeclarationRestrictionV125Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.static.declaration-restriction.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_26_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV126Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K26_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV126Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.activated.mana.fixed-output.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_etb_each_opponent_party_drain_spec(schema_version: u16, node: &Value) -> LoweringResult<EtbEachOpponentPartyDrainSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for etb_each_opponent_party_drain",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for etb_each_opponent_party_drain")
    })?;
    if !has_exact_keys(map, K27_ETB_EACH_OPPONENT_PARTY_DRAIN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for etb_each_opponent_party_drain",
        ));
    }
    let spec: EtbEachOpponentPartyDrainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid etb_each_opponent_party_drain spec: {err}"))
    })?;
    if spec.op != "etb_each_opponent_party_drain" {
        return Err(LoweringError::native(format!(
            "unexpected op for etb_each_opponent_party_drain: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked_exile_return",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_exile_return")
    })?;
    if !has_exact_keys(map, K28_LINKED_EXILE_RETURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked_exile_return",
        ));
    }
    let spec: LinkedExileReturnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_exile_return spec: {err}"))
    })?;
    if spec.op != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "unexpected op for linked_exile_return: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_damage_each_opponent_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageEachOpponentSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage_each_opponent",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_each_opponent")
    })?;
    if !has_exact_keys(map, K29_DAMAGE_EACH_OPPONENT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage_each_opponent",
        ));
    }
    let spec: DamageEachOpponentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage_each_opponent spec: {err}"))
    })?;
    if spec.op != "damage_each_opponent" {
        return Err(LoweringError::native(format!(
            "unexpected op for damage_each_opponent: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_reveal_until_opponent_creatures_goad_control_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealUntilOpponentCreaturesGoadControlSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for reveal_until_opponent_creatures_goad_control",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reveal_until_opponent_creatures_goad_control")
    })?;
    if !has_exact_keys(map, K30_REVEAL_UNTIL_OPPONENT_CREATURES_GOAD_CONTROL_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for reveal_until_opponent_creatures_goad_control",
        ));
    }
    let spec: RevealUntilOpponentCreaturesGoadControlSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reveal_until_opponent_creatures_goad_control spec: {err}"))
    })?;
    if spec.op != "reveal_until_opponent_creatures_goad_control" {
        return Err(LoweringError::native(format!(
            "unexpected op for reveal_until_opponent_creatures_goad_control: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_put_card_from_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<PutCardFromHandSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for put_card_from_hand",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for put_card_from_hand")
    })?;
    if !has_exact_keys(map, K31_PUT_CARD_FROM_HAND_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for put_card_from_hand",
        ));
    }
    let spec: PutCardFromHandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid put_card_from_hand spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(format!(
            "unexpected op for put_card_from_hand: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_grim_contest_toughness_mutual_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<GrimContestToughnessMutualDamageSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for grim_contest_toughness_mutual_damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grim_contest_toughness_mutual_damage")
    })?;
    if !has_exact_keys(map, K32_GRIM_CONTEST_TOUGHNESS_MUTUAL_DAMAGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for grim_contest_toughness_mutual_damage",
        ));
    }
    let spec: GrimContestToughnessMutualDamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grim_contest_toughness_mutual_damage spec: {err}"))
    })?;
    if spec.op != "grim_contest_toughness_mutual_damage" {
        return Err(LoweringError::native(format!(
            "unexpected op for grim_contest_toughness_mutual_damage: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_ability_static_self_cast_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticSelfCastRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.self-cast-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.self-cast-restriction.v1")
    })?;
    if !has_exact_keys(map, K33_ABILITY_STATIC_SELF_CAST_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.self-cast-restriction.v1",
        ));
    }
    let spec: AbilityStaticSelfCastRestrictionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.self-cast-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.self-cast-restriction.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.static.self-cast-restriction.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_create_token_batch_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token_batch",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_batch")
    })?;
    if !has_exact_keys(map, K34_CREATE_TOKEN_BATCH_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token_batch",
        ));
    }
    let spec: CreateTokenBatchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token_batch spec: {err}"))
    })?;
    if spec.op != "create_token_batch" {
        return Err(LoweringError::native(format!(
            "unexpected op for create_token_batch: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_place_counters_35_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters35Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K35_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCounters35Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!(
            "unexpected op for place_counters: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_replacement_stack_additional_spell_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementStackAdditionalSpellCopyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.stack.additional-spell-copy.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.stack.additional-spell-copy.v1")
    })?;
    if !has_exact_keys(map, K36_REPLACEMENT_STACK_ADDITIONAL_SPELL_COPY_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.stack.additional-spell-copy.v1",
        ));
    }
    let spec: ReplacementStackAdditionalSpellCopyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.stack.additional-spell-copy.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.stack.additional-spell-copy.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for replacement.stack.additional-spell-copy.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_ability_static_declaration_restriction_v1_37_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV137Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.declaration-restriction.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.declaration-restriction.v1")
    })?;
    if !has_exact_keys(map, K37_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.declaration-restriction.v1",
        ));
    }
    let spec: AbilityStaticDeclarationRestrictionV137Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.declaration-restriction.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ability.static.declaration-restriction.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_choose_fame_or_fortune_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseFameOrFortuneSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_fame_or_fortune",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_fame_or_fortune")
    })?;
    if !has_exact_keys(map, K38_CHOOSE_FAME_OR_FORTUNE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_fame_or_fortune",
        ));
    }
    let spec: ChooseFameOrFortuneSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_fame_or_fortune spec: {err}"))
    })?;
    if spec.op != "choose_fame_or_fortune" {
        return Err(LoweringError::native(format!(
            "unexpected op for choose_fame_or_fortune: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_rule_permanent_face_up_attached_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RulePermanentFaceUpAttachedProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for rule.permanent-face-up.attached-prohibition.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for rule.permanent-face-up.attached-prohibition.v1")
    })?;
    if !has_exact_keys(map, K39_RULE_PERMANENT_FACE_UP_ATTACHED_PROHIBITION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for rule.permanent-face-up.attached-prohibition.v1",
        ));
    }
    let spec: RulePermanentFaceUpAttachedProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid rule.permanent-face-up.attached-prohibition.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.permanent-face-up.attached-prohibition.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for rule.permanent-face-up.attached-prohibition.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_bioshift_move_plus_one_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<BioshiftMovePlusOneCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for bioshift_move_plus_one_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for bioshift_move_plus_one_counters")
    })?;
    if !has_exact_keys(map, K40_BIOSHIFT_MOVE_PLUS_ONE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for bioshift_move_plus_one_counters",
        ));
    }
    let spec: BioshiftMovePlusOneCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid bioshift_move_plus_one_counters spec: {err}"))
    })?;
    if spec.op != "bioshift_move_plus_one_counters" {
        return Err(LoweringError::native(format!(
            "unexpected op for bioshift_move_plus_one_counters: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous.attached.fixed-characteristics.v1")
    })?;
    if !has_exact_keys(map, K41_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous.attached.fixed-characteristics.v1",
        ));
    }
    let spec: ContinuousAttachedFixedCharacteristicsV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous.attached.fixed-characteristics.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.attached.fixed-characteristics.v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for continuous.attached.fixed-characteristics.v1: {}",
            spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for reanimate",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reanimate")
    })?;
    if !has_exact_keys(map, K42_REANIMATE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for reanimate",
        ));
    }
    let spec: ReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reanimate spec: {err}"))
    })?;
    if spec.op != "reanimate" {
        return Err(LoweringError::native(format!(
            "unexpected op for reanimate: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_place_counters_43_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters43Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K43_PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCounters43Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(format!(
            "unexpected op for place_counters: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_create_token_44_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken44Spec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K44_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken44Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(format!(
            "unexpected op for create_token: {}",
            spec.op
        )));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K45_DRAW_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw",
        ));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!(
            "unexpected op for draw: {}",
            spec.op
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Dispatch Envelope
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkSing24Spec {
    CreateToken01(CreateToken01Spec),
    AbilityActivatedManaFixedOutputV102(AbilityActivatedManaFixedOutputV102Spec),
    AbilityTriggerWardFixedNonmanaV1(AbilityTriggerWardFixedNonmanaV1Spec),
    ResolveStackCounterFollowup04(ResolveStackCounterFollowup04Spec),
    ActivationCatalogPinnedV105(ActivationCatalogPinnedV105Spec),
    AbilityActivatedManaSpendRuleV4(AbilityActivatedManaSpendRuleV4Spec),
    ActivationCatalogPinnedV107(ActivationCatalogPinnedV107Spec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    ChooseObjects(ChooseObjectsSpec),
    AbilityStaticDeclarationRestrictionV111(AbilityStaticDeclarationRestrictionV111Spec),
    PhaseOutPermanent(PhaseOutPermanentSpec),
    DamageFixedSet(DamageFixedSetSpec),
    MixedTargetOwnerLibraryPosition(MixedTargetOwnerLibraryPositionSpec),
    ActivationCatalogPinnedV115(ActivationCatalogPinnedV115Spec),
    ActivationCatalogPinnedV116(ActivationCatalogPinnedV116Spec),
    CreaturePowerDamage17(CreaturePowerDamage17Spec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    PreventionDamageAllV1(PreventionDamageAllV1Spec),
    ActivationCatalogPinnedV120(ActivationCatalogPinnedV120Spec),
    DestroyTargets(DestroyTargetsSpec),
    AbilityActivatedManaFixedOutputV122(AbilityActivatedManaFixedOutputV122Spec),
    ResolveStackCounterFollowup23(ResolveStackCounterFollowup23Spec),
    CreaturePowerDamage24(CreaturePowerDamage24Spec),
    AbilityStaticDeclarationRestrictionV125(AbilityStaticDeclarationRestrictionV125Spec),
    AbilityActivatedManaFixedOutputV126(AbilityActivatedManaFixedOutputV126Spec),
    EtbEachOpponentPartyDrain(EtbEachOpponentPartyDrainSpec),
    LinkedExileReturn(LinkedExileReturnSpec),
    DamageEachOpponent(DamageEachOpponentSpec),
    RevealUntilOpponentCreaturesGoadControl(RevealUntilOpponentCreaturesGoadControlSpec),
    PutCardFromHand(PutCardFromHandSpec),
    GrimContestToughnessMutualDamage(GrimContestToughnessMutualDamageSpec),
    AbilityStaticSelfCastRestrictionV1(AbilityStaticSelfCastRestrictionV1Spec),
    CreateTokenBatch(CreateTokenBatchSpec),
    PlaceCounters35(PlaceCounters35Spec),
    ReplacementStackAdditionalSpellCopyV1(ReplacementStackAdditionalSpellCopyV1Spec),
    AbilityStaticDeclarationRestrictionV137(AbilityStaticDeclarationRestrictionV137Spec),
    ChooseFameOrFortune(ChooseFameOrFortuneSpec),
    RulePermanentFaceUpAttachedProhibitionV1(RulePermanentFaceUpAttachedProhibitionV1Spec),
    BioshiftMovePlusOneCounters(BioshiftMovePlusOneCountersSpec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    Reanimate(ReanimateSpec),
    PlaceCounters43(PlaceCounters43Spec),
    CreateToken44(CreateToken44Spec),
    Draw(DrawSpec),
}

pub fn dispatch_w8_bulk_sing_24(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8BulkSing24Spec>> {
    if schema_version < MIN_W8_BULK_SING_24_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for w8_bulk_sing_24 dispatch",
        ));
    }
    let parsed = match key {
        "create_token#01" => W8BulkSing24Spec::CreateToken01(parse_create_token_01_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#02" => W8BulkSing24Spec::AbilityActivatedManaFixedOutputV102(parse_ability_activated_mana_fixed_output_v1_02_spec(schema_version, node)?),
        "ability.trigger.ward.fixed-nonmana.v1" => W8BulkSing24Spec::AbilityTriggerWardFixedNonmanaV1(parse_ability_trigger_ward_fixed_nonmana_v1_spec(schema_version, node)?),
        "resolve_stack_counter_followup#04" => W8BulkSing24Spec::ResolveStackCounterFollowup04(parse_resolve_stack_counter_followup_04_spec(schema_version, node)?),
        "activation.catalog.pinned.v1#05" => W8BulkSing24Spec::ActivationCatalogPinnedV105(parse_activation_catalog_pinned_v1_05_spec(schema_version, node)?),
        "ability.activated.mana.spend-rule.v4" => W8BulkSing24Spec::AbilityActivatedManaSpendRuleV4(parse_ability_activated_mana_spend_rule_v4_spec(schema_version, node)?),
        "activation.catalog.pinned.v1#07" => W8BulkSing24Spec::ActivationCatalogPinnedV107(parse_activation_catalog_pinned_v1_07_spec(schema_version, node)?),
        "replacement.zone.dynamic-self-entry-counter.v1" => W8BulkSing24Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, node)?),
        "apply_if_public_condition" => W8BulkSing24Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?),
        "choose_objects" => W8BulkSing24Spec::ChooseObjects(parse_choose_objects_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1#11" => W8BulkSing24Spec::AbilityStaticDeclarationRestrictionV111(parse_ability_static_declaration_restriction_v1_11_spec(schema_version, node)?),
        "phase_out_permanent" => W8BulkSing24Spec::PhaseOutPermanent(parse_phase_out_permanent_spec(schema_version, node)?),
        "damage_fixed_set" => W8BulkSing24Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, node)?),
        "mixed_target_owner_library_position" => W8BulkSing24Spec::MixedTargetOwnerLibraryPosition(parse_mixed_target_owner_library_position_spec(schema_version, node)?),
        "activation.catalog.pinned.v1#15" => W8BulkSing24Spec::ActivationCatalogPinnedV115(parse_activation_catalog_pinned_v1_15_spec(schema_version, node)?),
        "activation.catalog.pinned.v1#16" => W8BulkSing24Spec::ActivationCatalogPinnedV116(parse_activation_catalog_pinned_v1_16_spec(schema_version, node)?),
        "creature_power_damage#17" => W8BulkSing24Spec::CreaturePowerDamage17(parse_creature_power_damage_17_spec(schema_version, node)?),
        "choose_cards_apnap" => W8BulkSing24Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, node)?),
        "prevention.damage.all.v1" => W8BulkSing24Spec::PreventionDamageAllV1(parse_prevention_damage_all_v1_spec(schema_version, node)?),
        "activation.catalog.pinned.v1#20" => W8BulkSing24Spec::ActivationCatalogPinnedV120(parse_activation_catalog_pinned_v1_20_spec(schema_version, node)?),
        "destroy_targets" => W8BulkSing24Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#22" => W8BulkSing24Spec::AbilityActivatedManaFixedOutputV122(parse_ability_activated_mana_fixed_output_v1_22_spec(schema_version, node)?),
        "resolve_stack_counter_followup#23" => W8BulkSing24Spec::ResolveStackCounterFollowup23(parse_resolve_stack_counter_followup_23_spec(schema_version, node)?),
        "creature_power_damage#24" => W8BulkSing24Spec::CreaturePowerDamage24(parse_creature_power_damage_24_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1#25" => W8BulkSing24Spec::AbilityStaticDeclarationRestrictionV125(parse_ability_static_declaration_restriction_v1_25_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1#26" => W8BulkSing24Spec::AbilityActivatedManaFixedOutputV126(parse_ability_activated_mana_fixed_output_v1_26_spec(schema_version, node)?),
        "etb_each_opponent_party_drain" => W8BulkSing24Spec::EtbEachOpponentPartyDrain(parse_etb_each_opponent_party_drain_spec(schema_version, node)?),
        "linked_exile_return" => W8BulkSing24Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?),
        "damage_each_opponent" => W8BulkSing24Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, node)?),
        "reveal_until_opponent_creatures_goad_control" => W8BulkSing24Spec::RevealUntilOpponentCreaturesGoadControl(parse_reveal_until_opponent_creatures_goad_control_spec(schema_version, node)?),
        "put_card_from_hand" => W8BulkSing24Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, node)?),
        "grim_contest_toughness_mutual_damage" => W8BulkSing24Spec::GrimContestToughnessMutualDamage(parse_grim_contest_toughness_mutual_damage_spec(schema_version, node)?),
        "ability.static.self-cast-restriction.v1" => W8BulkSing24Spec::AbilityStaticSelfCastRestrictionV1(parse_ability_static_self_cast_restriction_v1_spec(schema_version, node)?),
        "create_token_batch" => W8BulkSing24Spec::CreateTokenBatch(parse_create_token_batch_spec(schema_version, node)?),
        "place_counters#35" => W8BulkSing24Spec::PlaceCounters35(parse_place_counters_35_spec(schema_version, node)?),
        "replacement.stack.additional-spell-copy.v1" => W8BulkSing24Spec::ReplacementStackAdditionalSpellCopyV1(parse_replacement_stack_additional_spell_copy_v1_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1#37" => W8BulkSing24Spec::AbilityStaticDeclarationRestrictionV137(parse_ability_static_declaration_restriction_v1_37_spec(schema_version, node)?),
        "choose_fame_or_fortune" => W8BulkSing24Spec::ChooseFameOrFortune(parse_choose_fame_or_fortune_spec(schema_version, node)?),
        "rule.permanent-face-up.attached-prohibition.v1" => W8BulkSing24Spec::RulePermanentFaceUpAttachedProhibitionV1(parse_rule_permanent_face_up_attached_prohibition_v1_spec(schema_version, node)?),
        "bioshift_move_plus_one_counters" => W8BulkSing24Spec::BioshiftMovePlusOneCounters(parse_bioshift_move_plus_one_counters_spec(schema_version, node)?),
        "continuous.attached.fixed-characteristics.v1" => W8BulkSing24Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?),
        "reanimate" => W8BulkSing24Spec::Reanimate(parse_reanimate_spec(schema_version, node)?),
        "place_counters#43" => W8BulkSing24Spec::PlaceCounters43(parse_place_counters_43_spec(schema_version, node)?),
        "create_token#44" => W8BulkSing24Spec::CreateToken44(parse_create_token_44_spec(schema_version, node)?),
        "draw" => W8BulkSing24Spec::Draw(parse_draw_spec(schema_version, node)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let empty = json!({});
        assert!(parse_create_token_01_spec(5, &empty).is_err());
        assert!(parse_ability_activated_mana_fixed_output_v1_02_spec(5, &empty).is_err());
        assert!(parse_ability_trigger_ward_fixed_nonmana_v1_spec(5, &empty).is_err());
        assert!(parse_resolve_stack_counter_followup_04_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_05_spec(5, &empty).is_err());
        assert!(parse_ability_activated_mana_spend_rule_v4_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_07_spec(5, &empty).is_err());
        assert!(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(5, &empty).is_err());
        assert!(parse_apply_if_public_condition_spec(5, &empty).is_err());
        assert!(parse_choose_objects_spec(5, &empty).is_err());
        assert!(parse_ability_static_declaration_restriction_v1_11_spec(5, &empty).is_err());
        assert!(parse_phase_out_permanent_spec(5, &empty).is_err());
        assert!(parse_damage_fixed_set_spec(5, &empty).is_err());
        assert!(parse_mixed_target_owner_library_position_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_15_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_16_spec(5, &empty).is_err());
        assert!(parse_creature_power_damage_17_spec(5, &empty).is_err());
        assert!(parse_choose_cards_apnap_spec(5, &empty).is_err());
        assert!(parse_prevention_damage_all_v1_spec(5, &empty).is_err());
        assert!(parse_activation_catalog_pinned_v1_20_spec(5, &empty).is_err());
        assert!(parse_destroy_targets_spec(5, &empty).is_err());
        assert!(parse_ability_activated_mana_fixed_output_v1_22_spec(5, &empty).is_err());
        assert!(parse_resolve_stack_counter_followup_23_spec(5, &empty).is_err());
        assert!(parse_creature_power_damage_24_spec(5, &empty).is_err());
        assert!(parse_ability_static_declaration_restriction_v1_25_spec(5, &empty).is_err());
        assert!(parse_ability_activated_mana_fixed_output_v1_26_spec(5, &empty).is_err());
        assert!(parse_etb_each_opponent_party_drain_spec(5, &empty).is_err());
        assert!(parse_linked_exile_return_spec(5, &empty).is_err());
        assert!(parse_damage_each_opponent_spec(5, &empty).is_err());
        assert!(parse_reveal_until_opponent_creatures_goad_control_spec(5, &empty).is_err());
        assert!(parse_put_card_from_hand_spec(5, &empty).is_err());
        assert!(parse_grim_contest_toughness_mutual_damage_spec(5, &empty).is_err());
        assert!(parse_ability_static_self_cast_restriction_v1_spec(5, &empty).is_err());
        assert!(parse_create_token_batch_spec(5, &empty).is_err());
        assert!(parse_place_counters_35_spec(5, &empty).is_err());
        assert!(parse_replacement_stack_additional_spell_copy_v1_spec(5, &empty).is_err());
        assert!(parse_ability_static_declaration_restriction_v1_37_spec(5, &empty).is_err());
        assert!(parse_choose_fame_or_fortune_spec(5, &empty).is_err());
        assert!(parse_rule_permanent_face_up_attached_prohibition_v1_spec(5, &empty).is_err());
        assert!(parse_bioshift_move_plus_one_counters_spec(5, &empty).is_err());
        assert!(parse_continuous_attached_fixed_characteristics_v1_spec(5, &empty).is_err());
        assert!(parse_reanimate_spec(5, &empty).is_err());
        assert!(parse_place_counters_43_spec(5, &empty).is_err());
        assert!(parse_create_token_44_spec(5, &empty).is_err());
        assert!(parse_draw_spec(5, &empty).is_err());
        assert!(dispatch_w8_bulk_sing_24(5, "create_token#01", &empty).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let mut bad_01 = json!({
            "characteristics": {
                "colors": [
                    "R"
                ],
                "keywords": [
                    "Trample",
                    "Haste"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Human Knight"
            },
            "controller": "$controller",
            "name": "Human Knight Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        bad_01.as_object_mut().expect("obj").insert("__extra__".to_string(), json!(true));
        assert!(parse_create_token_01_spec(6, &bad_01).is_err());
        let mut bad_02 = json!({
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
        bad_02.as_object_mut().expect("obj").insert("__extra__".to_string(), json!(true));
        assert!(parse_ability_activated_mana_fixed_output_v1_02_spec(6, &bad_02).is_err());
        let mut bad_03 = json!({
            "event": "continuous",
            "fragment": {
                "kind": "ward",
                "value": {
                    "collect_evidence_amount": 4,
                    "schema_version": 10
                }
            },
            "handler_id": "ability.trigger.ward.fixed-nonmana.v1",
            "schema_version": 1
        });
        bad_03.as_object_mut().expect("obj").insert("__extra__".to_string(), json!(true));
        assert!(parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &bad_03).is_err());
    }

    #[test]
    fn rejects_missing_keys() {
        let mut missing_01 = json!({
            "characteristics": {
                "colors": [
                    "R"
                ],
                "keywords": [
                    "Trample",
                    "Haste"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Human Knight"
            },
            "controller": "$controller",
            "name": "Human Knight Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        missing_01.as_object_mut().expect("obj").remove("characteristics");
        assert!(parse_create_token_01_spec(6, &missing_01).is_err());
        let mut missing_02 = json!({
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
        missing_02.as_object_mut().expect("obj").remove("ability");
        assert!(parse_ability_activated_mana_fixed_output_v1_02_spec(6, &missing_02).is_err());
        let mut missing_03 = json!({
            "event": "continuous",
            "fragment": {
                "kind": "ward",
                "value": {
                    "collect_evidence_amount": 4,
                    "schema_version": 10
                }
            },
            "handler_id": "ability.trigger.ward.fixed-nonmana.v1",
            "schema_version": 1
        });
        missing_03.as_object_mut().expect("obj").remove("event");
        assert!(parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &missing_03).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        let arr = json!([]);
        assert!(parse_create_token_01_spec(6, &arr).is_err());
        assert!(parse_ability_activated_mana_fixed_output_v1_02_spec(6, &arr).is_err());
        assert!(parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &arr).is_err());
    }

    #[test]
    fn rejects_wrong_op_or_handler_tag() {
        let mut wrong_01 = json!({
            "characteristics": {
                "colors": [
                    "R"
                ],
                "keywords": [
                    "Trample",
                    "Haste"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Human Knight"
            },
            "controller": "$controller",
            "name": "Human Knight Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        wrong_01.as_object_mut().expect("obj").insert("op".to_string(), json!("__wrong_tag__"));
        assert!(parse_create_token_01_spec(6, &wrong_01).is_err());
        let mut wrong_02 = json!({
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
        wrong_02.as_object_mut().expect("obj").insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_ability_activated_mana_fixed_output_v1_02_spec(6, &wrong_02).is_err());
        let mut wrong_03 = json!({
            "event": "continuous",
            "fragment": {
                "kind": "ward",
                "value": {
                    "collect_evidence_amount": 4,
                    "schema_version": 10
                }
            },
            "handler_id": "ability.trigger.ward.fixed-nonmana.v1",
            "schema_version": 1
        });
        wrong_03.as_object_mut().expect("obj").insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &wrong_03).is_err());
    }

    #[test]
    fn parses_group_1_to_9() {
        let n01 = json!({
            "characteristics": {
                "colors": [
                    "R"
                ],
                "keywords": [
                    "Trample",
                    "Haste"
                ],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Human Knight"
            },
            "controller": "$controller",
            "name": "Human Knight Token",
            "op": "create_token",
            "quantity": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        let s01 = parse_create_token_01_spec(6, &n01).expect("create_token");
        assert_eq!(s01.op, "create_token");
        assert!(dispatch_w8_bulk_sing_24(6, "create_token#01", &n01).expect("dispatch").is_some());
        let n02 = json!({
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
        let s02 = parse_ability_activated_mana_fixed_output_v1_02_spec(6, &n02).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s02.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.activated.mana.fixed-output.v1#02", &n02).expect("dispatch").is_some());
        let n03 = json!({
            "event": "continuous",
            "fragment": {
                "kind": "ward",
                "value": {
                    "collect_evidence_amount": 4,
                    "schema_version": 10
                }
            },
            "handler_id": "ability.trigger.ward.fixed-nonmana.v1",
            "schema_version": 1
        });
        let s03 = parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &n03).expect("ability.trigger.ward.fixed-nonmana.v1");
        assert_eq!(s03.handler_id, "ability.trigger.ward.fixed-nonmana.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.trigger.ward.fixed-nonmana.v1", &n03).expect("dispatch").is_some());
        let n04 = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 8,
            "stack": "$target.0"
        });
        let s04 = parse_resolve_stack_counter_followup_04_spec(6, &n04).expect("resolve_stack_counter_followup");
        assert_eq!(s04.op, "resolve_stack_counter_followup");
        assert!(dispatch_w8_bulk_sing_24(6, "resolve_stack_counter_followup#04", &n04).expect("dispatch").is_some());
        let n05 = json!({
            "ability": {
                "ability_id": "ab1",
                "activation_conditions": [
                    {
                        "card_type": null,
                        "kind": "controllers_turn",
                        "minimum": null
                    }
                ],
                "activation_limit": null,
                "builtin_semantic_key": "367faa8c-617a-41a0-901c-f65106e86d56:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Target opponent chooses any number of creatures they control. During that player's next turn, the chosen creatures attack if able, and other creatures can't attack. At the beginning of that turn's end step, destroy each of the chosen creatures that didn't attack this turn. Activate only during your turn.",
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
                "oracle_line": "{T}: Target opponent chooses any number of creatures they control. During that player's next turn, the chosen creatures attack if able, and other creatures can't attack. At the beginning of that turn's end step, destroy each of the chosen creatures that didn't attack this turn. Activate only during your turn.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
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
        let s05 = parse_activation_catalog_pinned_v1_05_spec(6, &n05).expect("activation.catalog.pinned.v1");
        assert_eq!(s05.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "activation.catalog.pinned.v1#05", &n05).expect("dispatch").is_some());
        let n06 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}, Pay 2 life",
                "effect_text": "Add {C}. If that mana is spent on an instant or sorcery spell, that spell can't be countered.",
                "life_payment": 2,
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
                            "C": 1,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}, Pay 2 life: Add {C}. If that mana is spent on an instant or sorcery spell, that spell can't be countered.",
                "sacrifice_source": false,
                "spend_restriction": "mana-spend-rule-v2|instant_or_sorcery_uncounterable",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.spend-rule.v4",
            "schema_version": 4
        });
        let s06 = parse_ability_activated_mana_spend_rule_v4_spec(6, &n06).expect("ability.activated.mana.spend-rule.v4");
        assert_eq!(s06.handler_id, "ability.activated.mana.spend-rule.v4");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.activated.mana.spend-rule.v4", &n06).expect("dispatch").is_some());
        let n07 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "36b19ec0-d581-4213-bfae-1d7808a2f60d:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{1}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Choose target creature with a counter on it. When that creature dies this turn, return that card to its owner's hand.",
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
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{1}: Choose target creature with a counter on it. When that creature dies this turn, return that card to its owner's hand.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": false,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "state_predicate": {
                        "attacking": null,
                        "blocking": null,
                        "counter_name": null,
                        "enchanted": null,
                        "entered_this_turn": false,
                        "equipped": null,
                        "minimum_counter_count": null,
                        "minimum_total_counter_count": 1,
                        "modified": null,
                        "monstrous": null,
                        "tapped": null
                    },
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
        let s07 = parse_activation_catalog_pinned_v1_07_spec(6, &n07).expect("activation.catalog.pinned.v1");
        assert_eq!(s07.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "activation.catalog.pinned.v1#07", &n07).expect("dispatch").is_some());
        let n08 = json!({
            "amount_spec": {
                "calculation": "multiply",
                "coefficient": 1,
                "minimum": null,
                "offset": 0,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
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
                        "token": false,
                        "types_all": [],
                        "types_any": [
                            "instant",
                            "sorcery"
                        ],
                        "zones": [
                            "graveyard"
                        ]
                    },
                    "reduction": "total_mana_value",
                    "schema_version": 2,
                    "scope": "controller_zone"
                },
                "value_source": "public_query"
            },
            "counter_name": "+1/+1",
            "event": "zone.change",
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "rule_id": "614.1c",
            "schema_version": 1
        });
        let s08 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n08).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert_eq!(s08.handler_id, "replacement.zone.dynamic-self-entry-counter.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "replacement.zone.dynamic-self-entry-counter.v1", &n08).expect("dispatch").is_some());
        let n09 = json!({
            "condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "controller_lands_entered_this_turn",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "effects": [
                {
                    "count": 3,
                    "op": "draw",
                    "player": "$controller",
                    "private": true
                }
            ],
            "mechanic_ids": [
                "cr-121-drawing-a-card"
            ],
            "op": "apply_if_public_condition",
            "otherwise_effects": [
                {
                    "count": 2,
                    "op": "draw",
                    "player": "$controller",
                    "private": true
                }
            ],
            "otherwise_mechanic_ids": [
                "cr-121-drawing-a-card"
            ],
            "player": "$controller",
            "prefix_mechanic_ids": [],
            "schema_version": 3
        });
        let s09 = parse_apply_if_public_condition_spec(6, &n09).expect("apply_if_public_condition");
        assert_eq!(s09.op, "apply_if_public_condition");
        assert!(dispatch_w8_bulk_sing_24(6, "apply_if_public_condition", &n09).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_10_to_18() {
        let n10 = json!({
            "card": "$target.0",
            "colored_hand_reveal_shrink": {
                "color": "B",
                "controller": "$controller",
                "optional": true,
                "power_coeff": -1,
                "toughness_coeff": -1
            },
            "colored_hand_reveal_shrink_version": 1,
            "op": "choose_objects"
        });
        let s10 = parse_choose_objects_spec(6, &n10).expect("choose_objects");
        assert_eq!(s10.op, "choose_objects");
        assert!(dispatch_w8_bulk_sing_24(6, "choose_objects", &n10).expect("dispatch").is_some());
        let n11 = json!({
            "event": "combat.declaration",
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": false,
                    "condition": {
                        "compare_player": null,
                        "exclude_source": true,
                        "kind": "battlefield_count",
                        "maximum": null,
                        "minimum": 1,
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
                                "subtypes_any": [
                                    "Giant"
                                ],
                                "subtypes_none": [],
                                "supertypes_any": [],
                                "supertypes_none": [],
                                "tapped": null,
                                "token": null,
                                "types_any": [],
                                "types_none": []
                            }
                        ]
                    },
                    "count": 0,
                    "declarations": [
                        "attack",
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
                    "template_id": "intrinsic-controller-battlefield-attack-block-unless-v1"
                }
            },
            "handler_id": "ability.static.declaration-restriction.v1",
            "schema_version": 1
        });
        let s11 = parse_ability_static_declaration_restriction_v1_11_spec(6, &n11).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s11.handler_id, "ability.static.declaration-restriction.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.static.declaration-restriction.v1#11", &n11).expect("dispatch").is_some());
        let n12 = json!({
            "op": "phase_out_permanent",
            "schema_version": 4,
            "subject": "controlled_land_set"
        });
        let s12 = parse_phase_out_permanent_spec(6, &n12).expect("phase_out_permanent");
        assert_eq!(s12.op, "phase_out_permanent");
        assert!(dispatch_w8_bulk_sing_24(6, "phase_out_permanent", &n12).expect("dispatch").is_some());
        let n13 = json!({
            "amount": 6,
            "fixed_target_controller_damage": {
                "controller_amount": 3,
                "damaged_object": "$event.damaged_permanent",
                "recipient": "damaged_creature_controller",
                "schema_version": 3,
                "target_amount": 3
            },
            "op": "damage_fixed_set",
            "source": "$source"
        });
        let s13 = parse_damage_fixed_set_spec(6, &n13).expect("damage_fixed_set");
        assert_eq!(s13.op, "damage_fixed_set");
        assert!(dispatch_w8_bulk_sing_24(6, "damage_fixed_set", &n13).expect("dispatch").is_some());
        let n14 = json!({
            "op": "mixed_target_owner_library_position",
            "schema_version": 1,
            "target": "$target.0"
        });
        let s14 = parse_mixed_target_owner_library_position_spec(6, &n14).expect("mixed_target_owner_library_position");
        assert_eq!(s14.op, "mixed_target_owner_library_position");
        assert!(dispatch_w8_bulk_sing_24(6, "mixed_target_owner_library_position", &n14).expect("dispatch").is_some());
        let n15 = json!({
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
        let s15 = parse_activation_catalog_pinned_v1_15_spec(6, &n15).expect("activation.catalog.pinned.v1");
        assert_eq!(s15.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "activation.catalog.pinned.v1#15", &n15).expect("dispatch").is_some());
        let n16 = json!({
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "37a40a53-2668-4521-a786-c5747eedeeb2:ability:ab3",
                "choices": [
                    {
                        "another": false,
                        "card_type": null,
                        "count": 1,
                        "kind": "tap",
                        "predicate": {
                            "colors_all": [],
                            "colors_any": [
                                "U"
                            ],
                            "controller": "$actor",
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": true,
                            "owner": null,
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "tapped": false,
                            "token": null,
                            "types_all": [
                                "creature"
                            ],
                            "types_any": [],
                            "zones": [
                                "battlefield"
                            ]
                        },
                        "zone": "battlefield"
                    }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{U}, Tap an untapped blue creature you control, Remove a polyp counter from this enchantment",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Put a +0/+1 counter on target creature.",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 2,
                "loyalty_delta": null,
                "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 0,
                    "R": 0,
                    "U": 1,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{U}, Tap an untapped blue creature you control, Remove a polyp counter from this enchantment: Put a +0/+1 counter on target creature.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "source_counter_removal_cost": {
                    "amount": 1,
                    "counter_name": "polyp",
                    "schema_version": 1
                },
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
        let s16 = parse_activation_catalog_pinned_v1_16_spec(6, &n16).expect("activation.catalog.pinned.v1");
        assert_eq!(s16.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "activation.catalog.pinned.v1#16", &n16).expect("dispatch").is_some());
        let n17 = json!({
            "kind": "fight",
            "op": "creature_power_damage",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.1",
            "target_must_be_creature": true
        });
        let s17 = parse_creature_power_damage_17_spec(6, &n17).expect("creature_power_damage");
        assert_eq!(s17.op, "creature_power_damage");
        assert!(dispatch_w8_bulk_sing_24(6, "creature_power_damage#17", &n17).expect("dispatch").is_some());
        let n18 = json!({
            "actor": "$controller",
            "count": 1,
            "grant_linked_normal_play": true,
            "hidden": true,
            "op": "choose_cards_apnap",
            "players": [
                "$context.target"
            ],
            "predicate": {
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
                "types_all": [],
                "types_any": [],
                "zones": [
                    "hand"
                ]
            },
            "prompt": "Choose a card from your hand to exile.",
            "target": "$context.target",
            "then": "exile",
            "zone": "hand"
        });
        let s18 = parse_choose_cards_apnap_spec(6, &n18).expect("choose_cards_apnap");
        assert_eq!(s18.op, "choose_cards_apnap");
        assert!(dispatch_w8_bulk_sing_24(6, "choose_cards_apnap", &n18).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_19_to_27() {
        let n19 = json!({
            "condition": {
                "scopes": [
                    {
                        "damage_kind": "any",
                        "scope": {
                            "excluded_source_ref": null,
                            "excluded_target_ref": null,
                            "source_characteristics_all": [],
                            "source_characteristics_any": [],
                            "source_characteristics_none": [],
                            "source_colors_any": [],
                            "source_colors_none": [],
                            "source_controller_relation": "any",
                            "source_ref": null,
                            "target_characteristics_all": [
                                "creature",
                                "token"
                            ],
                            "target_characteristics_any": [],
                            "target_characteristics_none": [],
                            "target_controller_relation": "source_controller",
                            "target_kinds": [
                                "permanent"
                            ],
                            "target_ref": null
                        },
                        "source_controller_turn_only": false
                    }
                ]
            },
            "event": "damage",
            "handler_id": "prevention.damage.all.v1",
            "modification": {
                "amount": "all"
            },
            "schema_version": 1
        });
        let s19 = parse_prevention_damage_all_v1_spec(6, &n19).expect("prevention.damage.all.v1");
        assert_eq!(s19.handler_id, "prevention.damage.all.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "prevention.damage.all.v1", &n19).expect("dispatch").is_some());
        let n20 = json!({
            "ability": {
                "ability_id": "ab2",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "38c83332-2d21-450c-ae97-34109b565f59:ability:ab2",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{2}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Target legendary creature becomes a God in addition to its other types. Put a +1/+1 counter on it.",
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
                    "GENERIC": 2,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{2}, {T}: Target legendary creature becomes a God in addition to its other types. Put a +1/+1 counter on it.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "supertypes_any": [
                        "legendary"
                    ],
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
        let s20 = parse_activation_catalog_pinned_v1_20_spec(6, &n20).expect("activation.catalog.pinned.v1");
        assert_eq!(s20.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "activation.catalog.pinned.v1#20", &n20).expect("dispatch").is_some());
        let n21 = json!({
            "end_combat_block_counterparts": {
                "op": "resolve_end_combat_block_counterparts",
                "result": "destroy",
                "schema_version": 1,
                "source": "$source"
            },
            "op": "destroy_targets"
        });
        let s21 = parse_destroy_targets_spec(6, &n21).expect("destroy_targets");
        assert_eq!(s21.op, "destroy_targets");
        assert!(dispatch_w8_bulk_sing_24(6, "destroy_targets", &n21).expect("dispatch").is_some());
        let n22 = json!({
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
        let s22 = parse_ability_activated_mana_fixed_output_v1_22_spec(6, &n22).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s22.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.activated.mana.fixed-output.v1#22", &n22).expect("dispatch").is_some());
        let n23 = json!({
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
        let s23 = parse_resolve_stack_counter_followup_23_spec(6, &n23).expect("resolve_stack_counter_followup");
        assert_eq!(s23.op, "resolve_stack_counter_followup");
        assert!(dispatch_w8_bulk_sing_24(6, "resolve_stack_counter_followup#23", &n23).expect("dispatch").is_some());
        let n24 = json!({
            "creature_power_bite_committed_excess_elf_warriors": 1,
            "kind": "bite",
            "op": "creature_power_damage",
            "source": "$target.0",
            "source_lki": null,
            "target": "$target.1",
            "target_must_be_creature": true
        });
        let s24 = parse_creature_power_damage_24_spec(6, &n24).expect("creature_power_damage");
        assert_eq!(s24.op, "creature_power_damage");
        assert!(dispatch_w8_bulk_sing_24(6, "creature_power_damage#24", &n24).expect("dispatch").is_some());
        let n25 = json!({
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
        let s25 = parse_ability_static_declaration_restriction_v1_25_spec(6, &n25).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s25.handler_id, "ability.static.declaration-restriction.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.static.declaration-restriction.v1#25", &n25).expect("dispatch").is_some());
        let n26 = json!({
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
        let s26 = parse_ability_activated_mana_fixed_output_v1_26_spec(6, &n26).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s26.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.activated.mana.fixed-output.v1#26", &n26).expect("dispatch").is_some());
        let n27 = json!({
            "etb_each_opponent_effect": {
                "controller": "$controller",
                "metric": "party_size"
            },
            "etb_each_opponent_effect_version": 1,
            "op": "etb_each_opponent_party_drain"
        });
        let s27 = parse_etb_each_opponent_party_drain_spec(6, &n27).expect("etb_each_opponent_party_drain");
        assert_eq!(s27.op, "etb_each_opponent_party_drain");
        assert!(dispatch_w8_bulk_sing_24(6, "etb_each_opponent_party_drain", &n27).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_28_to_36() {
        let n28 = json!({
            "binding_id": "blink:c89dfb25f6b7e85e4e74bde7",
            "cards": "$targets",
            "op": "linked_exile_return",
            "phase": "exile",
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 12,
                "tapped": false,
                "timing": "next_end_step"
            }
        });
        let s28 = parse_linked_exile_return_spec(6, &n28).expect("linked_exile_return");
        assert_eq!(s28.op, "linked_exile_return");
        assert!(dispatch_w8_bulk_sing_24(6, "linked_exile_return", &n28).expect("dispatch").is_some());
        let n29 = json!({
            "amount": 1,
            "op": "damage_each_opponent",
            "source": "$source"
        });
        let s29 = parse_damage_each_opponent_spec(6, &n29).expect("damage_each_opponent");
        assert_eq!(s29.op, "damage_each_opponent");
        assert!(dispatch_w8_bulk_sing_24(6, "damage_each_opponent", &n29).expect("dispatch").is_some());
        let n30 = json!({
            "op": "reveal_until_opponent_creatures_goad_control",
            "player": "$controller",
            "schema_version": 1
        });
        let s30 = parse_reveal_until_opponent_creatures_goad_control_spec(6, &n30).expect("reveal_until_opponent_creatures_goad_control");
        assert_eq!(s30.op, "reveal_until_opponent_creatures_goad_control");
        assert!(dispatch_w8_bulk_sing_24(6, "reveal_until_opponent_creatures_goad_control", &n30).expect("dispatch").is_some());
        let n31 = json!({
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
        let s31 = parse_put_card_from_hand_spec(6, &n31).expect("put_card_from_hand");
        assert_eq!(s31.op, "put_card_from_hand");
        assert!(dispatch_w8_bulk_sing_24(6, "put_card_from_hand", &n31).expect("dispatch").is_some());
        let n32 = json!({
            "op": "grim_contest_toughness_mutual_damage",
            "player": "$controller"
        });
        let s32 = parse_grim_contest_toughness_mutual_damage_spec(6, &n32).expect("grim_contest_toughness_mutual_damage");
        assert_eq!(s32.op, "grim_contest_toughness_mutual_damage");
        assert!(dispatch_w8_bulk_sing_24(6, "grim_contest_toughness_mutual_damage", &n32).expect("dispatch").is_some());
        let n33 = json!({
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
        let s33 = parse_ability_static_self_cast_restriction_v1_spec(6, &n33).expect("ability.static.self-cast-restriction.v1");
        assert_eq!(s33.handler_id, "ability.static.self-cast-restriction.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.static.self-cast-restriction.v1", &n33).expect("dispatch").is_some());
        let n34 = json!({
            "controller": "$controller",
            "copy_batch": {
                "kind": "announced_opponent_creatures",
                "schema_version": 2
            },
            "op": "create_token_batch"
        });
        let s34 = parse_create_token_batch_spec(6, &n34).expect("create_token_batch");
        assert_eq!(s34.op, "create_token_batch");
        assert!(dispatch_w8_bulk_sing_24(6, "create_token_batch", &n34).expect("dispatch").is_some());
        let n35 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "chorus",
            "op": "place_counters",
            "source": "$source"
        });
        let s35 = parse_place_counters_35_spec(6, &n35).expect("place_counters");
        assert_eq!(s35.op, "place_counters");
        assert!(dispatch_w8_bulk_sing_24(6, "place_counters#35", &n35).expect("dispatch").is_some());
        let n36 = json!({
            "event": "stack.copy.spell",
            "handler_id": "replacement.stack.additional-spell-copy.v1",
            "schema_version": 1
        });
        let s36 = parse_replacement_stack_additional_spell_copy_v1_spec(6, &n36).expect("replacement.stack.additional-spell-copy.v1");
        assert_eq!(s36.handler_id, "replacement.stack.additional-spell-copy.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "replacement.stack.additional-spell-copy.v1", &n36).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_37_to_45_and_dispatch() {
        let n37 = json!({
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
        let s37 = parse_ability_static_declaration_restriction_v1_37_spec(6, &n37).expect("ability.static.declaration-restriction.v1");
        assert_eq!(s37.handler_id, "ability.static.declaration-restriction.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "ability.static.declaration-restriction.v1#37", &n37).expect("dispatch").is_some());
        let n38 = json!({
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
        let s38 = parse_choose_fame_or_fortune_spec(6, &n38).expect("choose_fame_or_fortune");
        assert_eq!(s38.op, "choose_fame_or_fortune");
        assert!(dispatch_w8_bulk_sing_24(6, "choose_fame_or_fortune", &n38).expect("dispatch").is_some());
        let n39 = json!({
            "event": "permanent.face_up.admission",
            "handler_id": "rule.permanent-face-up.attached-prohibition.v1",
            "schema_version": 1
        });
        let s39 = parse_rule_permanent_face_up_attached_prohibition_v1_spec(6, &n39).expect("rule.permanent-face-up.attached-prohibition.v1");
        assert_eq!(s39.handler_id, "rule.permanent-face-up.attached-prohibition.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "rule.permanent-face-up.attached-prohibition.v1", &n39).expect("dispatch").is_some());
        let n40 = json!({
            "op": "bioshift_move_plus_one_counters",
            "player": "$controller",
            "version": 1
        });
        let s40 = parse_bioshift_move_plus_one_counters_spec(6, &n40).expect("bioshift_move_plus_one_counters");
        assert_eq!(s40.op, "bioshift_move_plus_one_counters");
        assert!(dispatch_w8_bulk_sing_24(6, "bioshift_move_plus_one_counters", &n40).expect("dispatch").is_some());
        let n41 = json!({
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
        let s41 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n41).expect("continuous.attached.fixed-characteristics.v1");
        assert_eq!(s41.handler_id, "continuous.attached.fixed-characteristics.v1");
        assert!(dispatch_w8_bulk_sing_24(6, "continuous.attached.fixed-characteristics.v1", &n41).expect("dispatch").is_some());
        let n42 = json!({
            "card": "$target_group.clause_0.0",
            "controller": "$controller",
            "op": "reanimate",
            "tapped": false
        });
        let s42 = parse_reanimate_spec(6, &n42).expect("reanimate");
        assert_eq!(s42.op, "reanimate");
        assert!(dispatch_w8_bulk_sing_24(6, "reanimate", &n42).expect("dispatch").is_some());
        let n43 = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "cast_spell_color_counter_version": 1,
            "counter": "+1/+1",
            "op": "place_counters",
            "source": "$source"
        });
        let s43 = parse_place_counters_43_spec(6, &n43).expect("place_counters");
        assert_eq!(s43.op, "place_counters");
        assert!(dispatch_w8_bulk_sing_24(6, "place_counters#43", &n43).expect("dispatch").is_some());
        let n44 = json!({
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
        let s44 = parse_create_token_44_spec(6, &n44).expect("create_token");
        assert_eq!(s44.op, "create_token");
        assert!(dispatch_w8_bulk_sing_24(6, "create_token#44", &n44).expect("dispatch").is_some());
        let n45 = json!({
            "count": 1,
            "op": "draw",
            "player": "$controller",
            "private": true
        });
        let s45 = parse_draw_spec(6, &n45).expect("draw");
        assert_eq!(s45.op, "draw");
        assert!(dispatch_w8_bulk_sing_24(6, "draw", &n45).expect("dispatch").is_some());
        assert!(dispatch_w8_bulk_sing_24(6, "__unregistered__", &json!({})).expect("unknown").is_none());
    }

}
