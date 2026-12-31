//! W8_HOOKLIST:
//! Additive Wave 9A-13 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `0`..`7`,
//! sorted ascending by `oracle_id`, slice `[180:225]`, pool_total 228),
//! joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_13_bulk_sing_21.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `offer_optional_counter_placement` (oracle `70bcec56...`) -> `OfferOptionalCounterPlacement01Spec`
//!  2. `exile_permanent` (oracle `70dc830e...`) -> `ExilePermanentSpec`
//!  3. `activation.catalog.pinned.v1` (oracle `715cb547...`) -> `ActivationCatalogPinnedV103Spec`
//!  4. `choose_option` (oracle `715d0777...`) -> `ChooseOption04Spec`
//!  5. `create_token` (oracle `71620e92...`) -> `CreateToken05Spec`
//!  6. `offer_optional_counter_placement` (oracle `71b5a3b4...`) -> `OfferOptionalCounterPlacement06Spec`
//!  7. `tablet_of_the_guilds_cast_lifegain` (oracle `71ce7034...`) -> `TabletOfTheGuildsCastLifegainSpec`
//!  8. `tap` (oracle `71d8b7f5...`) -> `TapSpec`
//!  9. `continuous.anthem.source-counter-total-query.v4` (oracle `726cd041...`) -> `ContinuousAnthemSourceCounterTotalQueryV4Spec`
//! 10. `apply_if_public_condition` (oracle `72deedab...`) -> `ApplyIfPublicConditionSpec`
//! 11. `activation.catalog.pinned.v1` (oracle `730fbd6a...`) -> `ActivationCatalogPinnedV111Spec`
//! 12. `choose_option` (oracle `732aaa4b...`) -> `ChooseOption12Spec`
//! 13. `continuous.characteristics.fixed-public-state.v1` (oracle `733cfc16...`) -> `ContinuousCharacteristicsFixedPublicStateV1Spec`
//! 14. `offer_optional_effect` (oracle `73413bd5...`) -> `OfferOptionalEffect14Spec`
//! 15. `apply_source_characteristics_until_end_of_turn` (oracle `741c51f1...`) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 16. `fixed_library_selection` (oracle `741dc9c3...`) -> `FixedLibrarySelectionSpec`
//! 17. `reanimate_targets` (oracle `7424560f...`) -> `ReanimateTargetsSpec`
//! 18. `offer_optional_effect` (oracle `74acdcbc...`) -> `OfferOptionalEffect18Spec`
//! 19. `rule.battlefield-entry.creature-card-origin-prohibition.v1` (oracle `753cb2b2...`) -> `RuleBattlefieldEntryCreatureCardOriginProhibitionV1Spec`
//! 20. `modification.cast-cost.fixed-query.v1` (oracle `755230c3...`) -> `ModificationCastCostFixedQueryV1Spec`
//! 21. `arashin_war_beast_combat_manifest` (oracle `75c81ce4...`) -> `ArashinWarBeastCombatManifestSpec`
//! 22. `activation.catalog.pinned.v1` (oracle `764121bf...`) -> `ActivationCatalogPinnedV122Spec`
//! 23. `continuous.characteristics.controlled-chosen-subtype.v1` (oracle `76642e7a...`) -> `ContinuousCharacteristicsControlledChosenSubtypeV1Spec`
//! 24. `counter_stack_target` (oracle `7687b2a7...`) -> `CounterStackTargetSpec`
//! 25. `modification.cast-cost.self-public.v1` (oracle `76e6c0e7...`) -> `ModificationCastCostSelfPublicV1Spec`
//! 26. `activation.catalog.pinned.v1` (oracle `76f839b0...`) -> `ActivationCatalogPinnedV126Spec`
//! 27. `trigger:front:n2` (oracle `7777fab1...`) -> `TriggerFrontN2Spec`
//! 28. `rule.spell.evoke.elemental-from-hand.v1` (oracle `77a9e7cf...`) -> `RuleSpellEvokeElementalFromHandV1Spec`
//! 29. `create_token` (oracle `77cf4fb1...`) -> `CreateToken29Spec`
//! 30. `briarbridge_patrol_damage_investigate` (oracle `784f0ca3...`) -> `BriarbridgePatrolDamageInvestigateSpec`
//! 31. `continuous.ability.chosen-name-land-colorless-mana.v1` (oracle `78a2972c...`) -> `ContinuousAbilityChosenNameLandColorlessManaV1Spec`
//! 32. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `796f1e1f...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//! 33. `trigger:front:n3` (oracle `797c2b1c...`) -> `TriggerFrontN3Spec`
//! 34. `ability.activated.mana.spend-rule.v4` (oracle `79ba18fd...`) -> `AbilityActivatedManaSpendRuleV434Spec`
//! 35. `ability.static.opponent-creature-activation-grant.v1` (oracle `7abc2a1b...`) -> `AbilityStaticOpponentCreatureActivationGrantV1Spec`
//! 36. `activation.catalog.pinned.v1` (oracle `7b0d7e62...`) -> `ActivationCatalogPinnedV136Spec`
//! 37. `activation.catalog.pinned.v1` (oracle `7b23bceb...`) -> `ActivationCatalogPinnedV137Spec`
//! 38. `ability.activated.mana.spend-rule.v4` (oracle `7c06a368...`) -> `AbilityActivatedManaSpendRuleV438Spec`
//! 39. `draw` (oracle `7cbdba72...`) -> `DrawSpec`
//! 40. `activation.catalog.pinned.v1` (oracle `7cf29c48...`) -> `ActivationCatalogPinnedV140Spec`
//! 41. `static:front:n1` (oracle `7cf59255...`) -> `StaticFrontN1Spec`
//! 42. `counter` (oracle `7d079c78...`) -> `CounterSpec`
//! 43. `ability.activated.mana.fixed-output.v1` (oracle `7d95e72a...`) -> `AbilityActivatedManaFixedOutputV143Spec`
//! 44. `life` (oracle `7dabd64c...`) -> `LifeSpec`
//! 45. `ability.activated.mana.fixed-output.v1` (oracle `7e3085d8...`) -> `AbilityActivatedManaFixedOutputV145Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, explicit `schema_version >= 6` gating
//! on every public parser entrypoint, and 1-arg `LoweringError::native(...)`.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_21;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "offer_optional_counter_placement#01" => super::w8_bulk_sing_21::parse_offer_optional_counter_placement_01_spec(ctx.schema_version, node)
//!      - "exile_permanent" => super::w8_bulk_sing_21::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#03" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_03_spec(ctx.schema_version, node)
//!      - "choose_option#04" => super::w8_bulk_sing_21::parse_choose_option_04_spec(ctx.schema_version, node)
//!      - "create_token#05" => super::w8_bulk_sing_21::parse_create_token_05_spec(ctx.schema_version, node)
//!      - "offer_optional_counter_placement#06" => super::w8_bulk_sing_21::parse_offer_optional_counter_placement_06_spec(ctx.schema_version, node)
//!      - "tablet_of_the_guilds_cast_lifegain" => super::w8_bulk_sing_21::parse_tablet_of_the_guilds_cast_lifegain_spec(ctx.schema_version, node)
//!      - "tap" => super::w8_bulk_sing_21::parse_tap_spec(ctx.schema_version, node)
//!      - "continuous.anthem.source-counter-total-query.v4" => super::w8_bulk_sing_21::parse_continuous_anthem_source_counter_total_query_v4_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_sing_21::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#11" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_11_spec(ctx.schema_version, node)
//!      - "choose_option#12" => super::w8_bulk_sing_21::parse_choose_option_12_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v1" => super::w8_bulk_sing_21::parse_continuous_characteristics_fixed_public_state_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_effect#14" => super::w8_bulk_sing_21::parse_offer_optional_effect_14_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_21::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_sing_21::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "reanimate_targets" => super::w8_bulk_sing_21::parse_reanimate_targets_spec(ctx.schema_version, node)
//!      - "offer_optional_effect#18" => super::w8_bulk_sing_21::parse_offer_optional_effect_18_spec(ctx.schema_version, node)
//!      - "rule.battlefield-entry.creature-card-origin-prohibition.v1" => super::w8_bulk_sing_21::parse_rule_battlefield_entry_creature_card_origin_prohibition_v1_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.fixed-query.v1" => super::w8_bulk_sing_21::parse_modification_cast_cost_fixed_query_v1_spec(ctx.schema_version, node)
//!      - "arashin_war_beast_combat_manifest" => super::w8_bulk_sing_21::parse_arashin_war_beast_combat_manifest_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#22" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_22_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.controlled-chosen-subtype.v1" => super::w8_bulk_sing_21::parse_continuous_characteristics_controlled_chosen_subtype_v1_spec(ctx.schema_version, node)
//!      - "counter_stack_target" => super::w8_bulk_sing_21::parse_counter_stack_target_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.self-public.v1" => super::w8_bulk_sing_21::parse_modification_cast_cost_self_public_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#26" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_26_spec(ctx.schema_version, node)
//!      - "trigger:front:n2" => super::w8_bulk_sing_21::parse_trigger_front_n2_spec(ctx.schema_version, node)
//!      - "rule.spell.evoke.elemental-from-hand.v1" => super::w8_bulk_sing_21::parse_rule_spell_evoke_elemental_from_hand_v1_spec(ctx.schema_version, node)
//!      - "create_token#29" => super::w8_bulk_sing_21::parse_create_token_29_spec(ctx.schema_version, node)
//!      - "briarbridge_patrol_damage_investigate" => super::w8_bulk_sing_21::parse_briarbridge_patrol_damage_investigate_spec(ctx.schema_version, node)
//!      - "continuous.ability.chosen-name-land-colorless-mana.v1" => super::w8_bulk_sing_21::parse_continuous_ability_chosen_name_land_colorless_mana_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_21::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "trigger:front:n3" => super::w8_bulk_sing_21::parse_trigger_front_n3_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.spend-rule.v4#34" => super::w8_bulk_sing_21::parse_ability_activated_mana_spend_rule_v4_34_spec(ctx.schema_version, node)
//!      - "ability.static.opponent-creature-activation-grant.v1" => super::w8_bulk_sing_21::parse_ability_static_opponent_creature_activation_grant_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#36" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_36_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#37" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_37_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.spend-rule.v4#38" => super::w8_bulk_sing_21::parse_ability_activated_mana_spend_rule_v4_38_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_sing_21::parse_draw_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1#40" => super::w8_bulk_sing_21::parse_activation_catalog_pinned_v1_40_spec(ctx.schema_version, node)
//!      - "static:front:n1" => super::w8_bulk_sing_21::parse_static_front_n1_spec(ctx.schema_version, node)
//!      - "counter" => super::w8_bulk_sing_21::parse_counter_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#43" => super::w8_bulk_sing_21::parse_ability_activated_mana_fixed_output_v1_43_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_sing_21::parse_life_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1#45" => super::w8_bulk_sing_21::parse_ability_activated_mana_fixed_output_v1_45_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_21_SCHEMA_VERSION: u16 = 6;

