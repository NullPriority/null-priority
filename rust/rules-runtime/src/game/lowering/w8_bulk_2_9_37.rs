//! W8_HOOKLIST:
//! Additive Wave 8Z-9 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 37)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `c` or `d`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8z_09_bulk_2_9_37.json`).
//!
//! Covered families (45 total):
//!  1. `counter_stack_target` (`CounterStackTargetSpec`) - Spider-Sense (c4485bf9-e7ff-48b5-a983-02900939ee9d)
//!  2. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Argivian Cavalier (c45090bd-a589-45a0-8388-025b8e0b3487)
//!  3. `place_counters` (`PlaceCountersSpec`) - Grafted Growth (c4525b1c-5c3d-494e-b660-ba5a5a28f621)
//!  4. `damage` (`DamageSpec`) - Chainweb Aracnir (c45423ad-1920-46f7-bcc1-ecade5880821)
//!  5. `self_zone_move` (`SelfZoneMoveSpec`) - Gollum, Patient Plotter (c4545884-35b7-47cf-939e-3d5d3fe555a4)
//!  6. `modify_all_matching_permanents_until_end_of_turn` (`ModifyAllMatchingPermanentsUntilEndOfTurnSpec`) - Steeling Stance (c454d5af-5617-4ddf-a9be-dd7d154b55ad)
//!  7. `draw` (`DrawSpec`) - Oketra's Attendant (c45d1df1-92a7-4b36-8e27-1f88c3737bf9)
//!  8. `destroy` (`DestroySpec`) - Lethal Scheme (c4660b3c-a234-4a3e-83e7-e2fa9d556685)
//!  9. `offer_optional_effect` (`OfferOptionalEffectSpec`) - Isperia, Supreme Judge (c46718dc-24dc-4b77-b455-aa4c89570b8d)
//!  10. `exchange_permanent_control` (`ExchangePermanentControlSpec`) - Avarice Totem (c4698dcc-baa0-44c5-a283-22f9dfe150f5)
//!  11. `choose_mana` (`ChooseManaSpec`) - Photon, Mighty Marvel (c46d6f42-5e50-4c0d-8908-360337285f83)
//!  12. `choose_option` (`ChooseOptionSpec`) - Windshaper Planetar (c47050c2-9b46-427e-85d6-058fd6a61e67)
//!  13. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) - Sunbathing Rootwalla (c47ae79c-4e07-47f2-8920-2ab62b471e4f)
//!  14. `schedule_fixed_object_action` (`ScheduleFixedObjectActionSpec`) - Thicket Basilisk (c4822813-cd81-465d-9fe8-3a4c2dcd31ef)
//!  15. `counter-target-spell-activated-ability-or-triggered-ability-v2` (`CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2Spec`) - Voidslime (c4851768-e210-4aaf-935e-715942e198f9)
//!  16. `choose_cards_apnap` (`ChooseCardsApnapSpec`) - Bog Hoodlums (c48ce36d-46c3-4432-8711-1b10f12efc90)
//!  17. `activation.catalog.pinned.v1` (`ActivationCatalogPinnedV1Spec`) - Grafted Wargear (c48cf069-eb20-4a61-b58c-b031ec22a5f0)
//!  18. `grant_cast_permission` (`GrantCastPermissionSpec`) - Gwenom, Remorseless (c48cf135-b280-4e9f-a9d9-225104870741)
//!  19. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) - Whipstitched Zombie (c498f0ff-812a-4106-834b-f43a0a7e0bac)
//!  20. `fixed-temporary-defender-permission-v1` (`FixedTemporaryDefenderPermissionV1Spec`) - Mirror Wall (c4ab446a-97e4-46a5-89a8-180a0bf3447c)
//!  21. `creature_power_damage` (`CreaturePowerDamageSpec`) - Venom Blast (c4b3dc5e-651f-4307-9d76-d728e5054a36)
//!  22. `fixed-resolution-characteristics-v2` (`FixedResolutionCharacteristicsV2Spec`) - Gigantomancer (c4b5567a-f195-4638-94b5-0b933dba1850)
//!  23. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) - Terror of Towashi (c4b6dd8f-cdef-413a-a820-ec47e168b3bd)
//!  24. `search` (`SearchSpec`) - Gleam of Resistance (c4c0a391-4549-4041-bc6d-09f8b756868e)
//!  25. `continuous.ability.fixed-query-grant.v1` (`ContinuousAbilityFixedQueryGrantV1Spec`) - Spiteful Sliver (c4d2c804-1448-4639-b41b-0a86bac083b9)
//!  26. `exile_all` (`ExileAllSpec`) - Airbender Ascension (c4d2fdf9-637d-4e97-ae33-45f2d27bf8cd)
//!  27. `fixed-typed-effect-creature-entry-trigger-v1` (`FixedTypedEffectCreatureEntryTriggerV1Spec`) - Suture Priest (c4d36522-3ace-4bfb-bf2d-1a366f458698)
//!  28. `fixed-typed-effect-public-block-trigger-v1` (`FixedTypedEffectPublicBlockTriggerV1Spec`) - Battle Strain (c4d49ecc-8650-4e91-9a39-a4a25213a5f7)
//!  29. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) - Tangle Wire (c4ea0931-43e0-4214-9e0b-213eee3a7e69)
//!  30. `life` (`LifeSpec`) - Spoils of Adventure (c4f3a6c6-a123-43ad-9513-d65fbff10d02)
//!  31. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) - Step Through (c4fa89c7-f00d-42ef-bd67-407a288cd054)
//!  32. `create_token` (`CreateTokenSpec`) - Blight Mound (c4fe854e-8783-492e-bb2e-9f242ada8a5b)
//!  33. `saga_treasure_threshold_sacrifice` (`SagaTreasureThresholdSacrificeSpec`) - The Misty Mountains Cold (c50282bd-4b57-4c7b-9598-ea67ba49248b)
//!  34. `lose_life` (`LoseLifeSpec`) - Pox Plague (c505d304-9428-4532-87a2-167c69f16969)
//!  35. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - South Pole Voyager (c5173332-68ad-456e-ad85-dd7475464d94)
//!  36. `fixed-affected-player-hand-to-top-v1` (`FixedAffectedPlayerHandToTopV1Spec`) - Phyrexian Chimney Imp (c518f551-112c-4504-a905-e6cb42423638)
//!  37. `fixed-typed-effect-public-multi-event-trigger-v1` (`FixedTypedEffectPublicMultiEventTriggerV1Spec`) - Cult Healer (c51da69b-7fd7-43a3-be29-c44fc0c36130)
//!  38. `delayed_trigger` (`DelayedTriggerSpec`) - Galvanic Iteration (c51ed6e3-813b-49c4-b1de-7f92a77f8f6e)
//!  39. `discard_hands_then_draw` (`DiscardHandsThenDrawSpec`) - Dark Deal (c527eb80-ccac-40b8-8377-c31121613128)
//!  40. `replacement.zone.self-entry-counter.v1` (`ReplacementZoneSelfEntryCounterV1Spec`) - Reconnaissance Partition (c52e4704-6edb-477f-b80c-ea8146d4385f)
//!  41. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) - Willowrush Verge (c52eaa87-9251-4a47-83fd-04e582ade612)
//!  42. `choose_subtype_taps_for_attack_result` (`ChooseSubtypeTapsForAttackResultSpec`) - Myr Battlesphere (c53ba31a-ba27-4e17-9a92-311acb1cab29)
//!  43. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) - Champion of Lambholt (c549b0fd-1e08-4873-952e-a14dc45a0fd2)
//!  44. `activated-mana-restricted-fixed-output-v1` (`ActivatedManaRestrictedFixedOutputV1Spec`) - Flamebraider (c552bd73-ce75-40fd-9d80-9e90b6f45274)
//!  45. `ability.trigger.bushido.v1` (`AbilityTriggerBushidoV1Spec`) - Takeno's Cavalry (c5577514-d2af-4904-9f94-b472228c6e3d)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_37;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_37_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_37::dispatch_w8_bulk_2_9_37`
//!      (or directly to `super::w8_bulk_2_9_37::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_37_SCHEMA_VERSION: u16 = 6;

const K01_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K02_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K03_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K04_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K05_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K06_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K07_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K08_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K09_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K10_EXCHANGE_PERMANENT_CONTROL_EXACT_KEYS: &[&str] = &["left", "op", "right", "schema_version", "scope"];
const K11_CHOOSE_MANA_EXACT_KEYS: &[&str] = &["amount", "op", "player", "production", "retain_until", "schema_version", "selection", "source"];
const K12_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "player", "reselect_attack_batch"];
const K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K14_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K15_COUNTER_TARGET_SPELL_ACTIVATED_ABILITY_OR_TRIGGERED_ABILITY_V2_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K16_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["entry_clash", "if_win", "op", "player"];
const K17_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K18_GRANT_CAST_PERMISSION_EXACT_KEYS: &[&str] = &["library_top_life_play_turn", "op", "player", "schema_version"];
const K19_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K20_FIXED_TEMPORARY_DEFENDER_PERMISSION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K21_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K22_FIXED_RESOLUTION_CHARACTERISTICS_V2_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K23_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K24_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K25_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K26_EXILE_ALL_EXACT_KEYS: &[&str] = &["airbend_selected_permanents", "cards", "op"];
const K27_FIXED_TYPED_EFFECT_CREATURE_ENTRY_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K28_FIXED_TYPED_EFFECT_PUBLIC_BLOCK_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K29_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K30_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K31_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K32_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K33_SAGA_TREASURE_THRESHOLD_SACRIFICE_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K34_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "scope"];
const K35_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "player", "prefix_mechanic_ids", "resolution_ordinal", "schema_version"];
const K36_FIXED_AFFECTED_PLAYER_HAND_TO_TOP_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K37_FIXED_TYPED_EFFECT_PUBLIC_MULTI_EVENT_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K38_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K39_DISCARD_HANDS_THEN_DRAW_EXACT_KEYS: &[&str] = &["actor", "offset", "op", "players", "reduction", "schema_version"];
const K40_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const K41_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_CHOOSE_SUBTYPE_TAPS_FOR_ATTACK_RESULT_EXACT_KEYS: &[&str] = &["damage_template", "declaration", "op", "player", "schema_version", "subtype"];
const K43_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K44_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K45_ABILITY_TRIGGER_BUSHIDO_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPower {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: DamageSpecAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub op: String,
    pub power: i64,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnSpecPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangePermanentControlSpec {
    pub left: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseManaSpec {
    pub amount: String,
    pub op: String,
    pub player: String,
    pub production: String,
    pub retain_until: String,
    pub schema_version: i64,
    pub selection: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub player: String,
    pub reselect_attack_batch: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTargets {
    pub categories: Vec<String>,
    pub count: i64,
    pub source_exclusion: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecRuntime,
    pub semantic_key: String,
    pub source_span: CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTargets,
    pub timing_permissions: CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub entry_clash: i64,
    pub if_win: String,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbility {
    pub ability_id: String,
    pub activation_conditions: Vec<Value>,
    pub activation_limit: Option<Value>,
    pub builtin_semantic_key: String,
    pub choices: Vec<Value>,
    pub color_set_mana_output: Option<Value>,
    pub complex_symbols: Vec<Value>,
    pub cost_text: String,
    pub crew_threshold: Option<Value>,
    pub discard_source: bool,
    pub dynamic_mana_output: Option<Value>,
    pub effect_text: String,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub fixed_mana_outputs: Vec<Value>,
    pub generic_reduction_per_legendary_creature: i64,
    pub library_search_types: Vec<Value>,
    pub life_payment: i64,
    pub line_index: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Value,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: Value,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: ActivationCatalogPinnedV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantCastPermissionSpec {
    pub library_top_life_play_turn: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Value,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTemporaryDefenderPermissionV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedTemporaryDefenderPermissionV1SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTemporaryDefenderPermissionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTemporaryDefenderPermissionV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTemporaryDefenderPermissionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedTemporaryDefenderPermissionV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: Option<Value>,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Value,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecTargets {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedResolutionCharacteristicsV2Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedResolutionCharacteristicsV2SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedResolutionCharacteristicsV2SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedResolutionCharacteristicsV2SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedResolutionCharacteristicsV2SpecTargets,
    pub timing_permissions: FixedResolutionCharacteristicsV2SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedResolutionCharacteristicsV2SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: PrintedKeywordListV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: Value,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifier {
    pub add_ability_fragments: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1Spec {
    pub condition: ContinuousAbilityFixedQueryGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllSpec {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectCreatureEntryTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Value,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectCreatureEntryTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectCreatureEntryTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectCreatureEntryTriggerV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectCreatureEntryTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectCreatureEntryTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectCreatureEntryTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTypedEffectCreatureEntryTriggerV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedTypedEffectCreatureEntryTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectPublicBlockTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectPublicBlockTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTypedEffectPublicBlockTriggerV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedTypedEffectPublicBlockTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub ability_fragments: Vec<Value>,
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SagaTreasureThresholdSacrificeSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpecAmount {
    pub divisor: i64,
    pub kind: String,
    pub rounding: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: LoseLifeSpecAmount,
    pub op: String,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub ordinal: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Vec<String>,
    pub resolution_ordinal: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1SpecTargets {
    pub categories: Vec<String>,
    pub count: i64,
    pub player_relation: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedAffectedPlayerHandToTopV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedAffectedPlayerHandToTopV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedAffectedPlayerHandToTopV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedAffectedPlayerHandToTopV1SpecTargets,
    pub timing_permissions: FixedAffectedPlayerHandToTopV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedAffectedPlayerHandToTopV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicMultiEventTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Value,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicMultiEventTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicMultiEventTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicMultiEventTriggerV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicMultiEventTriggerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectPublicMultiEventTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectPublicMultiEventTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedTypedEffectPublicMultiEventTriggerV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedTypedEffectPublicMultiEventTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub controller: String,
    pub next_cast_copy: DelayedTriggerSpecNextCastCopy,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardHandsThenDrawSpec {
    pub actor: String,
    pub offset: i64,
    pub op: String,
    pub players: String,
    pub reduction: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfEntryCounterV1Spec {
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub optional: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: Value,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: AbilityActivatedManaFixedOutputV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseSubtypeTapsForAttackResultSpecDamageTemplate {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseSubtypeTapsForAttackResultSpec {
    pub damage_template: ChooseSubtypeTapsForAttackResultSpecDamageTemplate,
    pub declaration: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragment {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRestrictionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: Value,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: Value,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1SpecTrustClosure {
    pub blockers: Vec<Value>,
    pub evidence_fingerprint: String,
    pub fingerprint: String,
    pub profile: String,
    pub reachable: Vec<String>,
    pub registry_fingerprint: String,
    pub requested: Vec<String>,
    pub trusted: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: ActivatedManaRestrictedFixedOutputV1SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: ActivatedManaRestrictedFixedOutputV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: ActivatedManaRestrictedFixedOutputV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: ActivatedManaRestrictedFixedOutputV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ActivatedManaRestrictedFixedOutputV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBushidoV1SpecFragment {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBushidoV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerBushidoV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Unified Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2937Spec {
    CounterStackTarget(CounterStackTargetSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    PlaceCounters(PlaceCountersSpec),
    Damage(DamageSpec),
    SelfZoneMove(SelfZoneMoveSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurn(ModifyAllMatchingPermanentsUntilEndOfTurnSpec),
    Draw(DrawSpec),
    Destroy(DestroySpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ExchangePermanentControl(ExchangePermanentControlSpec),
    ChooseMana(ChooseManaSpec),
    ChooseOption(ChooseOptionSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2(CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2Spec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    GrantCastPermission(GrantCastPermissionSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    FixedTemporaryDefenderPermissionV1(FixedTemporaryDefenderPermissionV1Spec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    FixedResolutionCharacteristicsV2(FixedResolutionCharacteristicsV2Spec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    Search(SearchSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    ExileAll(ExileAllSpec),
    FixedTypedEffectCreatureEntryTriggerV1(FixedTypedEffectCreatureEntryTriggerV1Spec),
    FixedTypedEffectPublicBlockTriggerV1(FixedTypedEffectPublicBlockTriggerV1Spec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    Life(LifeSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    CreateToken(CreateTokenSpec),
    SagaTreasureThresholdSacrifice(SagaTreasureThresholdSacrificeSpec),
    LoseLife(LoseLifeSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    FixedAffectedPlayerHandToTopV1(FixedAffectedPlayerHandToTopV1Spec),
    FixedTypedEffectPublicMultiEventTriggerV1(FixedTypedEffectPublicMultiEventTriggerV1Spec),
    DelayedTrigger(DelayedTriggerSpec),
    DiscardHandsThenDraw(DiscardHandsThenDrawSpec),
    ReplacementZoneSelfEntryCounterV1(ReplacementZoneSelfEntryCounterV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ChooseSubtypeTapsForAttackResult(ChooseSubtypeTapsForAttackResultSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ActivatedManaRestrictedFixedOutputV1(ActivatedManaRestrictedFixedOutputV1Spec),
    AbilityTriggerBushidoV1(AbilityTriggerBushidoV1Spec),
}

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_counter_stack_target_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "counter_stack_target requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("counter_stack_target spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native("counter_stack_target spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("counter_stack_target") => {}
        _ => {
            return Err(LoweringError::native("counter_stack_target spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("counter_stack_target spec deserialize failed: {err}")))
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("modify_stats_until_end_of_turn spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("modify_stats_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("modify_stats_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_stats_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native("place_counters spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("place_counters") => {}
        _ => {
            return Err(LoweringError::native("place_counters spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("place_counters spec deserialize failed: {err}")))
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native("damage spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("damage") => {}
        _ => {
            return Err(LoweringError::native("damage spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage spec deserialize failed: {err}")))
}

pub fn parse_self_zone_move_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "self_zone_move requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("self_zone_move spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native("self_zone_move spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("self_zone_move") => {}
        _ => {
            return Err(LoweringError::native("self_zone_move spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("self_zone_move spec deserialize failed: {err}")))
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_all_matching_permanents_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("modify_all_matching_permanents_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("modify_all_matching_permanents_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_all_matching_permanents_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("draw spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("draw") => {}
        _ => {
            return Err(LoweringError::native("draw spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw spec deserialize failed: {err}")))
}

pub fn parse_destroy_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "destroy requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("destroy spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native("destroy spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("destroy") => {}
        _ => {
            return Err(LoweringError::native("destroy spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("destroy spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_effect requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_effect spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_effect spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("offer_optional_effect") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_effect spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_effect spec deserialize failed: {err}")))
}

pub fn parse_exchange_permanent_control_spec(schema_version: u16, node: &Value) -> LoweringResult<ExchangePermanentControlSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "exchange_permanent_control requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("exchange_permanent_control spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_EXCHANGE_PERMANENT_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native("exchange_permanent_control spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("exchange_permanent_control") => {}
        _ => {
            return Err(LoweringError::native("exchange_permanent_control spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("exchange_permanent_control spec deserialize failed: {err}")))
}

pub fn parse_choose_mana_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseManaSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_mana requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_mana spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_CHOOSE_MANA_EXACT_KEYS) {
        return Err(LoweringError::native("choose_mana spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_mana") => {}
        _ => {
            return Err(LoweringError::native("choose_mana spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_mana spec deserialize failed: {err}")))
}

pub fn parse_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_option requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_option spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native("choose_option spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_option") => {}
        _ => {
            return Err(LoweringError::native("choose_option spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_option spec deserialize failed: {err}")))
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_source_characteristics_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_source_characteristics_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("apply_source_characteristics_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_source_characteristics_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_schedule_fixed_object_action_spec(schema_version: u16, node: &Value) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "schedule_fixed_object_action requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("schedule_fixed_object_action spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_SCHEDULE_FIXED_OBJECT_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native("schedule_fixed_object_action spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("schedule_fixed_object_action") => {}
        _ => {
            return Err(LoweringError::native("schedule_fixed_object_action spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("schedule_fixed_object_action spec deserialize failed: {err}")))
}

pub fn parse_counter_target_spell_activated_ability_or_triggered_ability_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "counter-target-spell-activated-ability-or-triggered-ability-v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("counter-target-spell-activated-ability-or-triggered-ability-v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_COUNTER_TARGET_SPELL_ACTIVATED_ABILITY_OR_TRIGGERED_ABILITY_V2_EXACT_KEYS) {
        return Err(LoweringError::native("counter-target-spell-activated-ability-or-triggered-ability-v2 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("spell:front") => {}
        _ => {
            return Err(LoweringError::native("counter-target-spell-activated-ability-or-triggered-ability-v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("counter-target-spell-activated-ability-or-triggered-ability-v2 spec deserialize failed: {err}")))
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_cards_apnap spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native("choose_cards_apnap spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_cards_apnap") => {}
        _ => {
            return Err(LoweringError::native("choose_cards_apnap spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_cards_apnap spec deserialize failed: {err}")))
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activation.catalog.pinned.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("activation.catalog.pinned.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K17_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS) {
        return Err(LoweringError::native("activation.catalog.pinned.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("activation.catalog.pinned.v1") => {}
        _ => {
            return Err(LoweringError::native("activation.catalog.pinned.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("activation.catalog.pinned.v1 spec deserialize failed: {err}")))
}

pub fn parse_grant_cast_permission_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantCastPermissionSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "grant_cast_permission requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("grant_cast_permission spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_GRANT_CAST_PERMISSION_EXACT_KEYS) {
        return Err(LoweringError::native("grant_cast_permission spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("grant_cast_permission") => {}
        _ => {
            return Err(LoweringError::native("grant_cast_permission spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("grant_cast_permission spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("offer_optional_mana_payment") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_mana_payment spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_mana_payment spec deserialize failed: {err}")))
}

pub fn parse_fixed_temporary_defender_permission_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTemporaryDefenderPermissionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-temporary-defender-permission-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-temporary-defender-permission-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_FIXED_TEMPORARY_DEFENDER_PERMISSION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-temporary-defender-permission-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab2") => {}
        _ => {
            return Err(LoweringError::native("fixed-temporary-defender-permission-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-temporary-defender-permission-v1 spec deserialize failed: {err}")))
}

pub fn parse_creature_power_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "creature_power_damage requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("creature_power_damage spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native("creature_power_damage spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("creature_power_damage") => {}
        _ => {
            return Err(LoweringError::native("creature_power_damage spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("creature_power_damage spec deserialize failed: {err}")))
}

pub fn parse_fixed_resolution_characteristics_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedResolutionCharacteristicsV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-resolution-characteristics-v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-resolution-characteristics-v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_FIXED_RESOLUTION_CHARACTERISTICS_V2_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-resolution-characteristics-v2 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab1") => {}
        _ => {
            return Err(LoweringError::native("fixed-resolution-characteristics-v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-resolution-characteristics-v2 spec deserialize failed: {err}")))
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("static:front:n1") => {}
        _ => {
            return Err(LoweringError::native("printed-keyword-list-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("printed-keyword-list-v1 spec deserialize failed: {err}")))
}

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "search requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("search spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native("search spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("search") => {}
        _ => {
            return Err(LoweringError::native("search spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("search spec deserialize failed: {err}")))
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.ability.fixed-query-grant.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.ability.fixed-query-grant.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.ability.fixed-query-grant.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.ability.fixed-query-grant.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.ability.fixed-query-grant.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.ability.fixed-query-grant.v1 spec deserialize failed: {err}")))
}

pub fn parse_exile_all_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "exile_all requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("exile_all spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_EXILE_ALL_EXACT_KEYS) {
        return Err(LoweringError::native("exile_all spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("exile_all") => {}
        _ => {
            return Err(LoweringError::native("exile_all spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("exile_all spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_creature_entry_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectCreatureEntryTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-creature-entry-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-creature-entry-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_FIXED_TYPED_EFFECT_CREATURE_ENTRY_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-creature-entry-trigger-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("trigger:front:n1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-creature-entry-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-creature-entry-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_public_block_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectPublicBlockTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-public-block-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-public-block-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_FIXED_TYPED_EFFECT_PUBLIC_BLOCK_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-public-block-trigger-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("trigger:front:n1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-public-block-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-public-block-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_fixed_self_counter_keyword_action_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed_self_counter_keyword_action requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed_self_counter_keyword_action spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
        return Err(LoweringError::native("fixed_self_counter_keyword_action spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("fixed_self_counter_keyword_action") => {}
        _ => {
            return Err(LoweringError::native("fixed_self_counter_keyword_action spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed_self_counter_keyword_action spec deserialize failed: {err}")))
}

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "life requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("life spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native("life spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("life") => {}
        _ => {
            return Err(LoweringError::native("life spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("life spec deserialize failed: {err}")))
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "return_permanent_targets_to_owner_hand requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("return_permanent_targets_to_owner_hand spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native("return_permanent_targets_to_owner_hand spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("return_permanent_targets_to_owner_hand") => {}
        _ => {
            return Err(LoweringError::native("return_permanent_targets_to_owner_hand spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("return_permanent_targets_to_owner_hand spec deserialize failed: {err}")))
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "create_token requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("create_token spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native("create_token spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("create_token") => {}
        _ => {
            return Err(LoweringError::native("create_token spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token spec deserialize failed: {err}")))
}

pub fn parse_saga_treasure_threshold_sacrifice_spec(schema_version: u16, node: &Value) -> LoweringResult<SagaTreasureThresholdSacrificeSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "saga_treasure_threshold_sacrifice requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("saga_treasure_threshold_sacrifice spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_SAGA_TREASURE_THRESHOLD_SACRIFICE_EXACT_KEYS) {
        return Err(LoweringError::native("saga_treasure_threshold_sacrifice spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("saga_treasure_threshold_sacrifice") => {}
        _ => {
            return Err(LoweringError::native("saga_treasure_threshold_sacrifice spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("saga_treasure_threshold_sacrifice spec deserialize failed: {err}")))
}

pub fn parse_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "lose_life requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("lose_life spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native("lose_life spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("lose_life") => {}
        _ => {
            return Err(LoweringError::native("lose_life spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("lose_life spec deserialize failed: {err}")))
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native("apply_if_public_condition spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("apply_if_public_condition") => {}
        _ => {
            return Err(LoweringError::native("apply_if_public_condition spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_if_public_condition spec deserialize failed: {err}")))
}

pub fn parse_fixed_affected_player_hand_to_top_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedAffectedPlayerHandToTopV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-affected-player-hand-to-top-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-affected-player-hand-to-top-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_FIXED_AFFECTED_PLAYER_HAND_TO_TOP_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-affected-player-hand-to-top-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("trigger:front:n3") => {}
        _ => {
            return Err(LoweringError::native("fixed-affected-player-hand-to-top-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-affected-player-hand-to-top-v1 spec deserialize failed: {err}")))
}

pub fn parse_fixed_typed_effect_public_multi_event_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectPublicMultiEventTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-typed-effect-public-multi-event-trigger-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-typed-effect-public-multi-event-trigger-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_FIXED_TYPED_EFFECT_PUBLIC_MULTI_EVENT_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-typed-effect-public-multi-event-trigger-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("trigger:front:n1") => {}
        _ => {
            return Err(LoweringError::native("fixed-typed-effect-public-multi-event-trigger-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-typed-effect-public-multi-event-trigger-v1 spec deserialize failed: {err}")))
}

pub fn parse_delayed_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "delayed_trigger requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("delayed_trigger spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native("delayed_trigger spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("delayed_trigger") => {}
        _ => {
            return Err(LoweringError::native("delayed_trigger spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("delayed_trigger spec deserialize failed: {err}")))
}

pub fn parse_discard_hands_then_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DiscardHandsThenDrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "discard_hands_then_draw requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("discard_hands_then_draw spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_DISCARD_HANDS_THEN_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("discard_hands_then_draw spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("discard_hands_then_draw") => {}
        _ => {
            return Err(LoweringError::native("discard_hands_then_draw spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("discard_hands_then_draw spec deserialize failed: {err}")))
}

pub fn parse_replacement_zone_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.self-entry-counter.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.self-entry-counter.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.self-entry-counter.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("replacement.zone.self-entry-counter.v1") => {}
        _ => {
            return Err(LoweringError::native("replacement.zone.self-entry-counter.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("replacement.zone.self-entry-counter.v1 spec deserialize failed: {err}")))
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.activated.mana.fixed-output.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.activated.mana.fixed-output.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.activated.mana.fixed-output.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.activated.mana.fixed-output.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.activated.mana.fixed-output.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.activated.mana.fixed-output.v1 spec deserialize failed: {err}")))
}

pub fn parse_choose_subtype_taps_for_attack_result_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseSubtypeTapsForAttackResultSpec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_subtype_taps_for_attack_result requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_subtype_taps_for_attack_result spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_CHOOSE_SUBTYPE_TAPS_FOR_ATTACK_RESULT_EXACT_KEYS) {
        return Err(LoweringError::native("choose_subtype_taps_for_attack_result spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_subtype_taps_for_attack_result") => {}
        _ => {
            return Err(LoweringError::native("choose_subtype_taps_for_attack_result spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_subtype_taps_for_attack_result spec deserialize failed: {err}")))
}

pub fn parse_ability_static_declaration_restriction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.declaration-restriction.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.declaration-restriction.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.declaration-restriction.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.static.declaration-restriction.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.declaration-restriction.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.declaration-restriction.v1 spec deserialize failed: {err}")))
}

pub fn parse_activated_mana_restricted_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activated-mana-restricted-fixed-output-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("activated-mana-restricted-fixed-output-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("activated-mana-restricted-fixed-output-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab1") => {}
        _ => {
            return Err(LoweringError::native("activated-mana-restricted-fixed-output-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("activated-mana-restricted-fixed-output-v1 spec deserialize failed: {err}")))
}

pub fn parse_ability_trigger_bushido_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityTriggerBushidoV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.trigger.bushido.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.trigger.bushido.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_ABILITY_TRIGGER_BUSHIDO_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.trigger.bushido.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.trigger.bushido.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.trigger.bushido.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.trigger.bushido.v1 spec deserialize failed: {err}")))
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_37(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2937Spec>> {
    if schema_version < MIN_W8_BULK_2_9_37_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_37 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_37_SCHEMA_VERSION,
            schema_version
        )));
    }
    match key {
        "counter_stack_target" => Ok(Some(W8Bulk2937Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, node)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2937Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?))),
        "place_counters" => Ok(Some(W8Bulk2937Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?))),
        "damage" => Ok(Some(W8Bulk2937Spec::Damage(parse_damage_spec(schema_version, node)?))),
        "self_zone_move" => Ok(Some(W8Bulk2937Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, node)?))),
        "modify_all_matching_permanents_until_end_of_turn" => Ok(Some(W8Bulk2937Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version, node)?))),
        "draw" => Ok(Some(W8Bulk2937Spec::Draw(parse_draw_spec(schema_version, node)?))),
        "destroy" => Ok(Some(W8Bulk2937Spec::Destroy(parse_destroy_spec(schema_version, node)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2937Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?))),
        "exchange_permanent_control" => Ok(Some(W8Bulk2937Spec::ExchangePermanentControl(parse_exchange_permanent_control_spec(schema_version, node)?))),
        "choose_mana" => Ok(Some(W8Bulk2937Spec::ChooseMana(parse_choose_mana_spec(schema_version, node)?))),
        "choose_option" => Ok(Some(W8Bulk2937Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2937Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?))),
        "schedule_fixed_object_action" => Ok(Some(W8Bulk2937Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, node)?))),
        "counter-target-spell-activated-ability-or-triggered-ability-v2" => Ok(Some(W8Bulk2937Spec::CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2(parse_counter_target_spell_activated_ability_or_triggered_ability_v2_spec(schema_version, node)?))),
        "choose_cards_apnap" => Ok(Some(W8Bulk2937Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, node)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2937Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, node)?))),
        "grant_cast_permission" => Ok(Some(W8Bulk2937Spec::GrantCastPermission(parse_grant_cast_permission_spec(schema_version, node)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2937Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?))),
        "fixed-temporary-defender-permission-v1" => Ok(Some(W8Bulk2937Spec::FixedTemporaryDefenderPermissionV1(parse_fixed_temporary_defender_permission_v1_spec(schema_version, node)?))),
        "creature_power_damage" => Ok(Some(W8Bulk2937Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, node)?))),
        "fixed-resolution-characteristics-v2" => Ok(Some(W8Bulk2937Spec::FixedResolutionCharacteristicsV2(parse_fixed_resolution_characteristics_v2_spec(schema_version, node)?))),
        "printed-keyword-list-v1" => Ok(Some(W8Bulk2937Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?))),
        "search" => Ok(Some(W8Bulk2937Spec::Search(parse_search_spec(schema_version, node)?))),
        "continuous.ability.fixed-query-grant.v1" => Ok(Some(W8Bulk2937Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, node)?))),
        "exile_all" => Ok(Some(W8Bulk2937Spec::ExileAll(parse_exile_all_spec(schema_version, node)?))),
        "fixed-typed-effect-creature-entry-trigger-v1" => Ok(Some(W8Bulk2937Spec::FixedTypedEffectCreatureEntryTriggerV1(parse_fixed_typed_effect_creature_entry_trigger_v1_spec(schema_version, node)?))),
        "fixed-typed-effect-public-block-trigger-v1" => Ok(Some(W8Bulk2937Spec::FixedTypedEffectPublicBlockTriggerV1(parse_fixed_typed_effect_public_block_trigger_v1_spec(schema_version, node)?))),
        "fixed_self_counter_keyword_action" => Ok(Some(W8Bulk2937Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, node)?))),
        "life" => Ok(Some(W8Bulk2937Spec::Life(parse_life_spec(schema_version, node)?))),
        "return_permanent_targets_to_owner_hand" => Ok(Some(W8Bulk2937Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, node)?))),
        "create_token" => Ok(Some(W8Bulk2937Spec::CreateToken(parse_create_token_spec(schema_version, node)?))),
        "saga_treasure_threshold_sacrifice" => Ok(Some(W8Bulk2937Spec::SagaTreasureThresholdSacrifice(parse_saga_treasure_threshold_sacrifice_spec(schema_version, node)?))),
        "lose_life" => Ok(Some(W8Bulk2937Spec::LoseLife(parse_lose_life_spec(schema_version, node)?))),
        "apply_if_public_condition" => Ok(Some(W8Bulk2937Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?))),
        "fixed-affected-player-hand-to-top-v1" => Ok(Some(W8Bulk2937Spec::FixedAffectedPlayerHandToTopV1(parse_fixed_affected_player_hand_to_top_v1_spec(schema_version, node)?))),
        "fixed-typed-effect-public-multi-event-trigger-v1" => Ok(Some(W8Bulk2937Spec::FixedTypedEffectPublicMultiEventTriggerV1(parse_fixed_typed_effect_public_multi_event_trigger_v1_spec(schema_version, node)?))),
        "delayed_trigger" => Ok(Some(W8Bulk2937Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, node)?))),
        "discard_hands_then_draw" => Ok(Some(W8Bulk2937Spec::DiscardHandsThenDraw(parse_discard_hands_then_draw_spec(schema_version, node)?))),
        "replacement.zone.self-entry-counter.v1" => Ok(Some(W8Bulk2937Spec::ReplacementZoneSelfEntryCounterV1(parse_replacement_zone_self_entry_counter_v1_spec(schema_version, node)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2937Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?))),
        "choose_subtype_taps_for_attack_result" => Ok(Some(W8Bulk2937Spec::ChooseSubtypeTapsForAttackResult(parse_choose_subtype_taps_for_attack_result_spec(schema_version, node)?))),
        "ability.static.declaration-restriction.v1" => Ok(Some(W8Bulk2937Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, node)?))),
        "activated-mana-restricted-fixed-output-v1" => Ok(Some(W8Bulk2937Spec::ActivatedManaRestrictedFixedOutputV1(parse_activated_mana_restricted_fixed_output_v1_spec(schema_version, node)?))),
        "ability.trigger.bushido.v1" => Ok(Some(W8Bulk2937Spec::AbilityTriggerBushidoV1(parse_ability_trigger_bushido_v1_spec(schema_version, node)?))),
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}");
        let s01 = parse_counter_stack_target_spec(6, &n01).expect("counter_stack_target");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "counter_stack_target", &n01).expect("dispatch"), Some(W8Bulk2937Spec::CounterStackTarget(ref d)) if d == &s01));
        let n02 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"event_object_characteristic\", \"schema_version\": 1}, \"toughness\": 0}");
        let s02 = parse_modify_stats_until_end_of_turn_spec(6, &n02).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "modify_stats_until_end_of_turn", &n02).expect("dispatch"), Some(W8Bulk2937Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s02));
        let n03 = sample_payload("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s03 = parse_place_counters_spec(6, &n03).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "place_counters", &n03).expect("dispatch"), Some(W8Bulk2937Spec::PlaceCounters(ref d)) if d == &s03));
        let n04 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s04 = parse_damage_spec(6, &n04).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "damage", &n04).expect("dispatch"), Some(W8Bulk2937Spec::Damage(ref d)) if d == &s04));
        let n05 = sample_payload("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}");
        let s05 = parse_self_zone_move_spec(6, &n05).expect("self_zone_move");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "self_zone_move", &n05).expect("dispatch"), Some(W8Bulk2937Spec::SelfZoneMove(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": 1, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 1}");
        let s06 = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &n06).expect("modify_all_matching_permanents_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "modify_all_matching_permanents_until_end_of_turn", &n06).expect("dispatch"), Some(W8Bulk2937Spec::ModifyAllMatchingPermanentsUntilEndOfTurn(ref d)) if d == &s06));
        let n07 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s07 = parse_draw_spec(6, &n07).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "draw", &n07).expect("dispatch"), Some(W8Bulk2937Spec::Draw(ref d)) if d == &s07));
        let n08 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s08 = parse_destroy_spec(6, &n08).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "destroy", &n08).expect("dispatch"), Some(W8Bulk2937Spec::Destroy(ref d)) if d == &s08));
        let n09 = sample_payload("{\"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s09 = parse_offer_optional_effect_spec(6, &n09).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "offer_optional_effect", &n09).expect("dispatch"), Some(W8Bulk2937Spec::OfferOptionalEffect(ref d)) if d == &s09));
        let n10 = sample_payload("{\"left\": \"$source.zone_object\", \"op\": \"exchange_permanent_control\", \"right\": \"$target.0\", \"schema_version\": 1, \"scope\": \"source_and_nonland\"}");
        let s10 = parse_exchange_permanent_control_spec(6, &n10).expect("exchange_permanent_control");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "exchange_permanent_control", &n10).expect("dispatch"), Some(W8Bulk2937Spec::ExchangePermanentControl(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"amount\": \"$context.amount\", \"op\": \"choose_mana\", \"player\": \"$controller\", \"production\": \"combat_damage\", \"retain_until\": \"end_of_turn\", \"schema_version\": 7, \"selection\": \"one_color\", \"source\": \"$source\"}");
        let s11 = parse_choose_mana_spec(6, &n11).expect("choose_mana");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "choose_mana", &n11).expect("dispatch"), Some(W8Bulk2937Spec::ChooseMana(ref d)) if d == &s11));
        let n12 = sample_payload("{\"op\": \"choose_option\", \"player\": \"$controller\", \"reselect_attack_batch\": true}");
        let s12 = parse_choose_option_spec(6, &n12).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "choose_option", &n12).expect("dispatch"), Some(W8Bulk2937Spec::ChooseOption(ref d)) if d == &s12));
        let n13 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_basic_land_types\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_basic_land_types\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s13 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n13).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "apply_source_characteristics_until_end_of_turn", &n13).expect("dispatch"), Some(W8Bulk2937Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s13));
        let n14 = sample_payload("{\"action\": \"destroy\", \"object\": \"$event.block_counterpart\", \"op\": \"schedule_fixed_object_action\", \"schema_version\": 1, \"timing\": \"end_of_combat\"}");
        let s14 = parse_schedule_fixed_object_action_spec(6, &n14).expect("schedule_fixed_object_action");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "schedule_fixed_object_action", &n14).expect("dispatch"), Some(W8Bulk2937Spec::ScheduleFixedObjectAction(ref d)) if d == &s14));
        let n15 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"stack.counter.effect\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Voidslime\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"counter\", \"cr-115-targets\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"2e1dad481fd357cb35120be90bf19241ddc3eaccf183805ac59ebb10e0b78f71\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"7eedf2da1628505e6e74c4ec89560e2bd760cae96717b0e64341ede804888d11\", \"source_oracle_hash\": \"03579db96faef68d4759f1170d77b07f4c7551d3c15b6d3acc1b0afd32f6c498\", \"source_rulings_hash\": \"fab8bff15b749590a696965e2efac60f39e95db65c261417931fa876a64a27b2\", \"source_span\": {\"end\": 98, \"line\": 1, \"start\": 0}, \"template_id\": \"counter-target-spell-activated-ability-or-triggered-ability-v2\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:counter-target-spell-activated-ability-or-triggered-ability-v2\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4851768-e210-4aaf-935e-715942e198f9:spell:front\", \"source_span\": {\"end\": 98, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"categories\": [\"spell\", \"ability\"], \"count\": 1, \"source_exclusion\": true, \"zones\": [\"stack\"]}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"2e1dad481fd357cb35120be90bf19241ddc3eaccf183805ac59ebb10e0b78f71\", \"profile\": \"commander_review\", \"reachable\": [\"stack.counter.effect\", \"stack.counter.prohibition.intrinsic\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"stack.counter.effect\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s15 = parse_counter_target_spell_activated_ability_or_triggered_ability_v2_spec(6, &n15).expect("counter-target-spell-activated-ability-or-triggered-ability-v2");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "counter-target-spell-activated-ability-or-triggered-ability-v2", &n15).expect("dispatch"), Some(W8Bulk2937Spec::CounterTargetSpellActivatedAbilityOrTriggeredAbilityV2(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"entry_clash\": 1, \"if_win\": \"source_counter\", \"op\": \"choose_cards_apnap\", \"player\": \"$controller\"}");
        let s16 = parse_choose_cards_apnap_spec(6, &n16).expect("choose_cards_apnap");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "choose_cards_apnap", &n16).expect("dispatch"), Some(W8Bulk2937Spec::ChooseCardsApnap(ref d)) if d == &s16));
        let n17 = sample_payload("{\"ability\": {\"ability_id\": \"ab3\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{0}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 2, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {0} ({0}: Attach to target creature you control. Equip only as a sorcery.)\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s17 = parse_activation_catalog_pinned_v1_spec(6, &n17).expect("activation.catalog.pinned.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "activation.catalog.pinned.v1", &n17).expect("dispatch"), Some(W8Bulk2937Spec::ActivationCatalogPinnedV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"library_top_life_play_turn\": 1, \"op\": \"grant_cast_permission\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s18 = parse_grant_cast_permission_spec(6, &n18).expect("grant_cast_permission");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "grant_cast_permission", &n18).expect("dispatch"), Some(W8Bulk2937Spec::GrantCastPermission(ref d)) if d == &s18));
        let n19 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}");
        let s19 = parse_offer_optional_mana_payment_spec(6, &n19).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "offer_optional_mana_payment", &n19).expect("dispatch"), Some(W8Bulk2937Spec::OfferOptionalManaPayment(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability_id\": \"ability:ab2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 1}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{W}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"permission\": \"ignore_defender\", \"power\": 0, \"schema_version\": 3, \"toughness\": 0}], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Mirror Wall \u{2014} {W}: This creature can attack this turn as though it didn't have defender.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"fixed-temporary-defender-permission\", \"cr-611-continuous-effects\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c4ab446a-97e4-46a5-89a8-180a0bf3447c:ability:ab2\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{W}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"This creature can attack this turn as though it didn't have defender.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 1}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{W}: This creature can attack this turn as though it didn't have defender.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a89cf2ed825b4e6088ccf8bcf186cb0463e2fd2d1539f74bb85f0f6393cf94cf\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"e0bc6e2d8aee93a7d5be239dba26697277aac2148d593bb6a2b949ce4a18fe1d\", \"source_oracle_hash\": \"909608b62ed58620da5c434e22f6ce22cb65e7e85c1af9ecac3c7cf1e4d8fe7b\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 113, \"line\": 2, \"start\": 39}, \"template_id\": \"fixed-temporary-defender-permission-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-temporary-defender-permission-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4ab446a-97e4-46a5-89a8-180a0bf3447c:ability:ab2\", \"source_span\": {\"end\": 113, \"line\": 2, \"start\": 39}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a89cf2ed825b4e6088ccf8bcf186cb0463e2fd2d1539f74bb85f0f6393cf94cf\", \"profile\": \"commander_review\", \"reachable\": [\"combat.attack.defender\", \"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"state_query.permanent.public_state_predicate\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.attack.defender_permission\", \"combat.attack.defender_permission.temporary\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s20 = parse_fixed_temporary_defender_permission_v1_spec(6, &n20).expect("fixed-temporary-defender-permission-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-temporary-defender-permission-v1", &n20).expect("dispatch"), Some(W8Bulk2937Spec::FixedTemporaryDefenderPermissionV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"kind\": \"bite\", \"op\": \"creature_power_damage\", \"source\": \"$target.0\", \"source_lki\": null, \"target\": \"$target.1\", \"target_must_be_creature\": true}");
        let s21 = parse_creature_power_damage_spec(6, &n21).expect("creature_power_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "creature_power_damage", &n21).expect("dispatch"), Some(W8Bulk2937Spec::CreaturePowerDamage(ref d)) if d == &s21));
        let n22 = sample_payload("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{1}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 7, \"base_toughness\": 7, \"card_types\": null, \"colors\": null, \"creature_subtypes\": null, \"keywords\": [], \"remove_all_abilities\": false, \"retain_creature_subtypes\": false, \"retain_types\": false, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Gigantomancer \u{2014} {1}: Target creature you control has base power and toughness 7/7 until end of turn.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"cr-611-continuous-effects\", \"fixed-source-characteristics-until-end-of-turn\", \"cr-115-targets\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c4b5567a-f195-4638-94b5-0b933dba1850:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Target creature you control has base power and toughness 7/7 until end of turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}: Target creature you control has base power and toughness 7/7 until end of turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"7cc1107bbc73e09f2f9b726ed07107f94ae92eb81b7d19b60f641e2087f600cf\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"93e68d89e48398b48d1072591a4106bc35d42908e7a714bdf28c99c134d28ea5\", \"source_oracle_hash\": \"9024215e923dda3657fe63ad42ea1a9abb3ca1aea1605bd5845dcda44740b6f6\", \"source_rulings_hash\": \"5655b16b3da740cae66242412988fcd23a447f23b9db5841435d2101adb44d1e\", \"source_span\": {\"end\": 84, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-resolution-characteristics-v2\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-resolution-characteristics-v2\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4b5567a-f195-4638-94b5-0b933dba1850:ability:ab1\", \"source_span\": {\"end\": 84, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"7cc1107bbc73e09f2f9b726ed07107f94ae92eb81b7d19b60f641e2087f600cf\", \"profile\": \"commander_review\", \"reachable\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s22 = parse_fixed_resolution_characteristics_v2_spec(6, &n22).expect("fixed-resolution-characteristics-v2");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-resolution-characteristics-v2", &n22).expect("dispatch"), Some(W8Bulk2937Spec::FixedResolutionCharacteristicsV2(ref d)) if d == &s22));
        let n23 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Terror of Towashi \u{2014} Deathtouch\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"deathtouch\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"efefb1fc594d86d98ae81a3a08a1f50eb25fe44f658783728f568b581d49312f\", \"source_oracle_hash\": \"8439664760a3f2ee04b97c3fd62a5aee5cc554c2caff0f57cc73c94cde29fa4b\", \"source_rulings_hash\": \"0f95bcc51717007214086b2d08a562aad075b9d613d89371200f46df1dffd094\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4b6dd8f-cdef-413a-a820-ec47e168b3bd:static:front:n1\", \"source_span\": {\"end\": 10, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f58449f5b40e1d0d3c0adfd94a4e27abcb4a92e0f0a0c8d2ba7e7488fc92b61d\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.participation.strike_steps\", \"damage.amount.positive\", \"damage.result.deathtouch\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.deathtouch\", \"damage.result.deathtouch\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s23 = parse_printed_keyword_list_v1_spec(6, &n23).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "printed-keyword-list-v1", &n23).expect("dispatch"), Some(W8Bulk2937Spec::PrintedKeywordListV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": true, \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s24 = parse_search_spec(6, &n24).expect("search");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "search", &n24).expect("dispatch"), Some(W8Bulk2937Spec::Search(ref d)) if d == &s24));
        let n25 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"sliver\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-grant.v1\", \"modifier\": {\"add_ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"damage.received\", \"label\": \"Whenever this creature is dealt damage, it deals that much damage to target player or planeswalker.\", \"schema_version\": 1, \"semantic_key\": \"c4d2c804-1448-4639-b41b-0a86bac083b9:trigger:front:n1:granted\"}}]}, \"schema_version\": 1}");
        let s25 = parse_continuous_ability_fixed_query_grant_v1_spec(6, &n25).expect("continuous.ability.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "continuous.ability.fixed-query-grant.v1", &n25).expect("dispatch"), Some(W8Bulk2937Spec::ContinuousAbilityFixedQueryGrantV1(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"airbend_selected_permanents\": 2, \"cards\": \"$targets\", \"op\": \"exile_all\"}");
        let s26 = parse_exile_all_spec(6, &n26).expect("exile_all");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "exile_all", &n26).expect("dispatch"), Some(W8Bulk2937Spec::ExileAll(ref d)) if d == &s26));
        let n27 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"effect.choice.optional_fixed\", \"life.change.effect\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"effects\": [{\"delta\": 1, \"op\": \"life\", \"player\": \"$controller\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Suture Priest \u{2014} Whenever another creature you control enters, you may gain 1 life.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-zone-change\", \"fixed-optional-effect-choice\", \"cr-119-life\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"card\", \"op\": \"ne\", \"value\": \"$source.ref\"}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0e31a86edab93958c091e906c9c8f5d6f02eb244f560da615454a5c4e105cb38\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"5ee7e180a3b39ee2cfb6f05b0152a6123976856b7d72dd5618e135f6572b82a5\", \"source_oracle_hash\": \"d2c1fe290a50b8c802318edbcd1cab34d7984978832b6e6646356b822ef53ffc\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 66, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-creature-entry-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-creature-entry-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4d36522-3ace-4bfb-bf2d-1a366f458698:trigger:front:n1\", \"source_span\": {\"end\": 66, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"creature.enter\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"card\", \"op\": \"ne\", \"value\": \"$source.ref\"}]}, \"effect_nodes\": [0], \"event\": \"creature.enter\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0e31a86edab93958c091e906c9c8f5d6f02eb244f560da615454a5c4e105cb38\", \"profile\": \"commander_review\", \"reachable\": [\"effect.choice.optional_fixed\", \"life.change.effect\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"effect.choice.optional_fixed\", \"life.change.effect\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s27 = parse_fixed_typed_effect_creature_entry_trigger_v1_spec(6, &n27).expect("fixed-typed-effect-creature-entry-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-typed-effect-creature-entry-trigger-v1", &n27).expect("dispatch"), Some(W8Bulk2937Spec::FixedTypedEffectCreatureEntryTriggerV1(ref d)) if d == &s27));
        let n28 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"damage.amount.positive\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"resolution.event_player.fixed_damage\", \"resolution.event_player.fixed_result\", \"resolution.target_controller_information\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Battle Strain \u{2014} Whenever a creature blocks, this enchantment deals 1 damage to that creature's controller.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-public-action\", \"cr-120-damage\", \"fixed-event-player-result\", \"fixed-event-player-damage\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"9d864b1444ce34dc803b28788a72928bec592eb575726d82cdf9140682a9cd8d\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"97988184937b0664f48636fdd0e071352ec634f01f0868bd0a0e8c1b4fb8bf4f\", \"source_oracle_hash\": \"a0a737c422d2ca5ba37ce9bea1012ce0279d9f4bb65fdfa2da80aed72009109b\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 90, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-public-block-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-public-block-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c4d49ecc-8650-4e91-9a39-a4a25213a5f7:trigger:front:n1\", \"source_span\": {\"end\": 90, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"creature.blocks\"}, \"triggers\": [{\"condition\": null, \"effect_nodes\": [0], \"event\": \"creature.blocks\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"9d864b1444ce34dc803b28788a72928bec592eb575726d82cdf9140682a9cd8d\", \"profile\": \"commander_review\", \"reachable\": [\"damage.amount.positive\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"resolution.event_player.fixed_damage\", \"resolution.event_player.fixed_result\", \"resolution.target_controller_information\", \"target.revalidate_resolution\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"damage.amount.positive\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"resolution.event_player.fixed_damage\", \"resolution.event_player.fixed_result\", \"resolution.target_controller_information\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s28 = parse_fixed_typed_effect_public_block_trigger_v1_spec(6, &n28).expect("fixed-typed-effect-public-block-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-typed-effect-public-block-trigger-v1", &n28).expect("dispatch"), Some(W8Bulk2937Spec::FixedTypedEffectPublicBlockTriggerV1(ref d)) if d == &s28));
        let n29 = sample_payload("{\"action\": \"fading\", \"amount\": 1, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}");
        let s29 = parse_fixed_self_counter_keyword_action_spec(6, &n29).expect("fixed_self_counter_keyword_action");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed_self_counter_keyword_action", &n29).expect("dispatch"), Some(W8Bulk2937Spec::FixedSelfCounterKeywordAction(ref d)) if d == &s29));
        let n30 = sample_payload("{\"delta\": 3, \"op\": \"life\", \"player\": \"$controller\"}");
        let s30 = parse_life_spec(6, &n30).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "life", &n30).expect("dispatch"), Some(W8Bulk2937Spec::Life(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"return_permanent_targets_to_owner_hand\"}");
        let s31 = parse_return_permanent_targets_to_owner_hand_spec(6, &n31).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "return_permanent_targets_to_owner_hand", &n31).expect("dispatch"), Some(W8Bulk2937Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s31));
        let n32 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n2:granted:token:1\", \"event\": \"creature.dies.self\", \"label\": \"When this token dies, you gain 1 life.\", \"schema_version\": 1, \"semantic_key\": \"c4fe854e-8783-492e-bb2e-9f242ada8a5b:trigger:front:n2:granted:token:1\"}}], \"colors\": [\"B\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Pest\"}, \"controller\": \"$controller\", \"name\": \"Pest Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s32 = parse_create_token_spec(6, &n32).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "create_token", &n32).expect("dispatch"), Some(W8Bulk2937Spec::CreateToken(ref d)) if d == &s32));
        let n33 = sample_payload("{\"op\": \"saga_treasure_threshold_sacrifice\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s33 = parse_saga_treasure_threshold_sacrifice_spec(6, &n33).expect("saga_treasure_threshold_sacrifice");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "saga_treasure_threshold_sacrifice", &n33).expect("dispatch"), Some(W8Bulk2937Spec::SagaTreasureThresholdSacrifice(ref d)) if d == &s33));
        let n34 = sample_payload("{\"amount\": {\"divisor\": 2, \"kind\": \"half_quantity\", \"rounding\": \"down\", \"schema_version\": 1}, \"op\": \"lose_life\", \"scope\": \"all_active_players\"}");
        let s34 = parse_lose_life_spec(6, &n34).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "lose_life", &n34).expect("dispatch"), Some(W8Bulk2937Spec::LoseLife(ref d)) if d == &s34));
        let n35 = sample_payload("{\"condition\": {\"kind\": \"ability_resolution_ordinal\", \"ordinal\": 2, \"schema_version\": 1}, \"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": [\"cr-119-life\"], \"resolution_ordinal\": null, \"schema_version\": 20}");
        let s35 = parse_apply_if_public_condition_spec(6, &n35).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "apply_if_public_condition", &n35).expect("dispatch"), Some(W8Bulk2937Spec::ApplyIfPublicCondition(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"ability_id\": \"trigger:front:n3\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"library.order.affected_player_hand_to_top\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\"], \"choices\": [{\"effect_index\": 0, \"operation\": \"choose_cards_apnap\"}], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"actor\": \"$controller\", \"count\": 2, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$target.0\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose cards from your hand to put on top of your library, top card first.\", \"target\": \"$target.0\", \"then\": \"library_top\", \"zone\": \"hand\"}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Phyrexian Chimney Imp \u{2014} When Phyrexian Chimney Imp dies, target opponent puts two cards from their hand on top of their library in any order.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"trigger-event-normalized-zone-change\", \"fixed-affected-player-hand-to-top\", \"cr-402-hand\", \"cr-115-targets\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"e23bf8e4c026d6fbe3f7a7bb8d0e30822ef1fb81f781b2cbcec1efbe20f4e786\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"f76b737b86a0f03c462880030a556039227277aad256dd4ad0464a6cdc762612\", \"source_oracle_hash\": \"c250942a449536bfb8fde88ad4732a885c584cc5bf555d036670496923b20bc4\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 171, \"line\": 3, \"start\": 54}, \"template_id\": \"fixed-affected-player-hand-to-top-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-affected-player-hand-to-top-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c518f551-112c-4504-a905-e6cb42423638:trigger:front:n3\", \"source_span\": {\"end\": 171, \"line\": 3, \"start\": 54}, \"static_effects\": [], \"targets\": {\"categories\": [\"player\"], \"count\": 1, \"player_relation\": \"opponent\", \"zones\": [\"player\"]}, \"timing_permissions\": {\"event\": \"creature.dies.self\"}, \"triggers\": [{\"condition\": null, \"effect_nodes\": [0], \"event\": \"creature.dies.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"e23bf8e4c026d6fbe3f7a7bb8d0e30822ef1fb81f781b2cbcec1efbe20f4e786\", \"profile\": \"commander_review\", \"reachable\": [\"library.order.affected_player_hand_to_top\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"library.order.affected_player_hand_to_top\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s36 = parse_fixed_affected_player_hand_to_top_v1_spec(6, &n36).expect("fixed-affected-player-hand-to-top-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-affected-player-hand-to-top-v1", &n36).expect("dispatch"), Some(W8Bulk2937Spec::FixedAffectedPlayerHandToTopV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"damage.result.lifelink\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_zone_change\", \"trigger.event.room_unlock\", \"trigger.placement.apnap\", \"trigger.subscription.fixed_multi_event\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0]}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [\"Lifelink\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Cult Healer \u{2014} Eerie \u{2014} Whenever an enchantment you control enters and whenever you fully unlock a Room, this creature gains lifelink until end of turn.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"fixed_multi_event_subscription\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-zone-change\", \"cr-611-continuous-effects\", \"fixed-source-characteristics-until-end-of-turn\", \"lifelink\"], \"destination\": null, \"event_condition\": {\"event_subscriptions\": [{\"condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"types\", \"op\": \"contains_any\", \"value\": [\"enchantment\"]}]}, \"event\": \"permanent.enter\"}, {\"condition\": {\"field\": \"actor\", \"op\": \"eq\", \"value\": \"$source.controller\"}, \"event\": \"room.fully_unlocked\"}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"7a4340447b80dc5e0ed3a0e810eb38f019fae6b0e8f80c7ddc3d3f6569365330\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"9ec70cdd717c1514794b6f2d84223affaa8e00518ace2685f7507ce798583773\", \"source_oracle_hash\": \"f23a354ddabe5d314503a1b3d11b7fb20ef5c98c872474e5b2a1322ef21a993e\", \"source_rulings_hash\": \"428d5e891d1dec3162e55630c0ed1e7ed0d30d72df32b9d1bec77fac9c20f90b\", \"source_span\": {\"end\": 136, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-public-multi-event-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-public-multi-event-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c51da69b-7fd7-43a3-be29-c44fc0c36130:trigger:front:n1\", \"source_span\": {\"end\": 136, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"permanent.enter\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"types\", \"op\": \"contains_any\", \"value\": [\"enchantment\"]}]}, \"effect_nodes\": [0], \"event\": \"permanent.enter\"}, {\"condition\": {\"field\": \"actor\", \"op\": \"eq\", \"value\": \"$source.controller\"}, \"effect_nodes\": [0], \"event\": \"room.fully_unlocked\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"7a4340447b80dc5e0ed3a0e810eb38f019fae6b0e8f80c7ddc3d3f6569365330\", \"profile\": \"commander_review\", \"reachable\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"damage.amount.positive\", \"damage.result.lifelink\", \"permanent.shared_type_doors.lifecycle\", \"state_query.permanent.public_state_predicate\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.event.normalized_zone_change\", \"trigger.event.room_unlock\", \"trigger.placement.apnap\", \"trigger.subscription.fixed_multi_event\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"continuous.resolution.fixed_source_characteristics_until_end_of_turn\", \"damage.result.lifelink\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_zone_change\", \"trigger.event.room_unlock\", \"trigger.placement.apnap\", \"trigger.subscription.fixed_multi_event\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s37 = parse_fixed_typed_effect_public_multi_event_trigger_v1_spec(6, &n37).expect("fixed-typed-effect-public-multi-event-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "fixed-typed-effect-public-multi-event-trigger-v1", &n37).expect("dispatch"), Some(W8Bulk2937Spec::FixedTypedEffectPublicMultiEventTriggerV1(ref d)) if d == &s37));
        let n38 = sample_payload("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": null, \"schema_version\": 1, \"scope\": \"instant_or_sorcery\"}, \"op\": \"delayed_trigger\"}");
        let s38 = parse_delayed_trigger_spec(6, &n38).expect("delayed_trigger");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "delayed_trigger", &n38).expect("dispatch"), Some(W8Bulk2937Spec::DelayedTrigger(ref d)) if d == &s38));
        let n39 = sample_payload("{\"actor\": \"$controller\", \"offset\": -1, \"op\": \"discard_hands_then_draw\", \"players\": \"all\", \"reduction\": \"own\", \"schema_version\": 2}");
        let s39 = parse_discard_hands_then_draw_spec(6, &n39).expect("discard_hands_then_draw");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "discard_hands_then_draw", &n39).expect("dispatch"), Some(W8Bulk2937Spec::DiscardHandsThenDraw(ref d)) if d == &s39));
        let n40 = sample_payload("{\"amount\": 2, \"counter_name\": \"charge\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.self-entry-counter.v1\", \"optional\": false, \"rule_id\": \"614.1c\", \"schema_version\": 1}");
        let s40 = parse_replacement_zone_self_entry_counter_v1_spec(6, &n40).expect("replacement.zone.self-entry-counter.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "replacement.zone.self-entry-counter.v1", &n40).expect("dispatch"), Some(W8Bulk2937Spec::ReplacementZoneSelfEntryCounterV1(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {U}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}], \"oracle_line\": \"{T}: Add {U}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s41 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n41).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "ability.activated.mana.fixed-output.v1", &n41).expect("dispatch"), Some(W8Bulk2937Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s41));
        let n42 = sample_payload("{\"damage_template\": {\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$context.defender\"}, \"declaration\": \"$context.attack_transition\", \"op\": \"choose_subtype_taps_for_attack_result\", \"player\": \"$controller\", \"schema_version\": 1, \"subtype\": \"myr\"}");
        let s42 = parse_choose_subtype_taps_for_attack_result_spec(6, &n42).expect("choose_subtype_taps_for_attack_result");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "choose_subtype_taps_for_attack_result", &n42).expect("dispatch"), Some(W8Bulk2937Spec::ChooseSubtypeTapsForAttackResult(ref d)) if d == &s42));
        let n43 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": null, \"count\": 0, \"declarations\": [\"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": \"source_controller\", \"scope\": \"global\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": {\"operand\": \"source\", \"operator\": \"lt\", \"stat\": \"power\", \"value\": null}, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"source-power-controller-block-prohibition-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s43 = parse_ability_static_declaration_restriction_v1_spec(6, &n43).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "ability.static.declaration-restriction.v1", &n43).expect("dispatch"), Some(W8Bulk2937Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s43));
        let n44 = sample_payload("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": true, \"text\": \"{T}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Flamebraider \u{2014} {T}: Add two mana in any combination of colors. Spend this mana only to cast Elemental spells or activate abilities of Elemental sources.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_mana_ability\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add two mana in any combination of colors. Spend this mana only to cast Elemental spells or activate abilities of Elemental sources.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 2}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 1}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 2, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 2, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 2, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 2, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add two mana in any combination of colors. Spend this mana only to cast Elemental spells or activate abilities of Elemental sources.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-restriction-v1|ability.subtypes_any=elemental|spell.subtypes_any=elemental\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}, {\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"c552bd73-ce75-40fd-9d80-9e90b6f45274:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Add two mana in any combination of colors. Spend this mana only to cast Elemental spells or activate abilities of Elemental sources.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 2}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 1}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 2, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 2, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 2, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 2, \"R\": 0, \"U\": 0, \"W\": 0}}], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": true, \"mana_spend_restriction\": \"mana-restriction-v1|ability.subtypes_any=elemental|spell.subtypes_any=elemental\", \"oracle_line\": \"{T}: Add two mana in any combination of colors. Spend this mana only to cast Elemental spells or activate abilities of Elemental sources.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"b63b2c4d276b965863896dab11257f640ec4450ee93c9719c76ac3a49e80aec4\", \"source_oracle_hash\": \"9a39d2165a066b3fc863c721fc6ad1d7f3383b43f75d368bb2e0c366b1eb5a9d\", \"source_rulings_hash\": \"a61b90aff8f13845828a6c035e0d55c3cd23313d922379e0ac49de96ecc6271e\", \"source_span\": {\"end\": 137, \"line\": 1, \"start\": 0}, \"template_id\": \"activated-mana-restricted-fixed-output-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:activated-mana-restricted-fixed-output-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"c552bd73-ce75-40fd-9d80-9e90b6f45274:ability:ab1\", \"source_span\": {\"end\": 137, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s44 = parse_activated_mana_restricted_fixed_output_v1_spec(6, &n44).expect("activated-mana-restricted-fixed-output-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "activated-mana-restricted-fixed-output-v1", &n44).expect("dispatch"), Some(W8Bulk2937Spec::ActivatedManaRestrictedFixedOutputV1(ref d)) if d == &s44));
        let n45 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"combat_keyword_trigger\", \"value\": {\"amount\": 1, \"kind\": \"bushido\", \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.bushido.v1\", \"schema_version\": 1}");
        let s45 = parse_ability_trigger_bushido_v1_spec(6, &n45).expect("ability.trigger.bushido.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_37(6, "ability.trigger.bushido.v1", &n45).expect("dispatch"), Some(W8Bulk2937Spec::AbilityTriggerBushidoV1(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}");
        assert!(parse_counter_stack_target_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_37(5, "counter_stack_target", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_counter_stack_target_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("op");
        assert!(parse_counter_stack_target_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_counter_stack_target_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_37(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