const K01_OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS: &[&str] = &["effect", "op", "player"];
const K02_EXILE_PERMANENT_KEYS: &[&str] = &["card", "op"];
const K03_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K04_CHOOSE_OPTION_KEYS: &[&str] = &["chosen_type_tap_state", "op", "options", "player", "prompt", "then_by_choice"];
const K05_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K06_OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS: &[&str] = &["effect", "op", "player"];
const K07_TABLET_OF_THE_GUILDS_CAST_LIFEGAIN_KEYS: &[&str] = &["op", "player", "version"];
const K08_TAP_KEYS: &[&str] = &["card", "op", "tap_enchanted_unattach_equipment"];
const K09_CONTINUOUS_ANTHEM_SOURCE_COUNTER_TOTAL_QUERY_V4_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K10_APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["counter_count", "entrant_power_branch_version", "minimum", "op", "player"];
const K11_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K12_CHOOSE_OPTION_KEYS: &[&str] = &["op", "paired_token_creators", "player", "token", "x", "x_use"];
const K13_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K14_OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const K15_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "schema_version"];
const K16_FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["entry_tapped", "look_count", "maximum", "minimum", "op", "otherwise_token", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const K17_REANIMATE_TARGETS_KEYS: &[&str] = &["announced_target_count", "battlefield_controller", "battlefield_tapped", "cards", "graveyard_attachment_entry", "maximum_targets", "op", "recipient", "schema_version"];
const K18_OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["controlled_noncombat_opponent_damage_impulse_version", "effects", "op", "player"];
const K19_RULE_BATTLEFIELD_ENTRY_CREATURE_CARD_ORIGIN_PROHIBITION_V1_KEYS: &[&str] = &["card_type", "event", "handler_id", "schema_version", "source_zones"];
const K20_MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K21_ARASHIN_WAR_BEAST_COMBAT_MANIFEST_KEYS: &[&str] = &["op", "player"];
const K22_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K23_CONTINUOUS_CHARACTERISTICS_CONTROLLED_CHOSEN_SUBTYPE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version"];
const K24_COUNTER_STACK_TARGET_KEYS: &[&str] = &["counter_destination", "op", "stack"];
const K25_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K26_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K27_TRIGGER_FRONT_N2_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K28_RULE_SPELL_EVOKE_ELEMENTAL_FROM_HAND_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const K29_CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K30_BRIARBRIDGE_PATROL_DAMAGE_INVESTIGATE_KEYS: &[&str] = &["op", "player"];
const K31_CONTINUOUS_ABILITY_CHOSEN_NAME_LAND_COLORLESS_MANA_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K32_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "requires_complete_card_program", "rule_id", "schema_version"];
const K33_TRIGGER_FRONT_N3_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K34_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K35_ABILITY_STATIC_OPPONENT_CREATURE_ACTIVATION_GRANT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K36_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K37_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K38_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K39_DRAW_KEYS: &[&str] = &["cast_locked_amount_result", "op", "player"];
const K40_ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K41_STATIC_FRONT_N1_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K42_COUNTER_KEYS: &[&str] = &["card", "counter", "delta", "op", "source"];
const K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K44_LIFE_KEYS: &[&str] = &["delta", "op", "paired_kicker_entry_life", "player"];
const K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalCounterPlacement01Spec {
    pub effect: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV103Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption04Spec {
    pub chosen_type_tap_state: i64,
    pub op: String,
    pub options: Value,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken05Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalCounterPlacement06Spec {
    pub effect: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TabletOfTheGuildsCastLifegainSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: Value,
    pub op: String,
    pub tap_enchanted_unattach_equipment: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemSourceCounterTotalQueryV4Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub counter_count: i64,
    pub entrant_power_branch_version: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV111Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption12Spec {
    pub op: String,
    pub paired_token_creators: i64,
    pub player: String,
    pub token: Value,
    pub x: Value,
    pub x_use: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect14Spec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub otherwise_token: Value,
    pub player: String,
    pub predicate_groups: Value,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateTargetsSpec {
    pub announced_target_count: bool,
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub cards: String,
    pub graveyard_attachment_entry: Value,
    pub maximum_targets: Value,
    pub op: String,
    pub recipient: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect18Spec {
    pub controlled_noncombat_opponent_damage_impulse_version: i64,
    pub effects: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleBattlefieldEntryCreatureCardOriginProhibitionV1Spec {
    pub card_type: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_zones: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArashinWarBeastCombatManifestSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV122Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsControlledChosenSubtypeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub counter_destination: String,
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub reduction: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV126Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerFrontN2Spec {
    pub ability_id: String,
    pub active_zones: Value,
    pub capability_dependencies: Value,
    pub choices: Value,
    pub continuous_effects: Value,
    pub copy_behavior: Value,
    pub costs: Value,
    pub delayed_effects: Value,
    pub durations: Value,
    pub effect_nodes: Value,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Value,
    pub modes: Value,
    pub prevention_effects: Value,
    pub replacement_effects: Value,
    pub residual_ids: Value,
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Value,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Value,
    pub trust_closure: Value,
    pub zone_permissions: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellEvokeElementalFromHandV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken29Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BriarbridgePatrolDamageInvestigateSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityChosenNameLandColorlessManaV1Spec {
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
    pub requires_complete_card_program: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TriggerFrontN3Spec {
    pub ability_id: String,
    pub active_zones: Value,
    pub capability_dependencies: Value,
    pub choices: Value,
    pub continuous_effects: Value,
    pub copy_behavior: Value,
    pub costs: Value,
    pub delayed_effects: Value,
    pub durations: Value,
    pub effect_nodes: Value,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Value,
    pub modes: Value,
    pub prevention_effects: Value,
    pub replacement_effects: Value,
    pub residual_ids: Value,
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Value,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Value,
    pub trust_closure: Value,
    pub zone_permissions: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV434Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticOpponentCreatureActivationGrantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV136Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV137Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV438Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub cast_locked_amount_result: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV140Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticFrontN1Spec {
    pub ability_id: String,
    pub active_zones: Value,
    pub capability_dependencies: Value,
    pub choices: Value,
    pub continuous_effects: Value,
    pub copy_behavior: Value,
    pub costs: Value,
    pub delayed_effects: Value,
    pub durations: Value,
    pub effect_nodes: Value,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Value,
    pub modes: Value,
    pub prevention_effects: Value,
    pub replacement_effects: Value,
    pub residual_ids: Value,
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Value,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Value,
    pub trust_closure: Value,
    pub zone_permissions: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterSpec {
    pub card: String,
    pub counter: String,
    pub delta: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV143Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub paired_kicker_entry_life: Value,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV145Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_offer_optional_counter_placement_01_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalCounterPlacement01Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for offer_optional_counter_placement"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for offer_optional_counter_placement")
    })?;
    if !has_exact_keys(map, K01_OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for offer_optional_counter_placement"));
    }
    let spec: OfferOptionalCounterPlacement01Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid offer_optional_counter_placement spec: {err}"))
    })?;
    if spec.op != "offer_optional_counter_placement" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for offer_optional_counter_placement: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_exile_permanent_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePermanentSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for exile_permanent"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for exile_permanent")
    })?;
    if !has_exact_keys(map, K02_EXILE_PERMANENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for exile_permanent"));
    }
    let spec: ExilePermanentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid exile_permanent spec: {err}"))
    })?;
    if spec.op != "exile_permanent" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for exile_permanent: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_03_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV103Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K03_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV103Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_option_04_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOption04Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for choose_option"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for choose_option")
    })?;
    if !has_exact_keys(map, K04_CHOOSE_OPTION_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for choose_option"));
    }
    let spec: ChooseOption04Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for choose_option: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_create_token_05_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken05Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for create_token"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for create_token")
    })?;
    if !has_exact_keys(map, K05_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for create_token"));
    }
    let spec: CreateToken05Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for create_token: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_counter_placement_06_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalCounterPlacement06Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for offer_optional_counter_placement"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for offer_optional_counter_placement")
    })?;
    if !has_exact_keys(map, K06_OFFER_OPTIONAL_COUNTER_PLACEMENT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for offer_optional_counter_placement"));
    }
    let spec: OfferOptionalCounterPlacement06Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid offer_optional_counter_placement spec: {err}"))
    })?;
    if spec.op != "offer_optional_counter_placement" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for offer_optional_counter_placement: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_tablet_of_the_guilds_cast_lifegain_spec(schema_version: u16, node: &Value) -> LoweringResult<TabletOfTheGuildsCastLifegainSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for tablet_of_the_guilds_cast_lifegain"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for tablet_of_the_guilds_cast_lifegain")
    })?;
    if !has_exact_keys(map, K07_TABLET_OF_THE_GUILDS_CAST_LIFEGAIN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for tablet_of_the_guilds_cast_lifegain"));
    }
    let spec: TabletOfTheGuildsCastLifegainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid tablet_of_the_guilds_cast_lifegain spec: {err}"))
    })?;
    if spec.op != "tablet_of_the_guilds_cast_lifegain" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for tablet_of_the_guilds_cast_lifegain: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_tap_spec(schema_version: u16, node: &Value) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for tap"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for tap")
    })?;
    if !has_exact_keys(map, K08_TAP_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for tap"));
    }
    let spec: TapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid tap spec: {err}"))
    })?;
    if spec.op != "tap" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for tap: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_anthem_source_counter_total_query_v4_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAnthemSourceCounterTotalQueryV4Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for continuous.anthem.source-counter-total-query.v4"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for continuous.anthem.source-counter-total-query.v4")
    })?;
    if !has_exact_keys(map, K09_CONTINUOUS_ANTHEM_SOURCE_COUNTER_TOTAL_QUERY_V4_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for continuous.anthem.source-counter-total-query.v4"));
    }
    let spec: ContinuousAnthemSourceCounterTotalQueryV4Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid continuous.anthem.source-counter-total-query.v4 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.anthem.source-counter-total-query.v4" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for continuous.anthem.source-counter-total-query.v4: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for apply_if_public_condition"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for apply_if_public_condition")
    })?;
    if !has_exact_keys(map, K10_APPLY_IF_PUBLIC_CONDITION_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for apply_if_public_condition"));
    }
    let spec: ApplyIfPublicConditionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid apply_if_public_condition spec: {err}"))
    })?;
    if spec.op != "apply_if_public_condition" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for apply_if_public_condition: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_11_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV111Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K11_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV111Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_choose_option_12_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOption12Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for choose_option"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for choose_option")
    })?;
    if !has_exact_keys(map, K12_CHOOSE_OPTION_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for choose_option"));
    }
    let spec: ChooseOption12Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for choose_option: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for continuous.characteristics.fixed-public-state.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for continuous.characteristics.fixed-public-state.v1")
    })?;
    if !has_exact_keys(map, K13_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for continuous.characteristics.fixed-public-state.v1"));
    }
    let spec: ContinuousCharacteristicsFixedPublicStateV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid continuous.characteristics.fixed-public-state.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for continuous.characteristics.fixed-public-state.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_14_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect14Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for offer_optional_effect"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K14_OFFER_OPTIONAL_EFFECT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for offer_optional_effect"));
    }
    let spec: OfferOptionalEffect14Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid offer_optional_effect spec: {err}"))
    })?;
    if spec.op != "offer_optional_effect" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for offer_optional_effect: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K15_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for apply_source_characteristics_until_end_of_turn"));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for fixed_library_selection"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for fixed_library_selection")
    })?;
    if !has_exact_keys(map, K16_FIXED_LIBRARY_SELECTION_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for fixed_library_selection"));
    }
    let spec: FixedLibrarySelectionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid fixed_library_selection spec: {err}"))
    })?;
    if spec.op != "fixed_library_selection" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for fixed_library_selection: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_reanimate_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for reanimate_targets"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for reanimate_targets")
    })?;
    if !has_exact_keys(map, K17_REANIMATE_TARGETS_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for reanimate_targets"));
    }
    let spec: ReanimateTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid reanimate_targets spec: {err}"))
    })?;
    if spec.op != "reanimate_targets" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for reanimate_targets: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_18_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffect18Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for offer_optional_effect"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K18_OFFER_OPTIONAL_EFFECT_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for offer_optional_effect"));
    }
    let spec: OfferOptionalEffect18Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid offer_optional_effect spec: {err}"))
    })?;
    if spec.op != "offer_optional_effect" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for offer_optional_effect: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_rule_battlefield_entry_creature_card_origin_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleBattlefieldEntryCreatureCardOriginProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for rule.battlefield-entry.creature-card-origin-prohibition.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for rule.battlefield-entry.creature-card-origin-prohibition.v1")
    })?;
    if !has_exact_keys(map, K19_RULE_BATTLEFIELD_ENTRY_CREATURE_CARD_ORIGIN_PROHIBITION_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for rule.battlefield-entry.creature-card-origin-prohibition.v1"));
    }
    let spec: RuleBattlefieldEntryCreatureCardOriginProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid rule.battlefield-entry.creature-card-origin-prohibition.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.battlefield-entry.creature-card-origin-prohibition.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for rule.battlefield-entry.creature-card-origin-prohibition.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_modification_cast_cost_fixed_query_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ModificationCastCostFixedQueryV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for modification.cast-cost.fixed-query.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for modification.cast-cost.fixed-query.v1")
    })?;
    if !has_exact_keys(map, K20_MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for modification.cast-cost.fixed-query.v1"));
    }
    let spec: ModificationCastCostFixedQueryV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid modification.cast-cost.fixed-query.v1 spec: {err}"))
    })?;
    if spec.handler_id != "modification.cast-cost.fixed-query.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for modification.cast-cost.fixed-query.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_arashin_war_beast_combat_manifest_spec(schema_version: u16, node: &Value) -> LoweringResult<ArashinWarBeastCombatManifestSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for arashin_war_beast_combat_manifest"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for arashin_war_beast_combat_manifest")
    })?;
    if !has_exact_keys(map, K21_ARASHIN_WAR_BEAST_COMBAT_MANIFEST_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for arashin_war_beast_combat_manifest"));
    }
    let spec: ArashinWarBeastCombatManifestSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid arashin_war_beast_combat_manifest spec: {err}"))
    })?;
    if spec.op != "arashin_war_beast_combat_manifest" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for arashin_war_beast_combat_manifest: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_22_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV122Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K22_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV122Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_continuous_characteristics_controlled_chosen_subtype_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsControlledChosenSubtypeV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for continuous.characteristics.controlled-chosen-subtype.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for continuous.characteristics.controlled-chosen-subtype.v1")
    })?;
    if !has_exact_keys(map, K23_CONTINUOUS_CHARACTERISTICS_CONTROLLED_CHOSEN_SUBTYPE_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for continuous.characteristics.controlled-chosen-subtype.v1"));
    }
    let spec: ContinuousCharacteristicsControlledChosenSubtypeV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid continuous.characteristics.controlled-chosen-subtype.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.characteristics.controlled-chosen-subtype.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for continuous.characteristics.controlled-chosen-subtype.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for counter_stack_target"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for counter_stack_target")
    })?;
    if !has_exact_keys(map, K24_COUNTER_STACK_TARGET_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for counter_stack_target"));
    }
    let spec: CounterStackTargetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid counter_stack_target spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for counter_stack_target: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_modification_cast_cost_self_public_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for modification.cast-cost.self-public.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for modification.cast-cost.self-public.v1")
    })?;
    if !has_exact_keys(map, K25_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for modification.cast-cost.self-public.v1"));
    }
    let spec: ModificationCastCostSelfPublicV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid modification.cast-cost.self-public.v1 spec: {err}"))
    })?;
    if spec.handler_id != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for modification.cast-cost.self-public.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_26_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV126Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K26_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV126Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_trigger_front_n2_spec(schema_version: u16, node: &Value) -> LoweringResult<TriggerFrontN2Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for trigger:front:n2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for trigger:front:n2")
    })?;
    if !has_exact_keys(map, K27_TRIGGER_FRONT_N2_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for trigger:front:n2"));
    }
    let spec: TriggerFrontN2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid trigger:front:n2 spec: {err}"))
    })?;
    if spec.ability_id != "trigger:front:n2" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected ability_id for trigger:front:n2: {}", spec.ability_id)));
    }
    Ok(spec)
}

pub fn parse_rule_spell_evoke_elemental_from_hand_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleSpellEvokeElementalFromHandV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for rule.spell.evoke.elemental-from-hand.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for rule.spell.evoke.elemental-from-hand.v1")
    })?;
    if !has_exact_keys(map, K28_RULE_SPELL_EVOKE_ELEMENTAL_FROM_HAND_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for rule.spell.evoke.elemental-from-hand.v1"));
    }
    let spec: RuleSpellEvokeElementalFromHandV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid rule.spell.evoke.elemental-from-hand.v1 spec: {err}"))
    })?;
    if spec.handler_id != "rule.spell.evoke.elemental-from-hand.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for rule.spell.evoke.elemental-from-hand.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_create_token_29_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken29Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for create_token"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for create_token")
    })?;
    if !has_exact_keys(map, K29_CREATE_TOKEN_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for create_token"));
    }
    let spec: CreateToken29Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for create_token: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_briarbridge_patrol_damage_investigate_spec(schema_version: u16, node: &Value) -> LoweringResult<BriarbridgePatrolDamageInvestigateSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for briarbridge_patrol_damage_investigate"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for briarbridge_patrol_damage_investigate")
    })?;
    if !has_exact_keys(map, K30_BRIARBRIDGE_PATROL_DAMAGE_INVESTIGATE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for briarbridge_patrol_damage_investigate"));
    }
    let spec: BriarbridgePatrolDamageInvestigateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid briarbridge_patrol_damage_investigate spec: {err}"))
    })?;
    if spec.op != "briarbridge_patrol_damage_investigate" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for briarbridge_patrol_damage_investigate: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_continuous_ability_chosen_name_land_colorless_mana_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityChosenNameLandColorlessManaV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for continuous.ability.chosen-name-land-colorless-mana.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for continuous.ability.chosen-name-land-colorless-mana.v1")
    })?;
    if !has_exact_keys(map, K31_CONTINUOUS_ABILITY_CHOSEN_NAME_LAND_COLORLESS_MANA_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for continuous.ability.chosen-name-land-colorless-mana.v1"));
    }
    let spec: ContinuousAbilityChosenNameLandColorlessManaV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid continuous.ability.chosen-name-land-colorless-mana.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.ability.chosen-name-land-colorless-mana.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for continuous.ability.chosen-name-land-colorless-mana.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for replacement.zone.dynamic-self-entry-counter.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for replacement.zone.dynamic-self-entry-counter.v1")
    })?;
    if !has_exact_keys(map, K32_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for replacement.zone.dynamic-self-entry-counter.v1"));
    }
    let spec: ReplacementZoneDynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid replacement.zone.dynamic-self-entry-counter.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for replacement.zone.dynamic-self-entry-counter.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_trigger_front_n3_spec(schema_version: u16, node: &Value) -> LoweringResult<TriggerFrontN3Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for trigger:front:n3"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for trigger:front:n3")
    })?;
    if !has_exact_keys(map, K33_TRIGGER_FRONT_N3_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for trigger:front:n3"));
    }
    let spec: TriggerFrontN3Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid trigger:front:n3 spec: {err}"))
    })?;
    if spec.ability_id != "trigger:front:n3" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected ability_id for trigger:front:n3: {}", spec.ability_id)));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_spend_rule_v4_34_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaSpendRuleV434Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for ability.activated.mana.spend-rule.v4"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for ability.activated.mana.spend-rule.v4")
    })?;
    if !has_exact_keys(map, K34_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for ability.activated.mana.spend-rule.v4"));
    }
    let spec: AbilityActivatedManaSpendRuleV434Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid ability.activated.mana.spend-rule.v4 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.spend-rule.v4" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for ability.activated.mana.spend-rule.v4: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_ability_static_opponent_creature_activation_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticOpponentCreatureActivationGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for ability.static.opponent-creature-activation-grant.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for ability.static.opponent-creature-activation-grant.v1")
    })?;
    if !has_exact_keys(map, K35_ABILITY_STATIC_OPPONENT_CREATURE_ACTIVATION_GRANT_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for ability.static.opponent-creature-activation-grant.v1"));
    }
    let spec: AbilityStaticOpponentCreatureActivationGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid ability.static.opponent-creature-activation-grant.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.opponent-creature-activation-grant.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for ability.static.opponent-creature-activation-grant.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_36_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV136Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K36_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV136Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_37_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV137Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K37_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV137Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_spend_rule_v4_38_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaSpendRuleV438Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for ability.activated.mana.spend-rule.v4"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for ability.activated.mana.spend-rule.v4")
    })?;
    if !has_exact_keys(map, K38_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for ability.activated.mana.spend-rule.v4"));
    }
    let spec: AbilityActivatedManaSpendRuleV438Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid ability.activated.mana.spend-rule.v4 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.spend-rule.v4" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for ability.activated.mana.spend-rule.v4: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for draw"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for draw")
    })?;
    if !has_exact_keys(map, K39_DRAW_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for draw"));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for draw: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_40_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV140Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for activation.catalog.pinned.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K40_ACTIVATION_CATALOG_PINNED_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for activation.catalog.pinned.v1"));
    }
    let spec: ActivationCatalogPinnedV140Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_static_front_n1_spec(schema_version: u16, node: &Value) -> LoweringResult<StaticFrontN1Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for static:front:n1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for static:front:n1")
    })?;
    if !has_exact_keys(map, K41_STATIC_FRONT_N1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for static:front:n1"));
    }
    let spec: StaticFrontN1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid static:front:n1 spec: {err}"))
    })?;
    if spec.ability_id != "static:front:n1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected ability_id for static:front:n1: {}", spec.ability_id)));
    }
    Ok(spec)
}

pub fn parse_counter_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for counter"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for counter")
    })?;
    if !has_exact_keys(map, K42_COUNTER_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for counter"));
    }
    let spec: CounterSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid counter spec: {err}"))
    })?;
    if spec.op != "counter" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for counter: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_43_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV143Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for ability.activated.mana.fixed-output.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for ability.activated.mana.fixed-output.v1"));
    }
    let spec: AbilityActivatedManaFixedOutputV143Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for life"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for life")
    })?;
    if !has_exact_keys(map, K44_LIFE_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for life"));
    }
    let spec: LifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid life spec: {err}"))
    })?;
    if spec.op != "life" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected op for life: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_45_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV145Spec> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for ability.activated.mana.fixed-output.v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_sing_21: expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native("w8_bulk_sing_21: exact key mismatch for ability.activated.mana.fixed-output.v1"));
    }
    let spec: AbilityActivatedManaFixedOutputV145Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_sing_21: invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!("w8_bulk_sing_21: unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Batch Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_sing_21(schema_version: u16, key: &str, node: &Value) -> LoweringResult<Option<Value>> {
    if schema_version < MIN_W8_BULK_SING_21_SCHEMA_VERSION {
        return Err(LoweringError::native("w8_bulk_sing_21: schema_version must be >= 6 for dispatch"));
    }
    match key {
        "offer_optional_counter_placement#01" => {
            let spec = parse_offer_optional_counter_placement_01_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "exile_permanent" => {
            let spec = parse_exile_permanent_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#03" => {
            let spec = parse_activation_catalog_pinned_v1_03_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "choose_option#04" => {
            let spec = parse_choose_option_04_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "create_token#05" => {
            let spec = parse_create_token_05_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "offer_optional_counter_placement#06" => {
            let spec = parse_offer_optional_counter_placement_06_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "tablet_of_the_guilds_cast_lifegain" => {
            let spec = parse_tablet_of_the_guilds_cast_lifegain_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "tap" => {
            let spec = parse_tap_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "continuous.anthem.source-counter-total-query.v4" => {
            let spec = parse_continuous_anthem_source_counter_total_query_v4_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "apply_if_public_condition" => {
            let spec = parse_apply_if_public_condition_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#11" => {
            let spec = parse_activation_catalog_pinned_v1_11_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "choose_option#12" => {
            let spec = parse_choose_option_12_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "continuous.characteristics.fixed-public-state.v1" => {
            let spec = parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "offer_optional_effect#14" => {
            let spec = parse_offer_optional_effect_14_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "apply_source_characteristics_until_end_of_turn" => {
            let spec = parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "fixed_library_selection" => {
            let spec = parse_fixed_library_selection_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "reanimate_targets" => {
            let spec = parse_reanimate_targets_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "offer_optional_effect#18" => {
            let spec = parse_offer_optional_effect_18_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "rule.battlefield-entry.creature-card-origin-prohibition.v1" => {
            let spec = parse_rule_battlefield_entry_creature_card_origin_prohibition_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "modification.cast-cost.fixed-query.v1" => {
            let spec = parse_modification_cast_cost_fixed_query_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "arashin_war_beast_combat_manifest" => {
            let spec = parse_arashin_war_beast_combat_manifest_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#22" => {
            let spec = parse_activation_catalog_pinned_v1_22_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "continuous.characteristics.controlled-chosen-subtype.v1" => {
            let spec = parse_continuous_characteristics_controlled_chosen_subtype_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "counter_stack_target" => {
            let spec = parse_counter_stack_target_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "modification.cast-cost.self-public.v1" => {
            let spec = parse_modification_cast_cost_self_public_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#26" => {
            let spec = parse_activation_catalog_pinned_v1_26_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "trigger:front:n2" => {
            let spec = parse_trigger_front_n2_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "rule.spell.evoke.elemental-from-hand.v1" => {
            let spec = parse_rule_spell_evoke_elemental_from_hand_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "create_token#29" => {
            let spec = parse_create_token_29_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "briarbridge_patrol_damage_investigate" => {
            let spec = parse_briarbridge_patrol_damage_investigate_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "continuous.ability.chosen-name-land-colorless-mana.v1" => {
            let spec = parse_continuous_ability_chosen_name_land_colorless_mana_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "replacement.zone.dynamic-self-entry-counter.v1" => {
            let spec = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "trigger:front:n3" => {
            let spec = parse_trigger_front_n3_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "ability.activated.mana.spend-rule.v4#34" => {
            let spec = parse_ability_activated_mana_spend_rule_v4_34_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "ability.static.opponent-creature-activation-grant.v1" => {
            let spec = parse_ability_static_opponent_creature_activation_grant_v1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#36" => {
            let spec = parse_activation_catalog_pinned_v1_36_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#37" => {
            let spec = parse_activation_catalog_pinned_v1_37_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "ability.activated.mana.spend-rule.v4#38" => {
            let spec = parse_ability_activated_mana_spend_rule_v4_38_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "draw" => {
            let spec = parse_draw_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "activation.catalog.pinned.v1#40" => {
            let spec = parse_activation_catalog_pinned_v1_40_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "static:front:n1" => {
            let spec = parse_static_front_n1_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "counter" => {
            let spec = parse_counter_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "ability.activated.mana.fixed-output.v1#43" => {
            let spec = parse_ability_activated_mana_fixed_output_v1_43_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "life" => {
            let spec = parse_life_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        "ability.activated.mana.fixed-output.v1#45" => {
            let spec = parse_ability_activated_mana_fixed_output_v1_45_spec(schema_version, node)?;
            let out = serde_json::to_value(spec).map_err(|err| LoweringError::native(format!("w8_bulk_sing_21: serialize failed: {err}")))?;
            Ok(Some(out))
        }
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_w9a_13_batch_01() {
        let n01 = json!({
            "effect": {
                "amount": 1,
                "card": "$event.counter_object",
                "counter": "+1/+1",
                "op": "place_counters",
                "source": "$source"
            },
            "op": "offer_optional_counter_placement",
            "player": "$controller"
        });
        let s01 = parse_offer_optional_counter_placement_01_spec(6, &n01).expect("offer_optional_counter_placement");
        assert_eq!(s01.op, "offer_optional_counter_placement");
        assert!(dispatch_w8_bulk_sing_21(6, "offer_optional_counter_placement#01", &n01).expect("dispatch").is_some());
        assert!(parse_offer_optional_counter_placement_01_spec(5, &n01).is_err());
        let mut extra01 = n01.clone();
        extra01.as_object_mut().expect("obj").insert("__extra__".to_string(), json!(true));
        assert!(parse_offer_optional_counter_placement_01_spec(6, &extra01).is_err());
        let n02 = json!({
            "card": "$target.0",
            "op": "exile_permanent"
        });
        let s02 = parse_exile_permanent_spec(6, &n02).expect("exile_permanent");
        assert_eq!(s02.op, "exile_permanent");
        assert!(dispatch_w8_bulk_sing_21(6, "exile_permanent", &n02).expect("dispatch").is_some());
        let n03 = json!({
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "715cb547-726f-4bc8-ad46-297d4dccb881:ability:ab3",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{3}{W}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Create a 5/5 colorless Vehicle artifact token named Zeppelin with flying and crew 3.",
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
                    "GENERIC": 3,
                    "R": 0,
                    "U": 0,
                    "W": 1
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{3}{W}, {T}: Create a 5/5 colorless Vehicle artifact token named Zeppelin with flying and crew 3.",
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
        let s03 = parse_activation_catalog_pinned_v1_03_spec(6, &n03).expect("activation.catalog.pinned.v1");
        assert_eq!(s03.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#03", &n03).expect("dispatch").is_some());
        let n04 = json!({
            "chosen_type_tap_state": 1,
            "op": "choose_option",
            "options": [
                {
                    "id": "artifact",
                    "label": "Artifact"
                },
                {
                    "id": "creature",
                    "label": "Creature"
                },
                {
                    "id": "land",
                    "label": "Land"
                }
            ],
            "player": "$controller",
            "prompt": "Choose artifact, creature, or land.",
            "then_by_choice": {
                "artifact": [
                    {
                        "op": "choose_option",
                        "options": [
                            {
                                "id": "tap",
                                "label": "Tap"
                            },
                            {
                                "id": "untap",
                                "label": "Untap"
                            }
                        ],
                        "player": "$controller",
                        "prompt": "Tap or untap the chosen type?",
                        "then_by_choice": {
                            "tap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                            "tapped": false,
                                            "token": null,
                                            "types_all": [
                                                "artifact"
                                            ],
                                            "types_any": [],
                                            "zones": [
                                                "battlefield"
                                            ]
                                        },
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": true
                                }
                            ],
                            "untap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                            "tapped": true,
                                            "token": null,
                                            "types_all": [
                                                "artifact"
                                            ],
                                            "types_any": [],
                                            "zones": [
                                                "battlefield"
                                            ]
                                        },
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": false
                                }
                            ]
                        }
                    }
                ],
                "creature": [
                    {
                        "op": "choose_option",
                        "options": [
                            {
                                "id": "tap",
                                "label": "Tap"
                            },
                            {
                                "id": "untap",
                                "label": "Untap"
                            }
                        ],
                        "player": "$controller",
                        "prompt": "Tap or untap the chosen type?",
                        "then_by_choice": {
                            "tap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": true
                                }
                            ],
                            "untap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                            "tapped": true,
                                            "token": null,
                                            "types_all": [
                                                "creature"
                                            ],
                                            "types_any": [],
                                            "zones": [
                                                "battlefield"
                                            ]
                                        },
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": false
                                }
                            ]
                        }
                    }
                ],
                "land": [
                    {
                        "op": "choose_option",
                        "options": [
                            {
                                "id": "tap",
                                "label": "Tap"
                            },
                            {
                                "id": "untap",
                                "label": "Untap"
                            }
                        ],
                        "player": "$controller",
                        "prompt": "Tap or untap the chosen type?",
                        "then_by_choice": {
                            "tap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                            "tapped": false,
                                            "token": null,
                                            "types_all": [
                                                "land"
                                            ],
                                            "types_any": [],
                                            "zones": [
                                                "battlefield"
                                            ]
                                        },
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": true
                                }
                            ],
                            "untap": [
                                {
                                    "op": "set_public_tap_state",
                                    "set": {
                                        "controller_relation": "target_player",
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
                                            "tapped": true,
                                            "token": null,
                                            "types_all": [
                                                "land"
                                            ],
                                            "types_any": [],
                                            "zones": [
                                                "battlefield"
                                            ]
                                        },
                                        "target_controller": "$target.0"
                                    },
                                    "source": "$source",
                                    "tapped": false
                                }
                            ]
                        }
                    }
                ]
            }
        });
        let s04 = parse_choose_option_04_spec(6, &n04).expect("choose_option");
        assert_eq!(s04.op, "choose_option");
        assert!(dispatch_w8_bulk_sing_21(6, "choose_option#04", &n04).expect("dispatch").is_some());
        let n05 = json!({
            "characteristics": {
                "colors": [],
                "literal_token_name_version": 1,
                "power": "2",
                "toughness": "2",
                "type_line": "Token Creature \u{2014} Wizard Soldier"
            },
            "controller": "$controller",
            "name": "Cadet",
            "op": "create_token",
            "quantity": 1
        });
        let s05 = parse_create_token_05_spec(6, &n05).expect("create_token");
        assert_eq!(s05.op, "create_token");
        assert!(dispatch_w8_bulk_sing_21(6, "create_token#05", &n05).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_02() {
        let n06 = json!({
            "effect": {
                "amount": 2,
                "counter": "rad",
                "op": "place_player_counters",
                "rad_producer_version": 1,
                "source": "$source",
                "subjects": "controller"
            },
            "op": "offer_optional_counter_placement",
            "player": "$controller"
        });
        let s06 = parse_offer_optional_counter_placement_06_spec(6, &n06).expect("offer_optional_counter_placement");
        assert_eq!(s06.op, "offer_optional_counter_placement");
        assert!(dispatch_w8_bulk_sing_21(6, "offer_optional_counter_placement#06", &n06).expect("dispatch").is_some());
        let n07 = json!({
            "op": "tablet_of_the_guilds_cast_lifegain",
            "player": "$controller",
            "version": 1
        });
        let s07 = parse_tablet_of_the_guilds_cast_lifegain_spec(6, &n07).expect("tablet_of_the_guilds_cast_lifegain");
        assert_eq!(s07.op, "tablet_of_the_guilds_cast_lifegain");
        assert!(dispatch_w8_bulk_sing_21(6, "tablet_of_the_guilds_cast_lifegain", &n07).expect("dispatch").is_some());
        let n08 = json!({
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            },
            "op": "tap",
            "tap_enchanted_unattach_equipment": 1
        });
        let s08 = parse_tap_spec(6, &n08).expect("tap");
        assert_eq!(s08.op, "tap");
        assert!(dispatch_w8_bulk_sing_21(6, "tap", &n08).expect("dispatch").is_some());
        let n09 = json!({
            "condition": {
                "exclude_source": true,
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
                    "subtypes_all": [
                        "human"
                    ],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "target_controller": "source_controller"
            },
            "event": "characteristics.evaluate",
            "handler_id": "continuous.anthem.source-counter-total-query.v4",
            "modifier": {
                "power": 1,
                "source_counter_total": true,
                "toughness": 1
            },
            "schema_version": 4
        });
        let s09 = parse_continuous_anthem_source_counter_total_query_v4_spec(6, &n09).expect("continuous.anthem.source-counter-total-query.v4");
        assert_eq!(s09.handler_id, "continuous.anthem.source-counter-total-query.v4");
        assert!(dispatch_w8_bulk_sing_21(6, "continuous.anthem.source-counter-total-query.v4", &n09).expect("dispatch").is_some());
        let n10 = json!({
            "counter_count": 2,
            "entrant_power_branch_version": 1,
            "minimum": 3,
            "op": "apply_if_public_condition",
            "player": "$controller"
        });
        let s10 = parse_apply_if_public_condition_spec(6, &n10).expect("apply_if_public_condition");
        assert_eq!(s10.op, "apply_if_public_condition");
        assert!(dispatch_w8_bulk_sing_21(6, "apply_if_public_condition", &n10).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_03() {
        let n11 = json!({
            "ability": {
                "ability_id": "ab1",
                "activation_conditions": [
                    {
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "fact": "current_combat_after_blockers",
                            "fact_parameter": null,
                            "kind": "public_fact_at_least",
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        },
                        "kind": "fixed_public_state",
                        "schema_version": 2
                    }
                ],
                "activation_limit": null,
                "builtin_semantic_key": "730fbd6a-096c-4d25-9372-c05f90088f83:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Target unblocked attacking creature becomes blocked. Activate only during combat after blockers are declared.",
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
                "oracle_line": "{T}: Target unblocked attacking creature becomes blocked. Activate only during combat after blockers are declared.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "combat_state": "unblocked_attacking",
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
        let s11 = parse_activation_catalog_pinned_v1_11_spec(6, &n11).expect("activation.catalog.pinned.v1");
        assert_eq!(s11.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#11", &n11).expect("dispatch").is_some());
        let n12 = json!({
            "op": "choose_option",
            "paired_token_creators": 1,
            "player": "$controller",
            "token": {
                "characteristics": {
                    "colors": [
                        "G"
                    ],
                    "literal_token_name_version": 1,
                    "power": "2",
                    "toughness": "2",
                    "type_line": "Token Creature \u{2014} Treefolk"
                },
                "controller": "$controller",
                "name": "Treefolk Token",
                "op": "create_token",
                "quantity": 1
            },
            "x": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "x_use": "stats"
        });
        let s12 = parse_choose_option_12_spec(6, &n12).expect("choose_option");
        assert_eq!(s12.op, "choose_option");
        assert!(dispatch_w8_bulk_sing_21(6, "choose_option#12", &n12).expect("dispatch").is_some());
        let n13 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.fixed-public-state.v1",
            "modifier": {
                "add_abilities": [],
                "power": 3,
                "toughness": 3
            },
            "schema_version": 1,
            "source_condition": {
                "amount": 1,
                "counter_name": null,
                "fact": "opponent_hand_empty",
                "fact_parameter": null,
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4
            },
            "target": {
                "exclude_source": false,
                "kind": "source",
                "predicate": null,
                "target_controller": null,
                "types_all": []
            }
        });
        let s13 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n13).expect("continuous.characteristics.fixed-public-state.v1");
        assert_eq!(s13.handler_id, "continuous.characteristics.fixed-public-state.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "continuous.characteristics.fixed-public-state.v1", &n13).expect("dispatch").is_some());
        let n14 = json!({
            "effects": [
                {
                    "entry_pay_life_equal_power_counters": 1,
                    "op": "lose_life",
                    "schema_version": 1
                }
            ],
            "op": "offer_optional_effect",
            "player": "$controller"
        });
        let s14 = parse_offer_optional_effect_14_spec(6, &n14).expect("offer_optional_effect");
        assert_eq!(s14.op, "offer_optional_effect");
        assert!(dispatch_w8_bulk_sing_21(6, "offer_optional_effect#14", &n14).expect("dispatch").is_some());
        let n15 = json!({
            "card": "$source.zone_object",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12
        });
        let s15 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n15).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s15.op, "apply_source_characteristics_until_end_of_turn");
        assert!(dispatch_w8_bulk_sing_21(6, "apply_source_characteristics_until_end_of_turn", &n15).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_04() {
        let n16 = json!({
            "entry_tapped": true,
            "look_count": 1,
            "maximum": 1,
            "minimum": 0,
            "op": "fixed_library_selection",
            "otherwise_token": {
                "characteristics": {
                    "colors": [
                        "R"
                    ],
                    "literal_token_name_version": 1,
                    "power": "1",
                    "toughness": "1",
                    "type_line": "Token Creature \u{2014} Goblin"
                },
                "controller": "$controller",
                "name": "Goblin Token",
                "op": "create_token",
                "quantity": 1
            },
            "player": "$controller",
            "predicate_groups": [
                [
                    {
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
                            "land"
                        ],
                        "types_any": [],
                        "zones": [
                            "library"
                        ]
                    }
                ]
            ],
            "public_reveal": false,
            "remainder_destination": "keep_top",
            "remainder_order": "chosen",
            "schema_version": 10,
            "selected_destination": "battlefield",
            "selected_reveal": false,
            "selection_policy": "up_to_matching"
        });
        let s16 = parse_fixed_library_selection_spec(6, &n16).expect("fixed_library_selection");
        assert_eq!(s16.op, "fixed_library_selection");
        assert!(dispatch_w8_bulk_sing_21(6, "fixed_library_selection", &n16).expect("dispatch").is_some());
        let n17 = json!({
            "announced_target_count": true,
            "battlefield_controller": "actor",
            "battlefield_tapped": false,
            "cards": "$targets",
            "graveyard_attachment_entry": {
                "schema_version": 1
            },
            "maximum_targets": {
                "kind": "selected_target_count",
                "schema_version": 1
            },
            "op": "reanimate_targets",
            "recipient": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            },
            "schema_version": 68
        });
        let s17 = parse_reanimate_targets_spec(6, &n17).expect("reanimate_targets");
        assert_eq!(s17.op, "reanimate_targets");
        assert!(dispatch_w8_bulk_sing_21(6, "reanimate_targets", &n17).expect("dispatch").is_some());
        let n18 = json!({
            "controlled_noncombat_opponent_damage_impulse_version": 1,
            "effects": [
                {
                    "count": "$context.amount",
                    "duration": "until_end_of_turn",
                    "op": "fixed_impulse_access",
                    "player": "$controller",
                    "schema_version": 19
                }
            ],
            "op": "offer_optional_effect",
            "player": "$controller"
        });
        let s18 = parse_offer_optional_effect_18_spec(6, &n18).expect("offer_optional_effect");
        assert_eq!(s18.op, "offer_optional_effect");
        assert!(dispatch_w8_bulk_sing_21(6, "offer_optional_effect#18", &n18).expect("dispatch").is_some());
        let n19 = json!({
            "card_type": "creature",
            "event": "battlefield.entry.admission",
            "handler_id": "rule.battlefield-entry.creature-card-origin-prohibition.v1",
            "schema_version": 1,
            "source_zones": [
                "graveyard",
                "library"
            ]
        });
        let s19 = parse_rule_battlefield_entry_creature_card_origin_prohibition_v1_spec(6, &n19).expect("rule.battlefield-entry.creature-card-origin-prohibition.v1");
        assert_eq!(s19.handler_id, "rule.battlefield-entry.creature-card-origin-prohibition.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "rule.battlefield-entry.creature-card-origin-prohibition.v1", &n19).expect("dispatch").is_some());
        let n20 = json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.fixed-query.v1",
            "modifier": {
                "affected_controller": "source_controller",
                "cast_origin_zones": [],
                "excluded_cast_origin_zones": [],
                "mana_adjustment": {
                    "GENERIC": -1
                },
                "maximum_mana_value": null,
                "minimum_mana_value": null,
                "multiplier": {
                    "color": null,
                    "counter_name": null,
                    "kind": "turn_value",
                    "maximum": null,
                    "minimum": null,
                    "queries": [],
                    "require_all": false,
                    "schema_version": 2,
                    "turn_fact": "controller_commander_cast_count"
                },
                "ordinal": "any",
                "predicates_any": [
                    {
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
                        "types_any": [
                            "instant",
                            "sorcery"
                        ],
                        "zones": []
                    }
                ],
                "schema_version": 2,
                "turn_relation": "any"
            },
            "schema_version": 3
        });
        let s20 = parse_modification_cast_cost_fixed_query_v1_spec(6, &n20).expect("modification.cast-cost.fixed-query.v1");
        assert_eq!(s20.handler_id, "modification.cast-cost.fixed-query.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "modification.cast-cost.fixed-query.v1", &n20).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_05() {
        let n21 = json!({
            "op": "arashin_war_beast_combat_manifest",
            "player": "$controller"
        });
        let s21 = parse_arashin_war_beast_combat_manifest_spec(6, &n21).expect("arashin_war_beast_combat_manifest");
        assert_eq!(s21.op, "arashin_war_beast_combat_manifest");
        assert!(dispatch_w8_bulk_sing_21(6, "arashin_war_beast_combat_manifest", &n21).expect("dispatch").is_some());
        let n22 = json!({
            "ability": {
                "ability_id": "ab1",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "764121bf-535d-40d0-ab9d-65486da31734:ability:ab1",
                "choices": [
                    {
                        "another": false,
                        "card_type": null,
                        "count": 1,
                        "kind": "discard_one",
                        "predicate": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": true,
                            "owner": "$actor",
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
                        "zone": "hand"
                    }
                ],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{R}, {T}, Discard a card",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Create a token that's a copy of another target creature you control. It gains haste and  Sacrifice it at the beginning of the next end step. Activate only as a sorcery.",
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
                    "R": 1,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{R}, {T}, Discard a card: Create a token that's a copy of another target creature you control. It gains haste and  Sacrifice it at the beginning of the next end step. Activate only as a sorcery.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": true,
                "tap_source": true,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "controller_relation": "you",
                    "count": 1,
                    "source_exclusion": true,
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
        let s22 = parse_activation_catalog_pinned_v1_22_spec(6, &n22).expect("activation.catalog.pinned.v1");
        assert_eq!(s22.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#22", &n22).expect("dispatch").is_some());
        let n23 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.characteristics.controlled-chosen-subtype.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let s23 = parse_continuous_characteristics_controlled_chosen_subtype_v1_spec(6, &n23).expect("continuous.characteristics.controlled-chosen-subtype.v1");
        assert_eq!(s23.handler_id, "continuous.characteristics.controlled-chosen-subtype.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "continuous.characteristics.controlled-chosen-subtype.v1", &n23).expect("dispatch").is_some());
        let n24 = json!({
            "counter_destination": "exile_free_play",
            "op": "counter_stack_target",
            "stack": "$target.0"
        });
        let s24 = parse_counter_stack_target_spec(6, &n24).expect("counter_stack_target");
        assert_eq!(s24.op, "counter_stack_target");
        assert!(dispatch_w8_bulk_sing_21(6, "counter_stack_target", &n24).expect("dispatch").is_some());
        let n25 = json!({
            "event": "cast.cost.modify",
            "handler_id": "modification.cast-cost.self-public.v1",
            "reduction": {
                "schema_version": 1,
                "terms": [
                    {
                        "metric": {
                            "color": null,
                            "kind": "turn_fact",
                            "maximum": null,
                            "minimum": null,
                            "queries": [],
                            "require_all": false,
                            "schema_version": 1,
                            "turn_fact": "opponent_cast_two_spells"
                        },
                        "reduction": {
                            "U": 1
                        },
                        "schema_version": 1
                    }
                ]
            },
            "schema_version": 1
        });
        let s25 = parse_modification_cast_cost_self_public_v1_spec(6, &n25).expect("modification.cast-cost.self-public.v1");
        assert_eq!(s25.handler_id, "modification.cast-cost.self-public.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "modification.cast-cost.self-public.v1", &n25).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_06() {
        let n26 = json!({
            "ability": {
                "ability_id": "ab1",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "76f839b0-1d4c-4ad9-b44f-a8a13d6d109f:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{3}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Put an elixir counter on this artifact.",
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
                    "GENERIC": 3,
                    "R": 0,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{3}, {T}: Put an elixir counter on this artifact.",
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
        let s26 = parse_activation_catalog_pinned_v1_26_spec(6, &n26).expect("activation.catalog.pinned.v1");
        assert_eq!(s26.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#26", &n26).expect("dispatch").is_some());
        let n27 = json!({
            "ability_id": "trigger:front:n2",
            "active_zones": [
                "battlefield"
            ],
            "capability_dependencies": [
                "mana.triggered.fixed_output"
            ],
            "choices": [],
            "continuous_effects": [],
            "copy_behavior": [],
            "costs": null,
            "delayed_effects": [],
            "durations": [],
            "effect_nodes": [],
            "face_id": "front",
            "kind": "triggered",
            "label": "Forsaken Monument \u{2014} Whenever you tap a permanent for {C}, add an additional {C}.",
            "linked_ability_ids": [],
            "modes": [],
            "prevention_effects": [],
            "replacement_effects": [],
            "residual_ids": [],
            "runtime": {
                "coverage": [
                    "generated_oracle_ir",
                    "triggered_ability",
                    "current_ability_fragment_required"
                ],
                "destination": null,
                "event_condition": {
                    "fixed_triggered_mana": {
                        "output": {
                            "C": 1
                        },
                        "produced_color": "C",
                        "schema_version": 1,
                        "scope": "controller",
                        "subject": "permanent"
                    }
                },
                "handlers": [],
                "notes": "",
                "provenance": {
                    "authored_by": "oracle-ir-v1301",
                    "capability_closure_fingerprint": "8b8c6569df5a1b811c3a958ff428a88e079957f1c62724d3cd35f95be3a57346",
                    "capability_profile": "commander_review",
                    "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                    "dependency_trust": "capability_closure_verified",
                    "face_id": "front",
                    "review_status": "capability_closure_verified",
                    "semantic_hash": "e2bbcb04fca8df32339e2133f86e3e221def28c18d2fc9c99b36c10c8b335386",
                    "source_oracle_hash": "d69e11187af62e1a5748b9f084c188a30481d2b8f4ebcea4d047cd1d2a51a638",
                    "source_rulings_hash": "b50511e442d2cc91fbf111db99607ed6b83983319a32cebfefd37a51bccbc7f7",
                    "source_span": {
                        "end": 103,
                        "line": 2,
                        "start": 43
                    },
                    "template_id": "fixed-triggered-mana-v1"
                },
                "requires_arbiter": false,
                "semantic_schema_version": 3,
                "tests": [
                    "oracle_template:fixed-triggered-mana-v1"
                ],
                "trust_level": "trusted",
                "version": 1
            },
            "semantic_key": "7777fab1-df3f-467f-b9e2-46dd2bd2166e:trigger:front:n2",
            "source_span": {
                "end": 103,
                "line": 2,
                "start": 43
            },
            "static_effects": [],
            "targets": null,
            "timing_permissions": {
                "event": "mana.tap.production"
            },
            "triggers": [
                {
                    "condition": {
                        "fixed_triggered_mana": {
                            "output": {
                                "C": 1
                            },
                            "produced_color": "C",
                            "schema_version": 1,
                            "scope": "controller",
                            "subject": "permanent"
                        }
                    },
                    "effect_nodes": [],
                    "event": "mana.tap.production"
                }
            ],
            "trust_closure": {
                "blockers": [],
                "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9",
                "fingerprint": "8b8c6569df5a1b811c3a958ff428a88e079957f1c62724d3cd35f95be3a57346",
                "profile": "commander_review",
                "reachable": [
                    "mana.triggered.fixed_output"
                ],
                "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                "requested": [
                    "mana.triggered.fixed_output"
                ],
                "trusted": true
            },
            "zone_permissions": []
        });
        let s27 = parse_trigger_front_n2_spec(6, &n27).expect("trigger:front:n2");
        assert_eq!(s27.ability_id, "trigger:front:n2");
        assert!(dispatch_w8_bulk_sing_21(6, "trigger:front:n2", &n27).expect("dispatch").is_some());
        let n28 = json!({
            "event": "spell.cast.evoke.cost",
            "grant": {
                "cost_text": "{4}",
                "kind": "granted_evoke_from_hand",
                "origin": "hand",
                "permanent_only": true,
                "requirements": {
                    "GENERIC": 4
                },
                "schema_version": 1,
                "subtype_filter": "elemental"
            },
            "handler_id": "rule.spell.evoke.elemental-from-hand.v1",
            "requires_complete_card_program": true,
            "schema_version": 1
        });
        let s28 = parse_rule_spell_evoke_elemental_from_hand_v1_spec(6, &n28).expect("rule.spell.evoke.elemental-from-hand.v1");
        assert_eq!(s28.handler_id, "rule.spell.evoke.elemental-from-hand.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "rule.spell.evoke.elemental-from-hand.v1", &n28).expect("dispatch").is_some());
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
            "quantity": {
                "binding_id": "front:front:n1:scalar:x:bbb76ec4a214ba639e1dfdf5",
                "characteristic": null,
                "coefficient": 1,
                "history_fact": "controller_tokens_created_this_turn",
                "kind": "scalar_effect_amount",
                "origin": "public_turn_history",
                "schema_version": 1
            }
        });
        let s29 = parse_create_token_29_spec(6, &n29).expect("create_token");
        assert_eq!(s29.op, "create_token");
        assert!(dispatch_w8_bulk_sing_21(6, "create_token#29", &n29).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_07() {
        let n30 = json!({
            "op": "briarbridge_patrol_damage_investigate",
            "player": "$controller"
        });
        let s30 = parse_briarbridge_patrol_damage_investigate_spec(6, &n30).expect("briarbridge_patrol_damage_investigate");
        assert_eq!(s30.op, "briarbridge_patrol_damage_investigate");
        assert!(dispatch_w8_bulk_sing_21(6, "briarbridge_patrol_damage_investigate", &n30).expect("dispatch").is_some());
        let n31 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "continuous.ability.chosen-name-land-colorless-mana.v1",
            "schema_version": 1
        });
        let s31 = parse_continuous_ability_chosen_name_land_colorless_mana_v1_spec(6, &n31).expect("continuous.ability.chosen-name-land-colorless-mana.v1");
        assert_eq!(s31.handler_id, "continuous.ability.chosen-name-land-colorless-mana.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "continuous.ability.chosen-name-land-colorless-mana.v1", &n31).expect("dispatch").is_some());
        let n32 = json!({
            "amount_spec": {
                "calculation": "multiply",
                "coefficient": 1,
                "minimum": null,
                "offset": 0,
                "quantity": null,
                "value_source": "other_controlled_red_and_green_counts"
            },
            "counter_name": "+1/+1",
            "event": "zone.change",
            "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
            "requires_complete_card_program": true,
            "rule_id": "614.1c",
            "schema_version": 1
        });
        let s32 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n32).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert_eq!(s32.handler_id, "replacement.zone.dynamic-self-entry-counter.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "replacement.zone.dynamic-self-entry-counter.v1", &n32).expect("dispatch").is_some());
        let n33 = json!({
            "ability_id": "trigger:front:n3",
            "active_zones": [
                "battlefield"
            ],
            "capability_dependencies": [
                "mana.triggered.chosen_output"
            ],
            "choices": [],
            "continuous_effects": [],
            "copy_behavior": [],
            "costs": null,
            "delayed_effects": [],
            "durations": [],
            "effect_nodes": [],
            "face_id": "front",
            "kind": "triggered",
            "label": "Regal Behemoth \u{2014} Whenever you tap a land for mana while you're the monarch, add an additional one mana of any color.",
            "linked_ability_ids": [],
            "modes": [],
            "prevention_effects": [],
            "replacement_effects": [],
            "residual_ids": [],
            "runtime": {
                "coverage": [
                    "generated_oracle_ir",
                    "triggered_ability",
                    "current_ability_fragment_required"
                ],
                "destination": null,
                "event_condition": {
                    "fixed_triggered_mana": {
                        "basic_only": false,
                        "output": {
                            "amount": 1,
                            "kind": "any_color"
                        },
                        "produced_color": null,
                        "requires_monarch": true,
                        "schema_version": 2,
                        "scope": "controller",
                        "subject": "land",
                        "subtypes_any": []
                    }
                },
                "handlers": [],
                "notes": "",
                "provenance": {
                    "authored_by": "oracle-ir-v1301",
                    "capability_closure_fingerprint": "6a88066c4d99d6122f90bc813c7774f6a573585e830e57e199c0ab213be8b20b",
                    "capability_profile": "commander_review",
                    "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                    "dependency_trust": "capability_closure_verified",
                    "face_id": "front",
                    "review_status": "capability_closure_verified",
                    "semantic_hash": "4ca0a7a86b31234be22fca58ad6f7db0cfd7839f6f0b1af9873f50bccb298a83",
                    "source_oracle_hash": "5d888a9a0002e0cb9e1282641658303386aa5cdbfbd61238653b8dd21f89e757",
                    "source_rulings_hash": "f9d773a75bca96d9fd6850f30e13b6908f0ad504d4bdc4946f19f93fd2910852",
                    "source_span": {
                        "end": 158,
                        "line": 3,
                        "start": 59
                    },
                    "template_id": "chosen-triggered-mana-v2"
                },
                "requires_arbiter": false,
                "semantic_schema_version": 3,
                "tests": [
                    "oracle_template:chosen-triggered-mana-v2"
                ],
                "trust_level": "trusted",
                "version": 1
            },
            "semantic_key": "797c2b1c-c373-4735-b397-f561559c7c61:trigger:front:n3",
            "source_span": {
                "end": 158,
                "line": 3,
                "start": 59
            },
            "static_effects": [],
            "targets": null,
            "timing_permissions": {
                "event": "mana.tap.production"
            },
            "triggers": [
                {
                    "condition": {
                        "fixed_triggered_mana": {
                            "basic_only": false,
                            "output": {
                                "amount": 1,
                                "kind": "any_color"
                            },
                            "produced_color": null,
                            "requires_monarch": true,
                            "schema_version": 2,
                            "scope": "controller",
                            "subject": "land",
                            "subtypes_any": []
                        }
                    },
                    "effect_nodes": [],
                    "event": "mana.tap.production"
                }
            ],
            "trust_closure": {
                "blockers": [],
                "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9",
                "fingerprint": "6a88066c4d99d6122f90bc813c7774f6a573585e830e57e199c0ab213be8b20b",
                "profile": "commander_review",
                "reachable": [
                    "mana.triggered.chosen_output",
                    "mana.triggered.fixed_output"
                ],
                "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                "requested": [
                    "mana.triggered.chosen_output"
                ],
                "trusted": true
            },
            "zone_permissions": []
        });
        let s33 = parse_trigger_front_n3_spec(6, &n33).expect("trigger:front:n3");
        assert_eq!(s33.ability_id, "trigger:front:n3");
        assert!(dispatch_w8_bulk_sing_21(6, "trigger:front:n3", &n33).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_08() {
        let n34 = json!({
            "ability": {
                "ability_id": "ab3",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color. Spend this mana only to cast a creature spell of the chosen type or activate an ability of a creature source of the chosen type.",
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
                "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a creature spell of the chosen type or activate an ability of a creature source of the chosen type.",
                "sacrifice_source": false,
                "spend_restriction": "mana-spend-rule-v2|chosen_creature_or_ability",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.spend-rule.v4",
            "schema_version": 4
        });
        let s34 = parse_ability_activated_mana_spend_rule_v4_34_spec(6, &n34).expect("ability.activated.mana.spend-rule.v4");
        assert_eq!(s34.handler_id, "ability.activated.mana.spend-rule.v4");
        assert!(dispatch_w8_bulk_sing_21(6, "ability.activated.mana.spend-rule.v4#34", &n34).expect("dispatch").is_some());
        let n35 = json!({
            "event": "characteristics.evaluate",
            "handler_id": "ability.static.opponent-creature-activation-grant.v1",
            "schema_version": 1
        });
        let s35 = parse_ability_static_opponent_creature_activation_grant_v1_spec(6, &n35).expect("ability.static.opponent-creature-activation-grant.v1");
        assert_eq!(s35.handler_id, "ability.static.opponent-creature-activation-grant.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "ability.static.opponent-creature-activation-grant.v1", &n35).expect("dispatch").is_some());
        let n36 = json!({
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [
                    {
                        "condition": {
                            "amount": 2,
                            "counter_name": null,
                            "fact": "controller_distinct_creatures_attacked_this_turn",
                            "fact_parameter": null,
                            "kind": "public_fact_at_least",
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4
                        },
                        "kind": "fixed_public_state",
                        "schema_version": 2
                    }
                ],
                "activation_limit": null,
                "builtin_semantic_key": "7b0d7e62-0287-454a-8702-b0bfa7b41245:ability:ab3",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{1}{W}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Draw a card. Activate only if you attacked with two or more creatures this turn.",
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
                    "GENERIC": 1,
                    "R": 0,
                    "U": 0,
                    "W": 1
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{1}{W}, {T}: Draw a card. Activate only if you attacked with two or more creatures this turn.",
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
        let s36 = parse_activation_catalog_pinned_v1_36_spec(6, &n36).expect("activation.catalog.pinned.v1");
        assert_eq!(s36.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#36", &n36).expect("dispatch").is_some());
        let n37 = json!({
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "7b23bceb-1b82-4c9c-b7c1-8e8ef4643fb0:ability:ab3",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{R}{W}, Exile this enchantment",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Exile all creatures you control. At the beginning of the next combat, return those cards to the battlefield under their owner's control and those creatures gain haste until end of turn.",
                "energy_payment": 0,
                "exile_source": true,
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
                    "R": 1,
                    "U": 0,
                    "W": 1
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{R}{W}, Exile this enchantment: Exile all creatures you control. At the beginning of the next combat, return those cards to the battlefield under their owner's control and those creatures gain haste until end of turn.",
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
        let s37 = parse_activation_catalog_pinned_v1_37_spec(6, &n37).expect("activation.catalog.pinned.v1");
        assert_eq!(s37.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#37", &n37).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_09() {
        let n38 = json!({
            "ability": {
                "ability_id": "ab1",
                "cost_text": "{T}",
                "effect_text": "Add one mana of any color. If this mana is spent to cast a creature spell, that creature enters with an additional +1/+1 counter on it.",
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
                "oracle_line": "Genomic Enhancement \u{2014} {T}: Add one mana of any color. If this mana is spent to cast a creature spell, that creature enters with an additional +1/+1 counter on it.",
                "sacrifice_source": false,
                "spend_restriction": "mana-spend-rule-v2|creature_entry_counter",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.spend-rule.v4",
            "schema_version": 4
        });
        let s38 = parse_ability_activated_mana_spend_rule_v4_38_spec(6, &n38).expect("ability.activated.mana.spend-rule.v4");
        assert_eq!(s38.handler_id, "ability.activated.mana.spend-rule.v4");
        assert!(dispatch_w8_bulk_sing_21(6, "ability.activated.mana.spend-rule.v4#38", &n38).expect("dispatch").is_some());
        let n39 = json!({
            "cast_locked_amount_result": {
                "aggregate": {
                    "characteristic": "power",
                    "controller_relation": "source_controller",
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
                    "reduction": "maximum",
                    "schema_version": 1
                },
                "schema_version": 1
            },
            "op": "draw",
            "player": "$controller"
        });
        let s39 = parse_draw_spec(6, &n39).expect("draw");
        assert_eq!(s39.op, "draw");
        assert!(dispatch_w8_bulk_sing_21(6, "draw", &n39).expect("dispatch").is_some());
        let n40 = json!({
            "ability": {
                "ability_id": "ab1",
                "activation_conditions": [],
                "activation_limit": null,
                "builtin_semantic_key": "7cf29c48-ba07-4af3-b846-7f81046f4059:ability:ab1",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{1}{R}, {T}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Put a mine counter on target land.",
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
                    "GENERIC": 1,
                    "R": 1,
                    "U": 0,
                    "W": 0
                },
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{1}{R}, {T}: Put a mine counter on target land.",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": false,
                "tap_source": true,
                "target_schema": {
                    "categories": [
                        "permanent"
                    ],
                    "count": 1,
                    "types_any": [
                        "land"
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
        let s40 = parse_activation_catalog_pinned_v1_40_spec(6, &n40).expect("activation.catalog.pinned.v1");
        assert_eq!(s40.handler_id, "activation.catalog.pinned.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "activation.catalog.pinned.v1#40", &n40).expect("dispatch").is_some());
        let n41 = json!({
            "ability_id": "static:front:n1",
            "active_zones": [
                "battlefield"
            ],
            "capability_dependencies": [
                "combat.block.landwalk.qualified_type"
            ],
            "choices": [],
            "continuous_effects": [],
            "copy_behavior": [],
            "costs": null,
            "delayed_effects": [],
            "durations": [],
            "effect_nodes": [],
            "face_id": "front",
            "kind": "static",
            "label": "Dryad Sophisticate \u{2014} Nonbasic landwalk (This creature can't be blocked as long as defending player controls a nonbasic land.)",
            "linked_ability_ids": [],
            "modes": [],
            "prevention_effects": [],
            "replacement_effects": [],
            "residual_ids": [],
            "runtime": {
                "coverage": [
                    "generated_oracle_ir",
                    "activated_ability",
                    "nonbasic landwalk"
                ],
                "destination": null,
                "event_condition": null,
                "handlers": [],
                "notes": "",
                "provenance": {
                    "authored_by": "oracle-ir-v1301",
                    "capability_closure_fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa",
                    "capability_profile": "commander_review",
                    "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                    "dependency_trust": "capability_closure_verified",
                    "face_id": "front",
                    "review_status": "capability_closure_verified",
                    "semantic_hash": "a6ee0f1f1857d68f91ff98cf4d23a7146bcfda65f7849c4afd3262279e2d51d7",
                    "source_oracle_hash": "35d61152a888870ad9a6edfe52251c5a68270d0388f2f5387832281aed6dd5e5",
                    "source_rulings_hash": "853458189517fba513464cad888ee21ece33014ffce3bb4781d2593981894811",
                    "source_span": {
                        "end": 104,
                        "line": 1,
                        "start": 0
                    },
                    "template_id": "printed-keyword-list-v1"
                },
                "requires_arbiter": false,
                "semantic_schema_version": 3,
                "tests": [
                    "oracle_template:printed-keyword-list-v1"
                ],
                "trust_level": "trusted",
                "version": 1
            },
            "semantic_key": "7cf59255-0ad7-4ca8-bc95-f3a8cc2643d5:static:front:n1",
            "source_span": {
                "end": 104,
                "line": 1,
                "start": 0
            },
            "static_effects": [],
            "targets": null,
            "timing_permissions": {
                "event": "continuous"
            },
            "triggers": [],
            "trust_closure": {
                "blockers": [],
                "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9",
                "fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa",
                "profile": "commander_review",
                "reachable": [
                    "combat.block.landwalk.qualified_type"
                ],
                "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
                "requested": [
                    "combat.block.landwalk.qualified_type"
                ],
                "trusted": true
            },
            "zone_permissions": []
        });
        let s41 = parse_static_front_n1_spec(6, &n41).expect("static:front:n1");
        assert_eq!(s41.ability_id, "static:front:n1");
        assert!(dispatch_w8_bulk_sing_21(6, "static:front:n1", &n41).expect("dispatch").is_some());
    }

    #[test]
    fn test_w9a_13_batch_10() {
        let n42 = json!({
            "card": "$source",
            "counter": "+1/+1",
            "delta": "$context.prevented_amount",
            "op": "counter",
            "source": "$source"
        });
        let s42 = parse_counter_spec(6, &n42).expect("counter");
        assert_eq!(s42.op, "counter");
        assert!(dispatch_w8_bulk_sing_21(6, "counter", &n42).expect("dispatch").is_some());
        let n43 = json!({
            "ability": {
                "ability_id": "ab1",
                "cost_text": "{T}",
                "effect_text": "Add two mana in any combination of colors. Spend this mana only to cast creature spells or activate abilities of creature sources.",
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
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 2
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 1,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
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
                            "R": 1,
                            "U": 0,
                            "W": 1
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 1,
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
                            "U": 2,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 1,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 1,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 1,
                            "R": 0,
                            "U": 1,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 2,
                            "C": 0,
                            "G": 0,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 0,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 1,
                            "C": 0,
                            "G": 1,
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
                            "R": 2,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 1,
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    },
                    {
                        "bundle": {
                            "B": 0,
                            "C": 0,
                            "G": 2,
                            "R": 0,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add two mana in any combination of colors. Spend this mana only to cast creature spells or activate abilities of creature sources.",
                "sacrifice_source": false,
                "spend_restriction": "mana-restriction-v1|ability.types_any=creature|spell.types_any=creature",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s43 = parse_ability_activated_mana_fixed_output_v1_43_spec(6, &n43).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s43.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "ability.activated.mana.fixed-output.v1#43", &n43).expect("dispatch").is_some());
        let n44 = json!({
            "delta": 0,
            "op": "life",
            "paired_kicker_entry_life": {
                "per_kick": 3,
                "schema_version": 1
            },
            "player": "$controller"
        });
        let s44 = parse_life_spec(6, &n44).expect("life");
        assert_eq!(s44.op, "life");
        assert!(dispatch_w8_bulk_sing_21(6, "life", &n44).expect("dispatch").is_some());
        let n45 = json!({
            "ability": {
                "ability_id": "ab2",
                "cost_text": "{T}",
                "effect_text": "Add {R}. Spend this mana only to cast an Equipment spell or activate an equip ability.",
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
                            "R": 1,
                            "U": 0,
                            "W": 0
                        }
                    }
                ],
                "oracle_line": "{T}: Add {R}. Spend this mana only to cast an Equipment spell or activate an equip ability.",
                "sacrifice_source": false,
                "spend_restriction": "equipment_spell_or_equip",
                "tap_source": true
            },
            "event": "activate",
            "handler_id": "ability.activated.mana.fixed-output.v1",
            "schema_version": 1
        });
        let s45 = parse_ability_activated_mana_fixed_output_v1_45_spec(6, &n45).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s45.handler_id, "ability.activated.mana.fixed-output.v1");
        assert!(dispatch_w8_bulk_sing_21(6, "ability.activated.mana.fixed-output.v1#45", &n45).expect("dispatch").is_some());
        assert!(dispatch_w8_bulk_sing_21(6, "__unregistered__", &json!({})).expect("unknown").is_none());
        assert!(dispatch_w8_bulk_sing_21(5, "__unregistered__", &json!({})).is_err());
    }

}
