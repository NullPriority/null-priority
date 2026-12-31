//! W8_HOOKLIST:
//! Additive Wave 8Y-15 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 34)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `6` or `7`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_15_bulk_2_9_34.json`).
//!
//! Covered families (45 total):
//!  1. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) - Love on the Battlefield (645dbd86-fe30-4897-a3ca-633f07ec5b54)
//!  2. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) - Power Depot (64687880-03f9-4f38-985b-1027c797e33f)
//!  3. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Monstrous Rage (646a2371-54c0-4492-ac2f-20f109d6108c)
//!  4. `create_token` (`CreateTokenSpec`) - Oketra the True (646e68c8-cc42-4d6c-8363-a18b10a10eae)
//!  5. `casting.payment.convoke.v1` (`CastingPaymentConvokeV1Spec`) - Flockchaser Phantom (6471335e-e054-4e68-b02e-052d65a2fdfc)
//!  6. `p2_b7_41_brightflame` (`P2B741BrightflameSpec`) - Brightflame (6473eac1-6786-47dd-8124-9f1c4b790ddf)
//!  7. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Ray of Enfeeblement (647e5639-6339-48af-af96-e48729e1cad3)
//!  8. `linked_exile_return` (`LinkedExileReturnSpec`) - Essence Flux (64824ae5-efab-4b55-9d3c-b9c690bad857)
//!  9. `fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1` (`FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec`) - Brigid's Command (6487fc1b-5c83-4d09-94d3-175725bcb922)
//! 10. `bounce` (`BounceSpec`) - Fading Hope (64883ef2-c536-42e2-b52f-cfd1984fcdfd)
//! 11. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) - Cloudskate (648e4072-b991-46fd-b057-1e807091dcdf)
//! 12. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) - Lumbering Megasloth (6492c381-0fa1-4d43-bf72-d8956d8a34b6)
//! 13. `damage` (`DamageSpec`) - Elite Javelineer (649300e2-c491-435d-92d5-f1b88f0e2e2e)
//! 14. `become_saddled` (`BecomeSaddledSpec`) - Quilled Charger (6498e3e9-1a7b-4b47-9e7c-cdbd8928c9c8)
//! 15. `draw` (`DrawSpec`) - Last Thoughts (649d983a-e861-4893-8ae8-fb0a22cfad0a)
//! 16. `ordinary-convoke-payment-v1` (`OrdinaryConvokePaymentV1Spec`) - Collective Inferno (649e4969-71d4-434f-85b0-205ec2c6b24f)
//! 17. `activation.catalog.pinned.v1` (`ActivationCatalogPinnedV1Spec`) - Liliana, the Last Hope (64a9a6b4-26b5-4d23-be86-85c54e9c4727)
//! 18. `exile_public_graveyard_targets` (`ExilePublicGraveyardTargetsSpec`) - Tymaret, Chosen from Death (64b4e91f-83a4-4b3f-87d4-8c48907e628d)
//! 19. `reveal_colored_hand_then_effect` (`RevealColoredHandThenEffectSpec`) - Cinder Seer (64b63797-9db0-41fa-b2eb-fbf51de0e337)
//! 20. `activated-mana-fixed-output-v1` (`ActivatedManaFixedOutputV1Spec`) - Coal Golem (64b63847-27dd-469b-aad3-58e061f92817)
//! 21. `printed-keyword-list-v1__64c15098` (`PrintedKeywordListV164c15098Spec`) - General Ferrous Rokiric (64c15098-f893-44f2-bf7f-162db8ab80e9)
//! 22. `ability.static.enchant.v1` (`AbilityStaticEnchantV1Spec`) - Light of Promise (64c54c9f-0550-41e2-a44a-5892a199f670)
//! 23. `activated-ability-catalog-v1` (`ActivatedAbilityCatalogV1Spec`) - Citizen's Crowbar (64c7e03d-ba38-4979-8889-9bf0e7b8c66e)
//! 24. `colored-hand-reveal-result-v1` (`ColoredHandRevealResultV1Spec`) - Brine Seer (64c88c94-3a9d-4fd4-b58c-4d2167c2b8d5)
//! 25. `attached_attacker_opponent_pump_or_controller_loss` (`AttachedAttackerOpponentPumpOrControllerLossSpec`) - Scriv, the Obligator (64c986f0-e786-419c-9b51-8c316c8fae0e)
//! 26. `continuous.characteristics.fixed-public-state.v1` (`ContinuousCharacteristicsFixedPublicStateV1Spec`) - Swimmer in Nightmares (64ca54ee-1502-4fae-b919-7e4457e641c0)
//! 27. `continuous.attached.fixed-characteristics.v1` (`ContinuousAttachedFixedCharacteristicsV1Spec`) - Hylderblade (64ca59b8-6e90-46c8-8047-6172b9c84226)
//! 28. `replacement.zone.entry-designation.v1` (`ReplacementZoneEntryDesignationV1Spec`) - Shared Triumph (64d022ab-5222-4a7a-ab8a-89749560f666)
//! 29. `intrinsic-entry-faction-v1` (`IntrinsicEntryFactionV1Spec`) - Windcrag Siege (64df560a-905f-45d1-bc70-14d99e3112d3)
//! 30. `fixed-choose-one-modal-5be0dd76fec5f49d-v1` (`FixedChooseOneModal5be0dd76fec5f49dV1Spec`) - Airbender's Reversal (64e3791b-de99-4eed-af49-cbec218c28aa)
//! 31. `draw-controller-v1` (`DrawControllerV1Spec`) - Skullport Merchant (64ed5c35-8185-4e68-8028-b7b632ef5828)
//! 32. `sequential-public-condition-program-v1` (`SequentialPublicConditionProgramV1Spec`) - Timely Reinforcements (64f4f0ed-e924-459e-86a4-8202fae6ef3e)
//! 33. `life` (`LifeSpec`) - Linvala, the Preserver (64f5689d-504d-40e9-bdb5-36dcefd257e2)
//! 34. `replacement.zone.self-entry-counter.v1` (`ReplacementZoneSelfEntryCounterV1Spec`) - Four Knocks (64fe83b1-5aae-4433-82c3-a11c8c83137e)
//! 35. `self_zone_move` (`SelfZoneMoveSpec`) - Metalwork Colossus (64ffe529-ba53-48ec-8af1-b046fbd1f0cc)
//! 36. `reanimate` (`ReanimateSpec`) - Celestine, the Living Saint (6503ed78-6499-47f6-856b-ee1003ce4a4f)
//! 37. `ability.static.trigger-participation.v2` (`AbilityStaticTriggerParticipationV2Spec`) - Isshin, Two Heavens as One (65114758-9a75-43a7-96e8-0aa68faa6b24)
//! 38. `replacement.damage.result.controller_life_floor.v2` (`ReplacementDamageResultControllerLifeFloorV2Spec`) - Ali from Cairo (6517edb3-30e2-40ba-b6e4-4554b4bbb342)
//! 39. `place_counters` (`PlaceCountersSpec`) - Pheres-Band Thunderhoof (651a1f3d-d6f0-4a38-a776-bceba698127b)
//! 40. `ability.activated.mana.spend-rule.v4` (`AbilityActivatedManaSpendRuleV4Spec`) - Carnelian Orb of Dragonkind (651c967c-8f71-4eb5-b22f-545e55ea050e)
//! 41. `ability.static.all-creature-types-characteristic-definition.v1` (`AbilityStaticAllCreatureTypesCharacteristicDefinitionV1Spec`) - Flock Impostor (6522070b-7002-44fd-8deb-832fe67ef9a9)
//! 42. `sacrifice_source_if_event_counter_threshold` (`SacrificeSourceIfEventCounterThresholdSpec`) - Ordeal of Purphoros (652d282d-6dec-4043-a531-480f12ba471e)
//! 43. `become_monarch` (`BecomeMonarchSpec`) - Court of Ambition (652e71a9-e46f-41b3-8695-76b3606b1955)
//! 44. `continuous.characteristics.conditional-creature-type-removal.v1` (`ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec`) - Overlord of the Balemurk (652e87af-7cf0-407f-9fb7-1a630fb8dd47)
//! 45. `composed-spell-effect-sequence-v1` (`ComposedSpellEffectSequenceV1Spec`) - Argent Mutation (652ef093-06e9-4bf1-b9cf-950fe043b319)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_34;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_34_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_34::dispatch_w8_bulk_2_9_34`
//!      (or directly to `super::w8_bulk_2_9_34::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_34_SCHEMA_VERSION: u16 = 6;

const K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["declared_pair_strike", "keyword", "op"];
const K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K03_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K04_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K05_CASTING_PAYMENT_CONVOKE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "payment", "schema_version"];
const K06_P2_B7_41_BRIGHTFLAME_EXACT_KEYS: &[&str] = &["op", "p2_b7_41_version", "player"];
const K07_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "condition_target", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const K08_LINKED_EXILE_RETURN_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K09_FIXED_NONREPEATING_MODAL_8921E30D4C7A7DD7_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K10_BOUNCE_EXACT_KEYS: &[&str] = &["card", "op"];
const K11_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K12_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K13_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K14_BECOME_SADDLED_EXACT_KEYS: &[&str] = &["card", "op"];
const K15_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K16_ORDINARY_CONVOKE_PAYMENT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K17_ACTIVATION_CATALOG_PINNED_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K18_EXILE_PUBLIC_GRAVEYARD_TARGETS_EXACT_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const K19_REVEAL_COLORED_HAND_THEN_EFFECT_EXACT_KEYS: &[&str] = &["op", "player", "reveal"];
const K20_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K21_PRINTED_KEYWORD_LIST_V1_64C15098_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K22_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K23_ACTIVATED_ABILITY_CATALOG_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K24_COLORED_HAND_REVEAL_RESULT_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K25_ATTACHED_ATTACKER_OPPONENT_PUMP_OR_CONTROLLER_LOSS_EXACT_KEYS: &[&str] = &["attacker_controller", "op", "player", "schema_version"];
const K26_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K27_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K28_REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_EXACT_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const K29_INTRINSIC_ENTRY_FACTION_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K30_FIXED_CHOOSE_ONE_MODAL_5BE0DD76FEC5F49D_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K31_DRAW_CONTROLLER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K32_SEQUENTIAL_PUBLIC_CONDITION_PROGRAM_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K33_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K34_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const K35_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K36_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K37_ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K38_REPLACEMENT_DAMAGE_RESULT_CONTROLLER_LIFE_FLOOR_V2_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K39_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K40_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K41_ABILITY_STATIC_ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K42_SACRIFICE_SOURCE_IF_EVENT_COUNTER_THRESHOLD_EXACT_KEYS: &[&str] = &["counter", "minimum", "observed", "op", "player", "schema_version", "source"];
const K43_BECOME_MONARCH_EXACT_KEYS: &[&str] = &["op", "player"];
const K44_CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const K45_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub declared_pair_strike: i64,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityManaCost {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1SpecAbilityManaCost,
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
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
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
pub struct CastingPaymentConvokeV1SpecPayment {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingPaymentConvokeV1Spec {
    pub event: String,
    pub handler_id: String,
    pub payment: CastingPaymentConvokeV1SpecPayment,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B741BrightflameSpec {
    pub op: String,
    pub p2_b7_41_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub queries_any: Vec<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecEffectsItem {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecTargetBinding {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub condition_target: String,
    pub effects: Vec<ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: ApplyIfPublicConditionSpecTargetBinding,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpecSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: i64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturnSpecSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntimeProvenance {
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
    pub source_span: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode1 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode2 {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode3EffectsItem {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode3 {
    pub effects: Vec<FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode3EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode4EffectsItem {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: Option<Value>,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode4 {
    pub effects: Vec<FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode4EffectsItem>,
    pub globally_distinct: bool,
    pub group_scope: String,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModes {
    pub mode_1: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode1,
    pub mode_2: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode2,
    pub mode_3: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode3,
    pub mode_4: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModesMode4,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTrustClosure {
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
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec {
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
    pub runtime: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTargets,
    pub timing_permissions: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedNonrepeatingModal8921e30d4c7a7dd7V1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1SpecRuntimeProvenance,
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
pub struct ModificationCastCostSelfPublicV1SpecReduction {
    pub schema_version: i64,
    pub terms: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub reduction: ModificationCastCostSelfPublicV1SpecReduction,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeSaddledSpec {
    pub card: String,
    pub op: String,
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
pub struct OrdinaryConvokePaymentV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinaryConvokePaymentV1SpecRuntimeProvenance {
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
    pub source_span: OrdinaryConvokePaymentV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinaryConvokePaymentV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: OrdinaryConvokePaymentV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinaryConvokePaymentV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinaryConvokePaymentV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinaryConvokePaymentV1SpecTrustClosure {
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
pub struct OrdinaryConvokePaymentV1Spec {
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
    pub runtime: OrdinaryConvokePaymentV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: OrdinaryConvokePaymentV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: OrdinaryConvokePaymentV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: OrdinaryConvokePaymentV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbilityMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub types_any: Vec<String>,
    pub up_to: i64,
    pub zones: Vec<String>,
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
    pub loyalty_delta: i64,
    pub mana: ActivationCatalogPinnedV1SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV1SpecAbilityTargetSchema,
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
pub struct ExilePublicGraveyardTargetsSpecFollowup {
    pub outcome: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub followup: ExilePublicGraveyardTargetsSpecFollowup,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpecRevealResultEffectAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpecRevealResultEffect {
    pub amount: RevealColoredHandThenEffectSpecRevealResultEffectAmount,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpecRevealResultTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub predicate: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpecRevealResult {
    pub effect: RevealColoredHandThenEffectSpecRevealResultEffect,
    pub kind: String,
    pub schema_version: i64,
    pub target_schema: RevealColoredHandThenEffectSpecRevealResultTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpecReveal {
    pub color: String,
    pub result: RevealColoredHandThenEffectSpecRevealResult,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealColoredHandThenEffectSpec {
    pub op: String,
    pub player: String,
    pub reveal: RevealColoredHandThenEffectSpecReveal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecCostsMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ActivatedManaFixedOutputV1SpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecRuntimeProvenance {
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
    pub source_span: ActivatedManaFixedOutputV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: ActivatedManaFixedOutputV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaFixedOutputV1SpecTrustClosure {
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
pub struct ActivatedManaFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: ActivatedManaFixedOutputV1SpecCosts,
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
    pub runtime: ActivatedManaFixedOutputV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: ActivatedManaFixedOutputV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: ActivatedManaFixedOutputV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ActivatedManaFixedOutputV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV164c15098SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV164c15098SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV164c15098SpecTrustClosure {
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
pub struct PrintedKeywordListV164c15098Spec {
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
    pub runtime: PrintedKeywordListV164c15098SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV164c15098SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV164c15098SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV164c15098SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1SpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAbilityCatalogV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub face_id: String,
    pub review_status: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAbilityCatalogV1SpecRuntime {
    pub coverage: Vec<Value>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: ActivatedAbilityCatalogV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<Value>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAbilityCatalogV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAbilityCatalogV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<Value>,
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
    pub runtime: ActivatedAbilityCatalogV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: Option<Value>,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: ActivatedAbilityCatalogV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: Option<Value>,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecCostsMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: ColoredHandRevealResultV1SpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecRuntimeProvenance {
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
    pub source_span: ColoredHandRevealResultV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: ColoredHandRevealResultV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecTargets {
    pub categories: Vec<String>,
    pub count: i64,
    pub source_exclusion: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ColoredHandRevealResultV1SpecTrustClosure {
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
pub struct ColoredHandRevealResultV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: ColoredHandRevealResultV1SpecCosts,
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
    pub runtime: ColoredHandRevealResultV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: ColoredHandRevealResultV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: ColoredHandRevealResultV1SpecTargets,
    pub timing_permissions: ColoredHandRevealResultV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ColoredHandRevealResultV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentPumpOrControllerLossSpecAttackerController {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentPumpOrControllerLossSpec {
    pub attacker_controller: AttachedAttackerOpponentPumpOrControllerLossSpecAttackerController,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecModifier {
    pub add_abilities: Vec<Value>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: String,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: Option<Value>,
    pub target_controller: Option<Value>,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedPublicStateV1SpecModifier,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition,
    pub target: ContinuousCharacteristicsFixedPublicStateV1SpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecCondition {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifier {
    pub add_abilities: Vec<Value>,
    pub add_ability_fragments: Vec<Value>,
    pub add_rules_text: Vec<Value>,
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub color_operations: Vec<Value>,
    pub power: i64,
    pub quantity: Option<Value>,
    pub quantity_power: i64,
    pub quantity_toughness: i64,
    pub remove_abilities: Vec<Value>,
    pub remove_all_abilities: bool,
    pub toughness: i64,
    pub type_operations: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: ContinuousAttachedFixedCharacteristicsV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAttachedFixedCharacteristicsV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecRuntimeHandlersItem {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecRuntimeProvenance {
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
    pub source_span: IntrinsicEntryFactionV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<IntrinsicEntryFactionV1SpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: IntrinsicEntryFactionV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryFactionV1SpecTrustClosure {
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
pub struct IntrinsicEntryFactionV1Spec {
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
    pub runtime: IntrinsicEntryFactionV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: IntrinsicEntryFactionV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: IntrinsicEntryFactionV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: IntrinsicEntryFactionV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntimeProvenance {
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
    pub source_span: FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode1EffectsItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode1 {
    pub categories: Vec<String>,
    pub combat_state: String,
    pub count: i64,
    pub effects: Vec<FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode1EffectsItem>,
    pub mechanics: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode2EffectsItem {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode2 {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub effects: Vec<FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode2EffectsItem>,
    pub mechanics: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModes {
    pub mode_1: FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode1,
    pub mode_2: FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTargets {
    pub mode_count: i64,
    pub modes: FixedChooseOneModal5be0dd76fec5f49dV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1SpecTrustClosure {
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
pub struct FixedChooseOneModal5be0dd76fec5f49dV1Spec {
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
    pub runtime: FixedChooseOneModal5be0dd76fec5f49dV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedChooseOneModal5be0dd76fec5f49dV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedChooseOneModal5be0dd76fec5f49dV1SpecTargets,
    pub timing_permissions: FixedChooseOneModal5be0dd76fec5f49dV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedChooseOneModal5be0dd76fec5f49dV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecCostsMana {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: DrawControllerV1SpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecEffectNodesItem {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecRuntimeProvenance {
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
    pub source_span: DrawControllerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: DrawControllerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawControllerV1SpecTrustClosure {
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
pub struct DrawControllerV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: DrawControllerV1SpecCosts,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<DrawControllerV1SpecEffectNodesItem>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<Value>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: DrawControllerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: DrawControllerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: DrawControllerV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: DrawControllerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecRuntimeProvenance {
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
    pub source_span: SequentialPublicConditionProgramV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: SequentialPublicConditionProgramV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SequentialPublicConditionProgramV1SpecTrustClosure {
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
pub struct SequentialPublicConditionProgramV1Spec {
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
    pub runtime: SequentialPublicConditionProgramV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: SequentialPublicConditionProgramV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: SequentialPublicConditionProgramV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: SequentialPublicConditionProgramV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2SpecFragmentValue {
    pub predicate: String,
    pub rule: String,
    pub schema_version: i64,
    pub subtype: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2SpecFragment {
    pub kind: String,
    pub value: AbilityStaticTriggerParticipationV2SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2Spec {
    pub event: String,
    pub fragment: AbilityStaticTriggerParticipationV2SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2SpecCondition {
    pub affected_player_relation: String,
    pub requires_controlled_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2SpecModification {
    pub minimum_life: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageResultControllerLifeFloorV2Spec {
    pub condition: ReplacementDamageResultControllerLifeFloorV2SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: ReplacementDamageResultControllerLifeFloorV2SpecModification,
    pub schema_version: i64,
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
pub struct AbilityActivatedManaSpendRuleV4SpecAbilityManaCost {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub GENERIC: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSpendRuleV4SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4Spec {
    pub ability: AbilityActivatedManaSpendRuleV4SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllCreatureTypesCharacteristicDefinitionV1SpecFragmentValue {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllCreatureTypesCharacteristicDefinitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticAllCreatureTypesCharacteristicDefinitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllCreatureTypesCharacteristicDefinitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticAllCreatureTypesCharacteristicDefinitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeSourceIfEventCounterThresholdSpec {
    pub counter: String,
    pub minimum: i64,
    pub observed: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeMonarchSpec {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceCondition,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecRuntimeProvenanceSourceSpansItem {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub components: Vec<Value>,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: ComposedSpellEffectSequenceV1SpecRuntimeProvenanceSourceSpan,
    pub source_spans: Vec<ComposedSpellEffectSequenceV1SpecRuntimeProvenanceSourceSpansItem>,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: ComposedSpellEffectSequenceV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecTargets {
    pub categories: Vec<String>,
    pub count: i64,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1SpecTrustClosure {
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
pub struct ComposedSpellEffectSequenceV1Spec {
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
    pub runtime: ComposedSpellEffectSequenceV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: ComposedSpellEffectSequenceV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: ComposedSpellEffectSequenceV1SpecTargets,
    pub timing_permissions: ComposedSpellEffectSequenceV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: ComposedSpellEffectSequenceV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

// ---------------------------------------------------------------------------
// Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
pub enum W8Bulk2934Spec {
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    CreateToken(CreateTokenSpec),
    CastingPaymentConvokeV1(CastingPaymentConvokeV1Spec),
    P2B741Brightflame(P2B741BrightflameSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    LinkedExileReturn(LinkedExileReturnSpec),
    FixedNonrepeatingModal8921e30d4c7a7dd7V1(FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec),
    Bounce(BounceSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    Damage(DamageSpec),
    BecomeSaddled(BecomeSaddledSpec),
    Draw(DrawSpec),
    OrdinaryConvokePaymentV1(OrdinaryConvokePaymentV1Spec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    ExilePublicGraveyardTargets(ExilePublicGraveyardTargetsSpec),
    RevealColoredHandThenEffect(RevealColoredHandThenEffectSpec),
    ActivatedManaFixedOutputV1(ActivatedManaFixedOutputV1Spec),
    PrintedKeywordListV164c15098(PrintedKeywordListV164c15098Spec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    ActivatedAbilityCatalogV1(ActivatedAbilityCatalogV1Spec),
    ColoredHandRevealResultV1(ColoredHandRevealResultV1Spec),
    AttachedAttackerOpponentPumpOrControllerLoss(AttachedAttackerOpponentPumpOrControllerLossSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    ReplacementZoneEntryDesignationV1(ReplacementZoneEntryDesignationV1Spec),
    IntrinsicEntryFactionV1(IntrinsicEntryFactionV1Spec),
    FixedChooseOneModal5be0dd76fec5f49dV1(FixedChooseOneModal5be0dd76fec5f49dV1Spec),
    DrawControllerV1(DrawControllerV1Spec),
    SequentialPublicConditionProgramV1(SequentialPublicConditionProgramV1Spec),
    Life(LifeSpec),
    ReplacementZoneSelfEntryCounterV1(ReplacementZoneSelfEntryCounterV1Spec),
    SelfZoneMove(SelfZoneMoveSpec),
    Reanimate(ReanimateSpec),
    AbilityStaticTriggerParticipationV2(AbilityStaticTriggerParticipationV2Spec),
    ReplacementDamageResultControllerLifeFloorV2(ReplacementDamageResultControllerLifeFloorV2Spec),
    PlaceCounters(PlaceCountersSpec),
    AbilityActivatedManaSpendRuleV4(AbilityActivatedManaSpendRuleV4Spec),
    AbilityStaticAllCreatureTypesCharacteristicDefinitionV1(AbilityStaticAllCreatureTypesCharacteristicDefinitionV1Spec),
    SacrificeSourceIfEventCounterThreshold(SacrificeSourceIfEventCounterThresholdSpec),
    BecomeMonarch(BecomeMonarchSpec),
    ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec),
    ComposedSpellEffectSequenceV1(ComposedSpellEffectSequenceV1Spec),
}

// ---------------------------------------------------------------------------
// Strict Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_source_characteristics_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_source_characteristics_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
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

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.activated.mana.fixed-output.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.activated.mana.fixed-output.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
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

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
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

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "create_token requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("create_token spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_CREATE_TOKEN_EXACT_KEYS) {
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

pub fn parse_casting_payment_convoke_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CastingPaymentConvokeV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "casting.payment.convoke.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("casting.payment.convoke.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_CASTING_PAYMENT_CONVOKE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("casting.payment.convoke.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("casting.payment.convoke.v1") => {}
        _ => {
            return Err(LoweringError::native("casting.payment.convoke.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("casting.payment.convoke.v1 spec deserialize failed: {err}")))
}

pub fn parse_p2_b7_41_brightflame_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B741BrightflameSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "p2_b7_41_brightflame requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("p2_b7_41_brightflame spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_P2_B7_41_BRIGHTFLAME_EXACT_KEYS) {
        return Err(LoweringError::native("p2_b7_41_brightflame spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("p2_b7_41_brightflame") => {}
        _ => {
            return Err(LoweringError::native("p2_b7_41_brightflame spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("p2_b7_41_brightflame spec deserialize failed: {err}")))
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_if_public_condition requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_if_public_condition spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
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

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "linked_exile_return requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("linked_exile_return spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_LINKED_EXILE_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native("linked_exile_return spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("linked_exile_return") => {}
        _ => {
            return Err(LoweringError::native("linked_exile_return spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("linked_exile_return spec deserialize failed: {err}")))
}

pub fn parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_FIXED_NONREPEATING_MODAL_8921E30D4C7A7DD7_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("spell:front") => {}
        _ => {
            return Err(LoweringError::native("fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 spec deserialize failed: {err}")))
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "bounce requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("bounce spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_BOUNCE_EXACT_KEYS) {
        return Err(LoweringError::native("bounce spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("bounce") => {}
        _ => {
            return Err(LoweringError::native("bounce spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("bounce spec deserialize failed: {err}")))
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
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

pub fn parse_modification_cast_cost_self_public_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modification.cast-cost.self-public.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modification.cast-cost.self-public.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native("modification.cast-cost.self-public.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("modification.cast-cost.self-public.v1") => {}
        _ => {
            return Err(LoweringError::native("modification.cast-cost.self-public.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modification.cast-cost.self-public.v1 spec deserialize failed: {err}")))
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_DAMAGE_EXACT_KEYS) {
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

pub fn parse_become_saddled_spec(schema_version: u16, node: &Value) -> LoweringResult<BecomeSaddledSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "become_saddled requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("become_saddled spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_BECOME_SADDLED_EXACT_KEYS) {
        return Err(LoweringError::native("become_saddled spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("become_saddled") => {}
        _ => {
            return Err(LoweringError::native("become_saddled spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("become_saddled spec deserialize failed: {err}")))
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_DRAW_EXACT_KEYS) {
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

pub fn parse_ordinary_convoke_payment_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OrdinaryConvokePaymentV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ordinary-convoke-payment-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ordinary-convoke-payment-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_ORDINARY_CONVOKE_PAYMENT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ordinary-convoke-payment-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("static:front:n1:convoke") => {}
        _ => {
            return Err(LoweringError::native("ordinary-convoke-payment-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ordinary-convoke-payment-v1 spec deserialize failed: {err}")))
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activation.catalog.pinned.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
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

pub fn parse_exile_public_graveyard_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<ExilePublicGraveyardTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "exile_public_graveyard_targets requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("exile_public_graveyard_targets spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_EXILE_PUBLIC_GRAVEYARD_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native("exile_public_graveyard_targets spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("exile_public_graveyard_targets") => {}
        _ => {
            return Err(LoweringError::native("exile_public_graveyard_targets spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("exile_public_graveyard_targets spec deserialize failed: {err}")))
}

pub fn parse_reveal_colored_hand_then_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealColoredHandThenEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "reveal_colored_hand_then_effect requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("reveal_colored_hand_then_effect spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_REVEAL_COLORED_HAND_THEN_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native("reveal_colored_hand_then_effect spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("reveal_colored_hand_then_effect") => {}
        _ => {
            return Err(LoweringError::native("reveal_colored_hand_then_effect spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("reveal_colored_hand_then_effect spec deserialize failed: {err}")))
}

pub fn parse_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activated-mana-fixed-output-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("activated-mana-fixed-output-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("activated-mana-fixed-output-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab1") => {}
        _ => {
            return Err(LoweringError::native("activated-mana-fixed-output-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("activated-mana-fixed-output-v1 spec deserialize failed: {err}")))
}

pub fn parse_printed_keyword_list_v1_64c15098_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV164c15098Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "printed-keyword-list-v1__64c15098 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("printed-keyword-list-v1__64c15098 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_PRINTED_KEYWORD_LIST_V1_64C15098_EXACT_KEYS) {
        return Err(LoweringError::native("printed-keyword-list-v1__64c15098 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("static:front:n1") => {}
        _ => {
            return Err(LoweringError::native("printed-keyword-list-v1__64c15098 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("printed-keyword-list-v1__64c15098 spec deserialize failed: {err}")))
}

pub fn parse_ability_static_enchant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.enchant.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.enchant.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.enchant.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.static.enchant.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.enchant.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.enchant.v1 spec deserialize failed: {err}")))
}

pub fn parse_activated_ability_catalog_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedAbilityCatalogV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "activated-ability-catalog-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("activated-ability-catalog-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_ACTIVATED_ABILITY_CATALOG_V1_EXACT_KEYS) {
        return Err(LoweringError::native("activated-ability-catalog-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:catalog:front:ab3") => {}
        _ => {
            return Err(LoweringError::native("activated-ability-catalog-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("activated-ability-catalog-v1 spec deserialize failed: {err}")))
}

pub fn parse_colored_hand_reveal_result_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ColoredHandRevealResultV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "colored-hand-reveal-result-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("colored-hand-reveal-result-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_COLORED_HAND_REVEAL_RESULT_V1_EXACT_KEYS) {
        return Err(LoweringError::native("colored-hand-reveal-result-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab1") => {}
        _ => {
            return Err(LoweringError::native("colored-hand-reveal-result-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("colored-hand-reveal-result-v1 spec deserialize failed: {err}")))
}

pub fn parse_attached_attacker_opponent_pump_or_controller_loss_spec(schema_version: u16, node: &Value) -> LoweringResult<AttachedAttackerOpponentPumpOrControllerLossSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "attached_attacker_opponent_pump_or_controller_loss requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("attached_attacker_opponent_pump_or_controller_loss spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_ATTACHED_ATTACKER_OPPONENT_PUMP_OR_CONTROLLER_LOSS_EXACT_KEYS) {
        return Err(LoweringError::native("attached_attacker_opponent_pump_or_controller_loss spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("attached_attacker_opponent_pump_or_controller_loss") => {}
        _ => {
            return Err(LoweringError::native("attached_attacker_opponent_pump_or_controller_loss spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("attached_attacker_opponent_pump_or_controller_loss spec deserialize failed: {err}")))
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.characteristics.fixed-public-state.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.characteristics.fixed-public-state.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.characteristics.fixed-public-state.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.characteristics.fixed-public-state.v1 spec deserialize failed: {err}")))
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.attached.fixed-characteristics.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.attached.fixed-characteristics.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.attached.fixed-characteristics.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.attached.fixed-characteristics.v1 spec deserialize failed: {err}")))
}

pub fn parse_replacement_zone_entry_designation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneEntryDesignationV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.entry-designation.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.entry-designation.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.entry-designation.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("replacement.zone.entry-designation.v1") => {}
        _ => {
            return Err(LoweringError::native("replacement.zone.entry-designation.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("replacement.zone.entry-designation.v1 spec deserialize failed: {err}")))
}

pub fn parse_intrinsic_entry_faction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicEntryFactionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "intrinsic-entry-faction-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("intrinsic-entry-faction-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_INTRINSIC_ENTRY_FACTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("intrinsic-entry-faction-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("static:front:n1") => {}
        _ => {
            return Err(LoweringError::native("intrinsic-entry-faction-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("intrinsic-entry-faction-v1 spec deserialize failed: {err}")))
}

pub fn parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedChooseOneModal5be0dd76fec5f49dV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed-choose-one-modal-5be0dd76fec5f49d-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed-choose-one-modal-5be0dd76fec5f49d-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_FIXED_CHOOSE_ONE_MODAL_5BE0DD76FEC5F49D_V1_EXACT_KEYS) {
        return Err(LoweringError::native("fixed-choose-one-modal-5be0dd76fec5f49d-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("spell:front") => {}
        _ => {
            return Err(LoweringError::native("fixed-choose-one-modal-5be0dd76fec5f49d-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed-choose-one-modal-5be0dd76fec5f49d-v1 spec deserialize failed: {err}")))
}

pub fn parse_draw_controller_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawControllerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "draw-controller-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("draw-controller-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_DRAW_CONTROLLER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("draw-controller-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("ability:ab2") => {}
        _ => {
            return Err(LoweringError::native("draw-controller-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw-controller-v1 spec deserialize failed: {err}")))
}

pub fn parse_sequential_public_condition_program_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SequentialPublicConditionProgramV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "sequential-public-condition-program-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("sequential-public-condition-program-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_SEQUENTIAL_PUBLIC_CONDITION_PROGRAM_V1_EXACT_KEYS) {
        return Err(LoweringError::native("sequential-public-condition-program-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("spell:front") => {}
        _ => {
            return Err(LoweringError::native("sequential-public-condition-program-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("sequential-public-condition-program-v1 spec deserialize failed: {err}")))
}

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "life requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("life spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_LIFE_EXACT_KEYS) {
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

pub fn parse_replacement_zone_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.self-entry-counter.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.self-entry-counter.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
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

pub fn parse_self_zone_move_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "self_zone_move requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("self_zone_move spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_SELF_ZONE_MOVE_EXACT_KEYS) {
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

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "reanimate requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("reanimate spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native("reanimate spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("reanimate") => {}
        _ => {
            return Err(LoweringError::native("reanimate spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("reanimate spec deserialize failed: {err}")))
}

pub fn parse_ability_static_trigger_participation_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticTriggerParticipationV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.trigger-participation.v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.trigger-participation.v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.trigger-participation.v2 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.static.trigger-participation.v2") => {}
        _ => {
            return Err(LoweringError::native("ability.static.trigger-participation.v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.trigger-participation.v2 spec deserialize failed: {err}")))
}

pub fn parse_replacement_damage_result_controller_life_floor_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementDamageResultControllerLifeFloorV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.damage.result.controller_life_floor.v2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.damage.result.controller_life_floor.v2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_REPLACEMENT_DAMAGE_RESULT_CONTROLLER_LIFE_FLOOR_V2_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.damage.result.controller_life_floor.v2 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("replacement.damage.result.controller_life_floor.v2") => {}
        _ => {
            return Err(LoweringError::native("replacement.damage.result.controller_life_floor.v2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("replacement.damage.result.controller_life_floor.v2 spec deserialize failed: {err}")))
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_PLACE_COUNTERS_EXACT_KEYS) {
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

pub fn parse_ability_activated_mana_spend_rule_v4_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaSpendRuleV4Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.activated.mana.spend-rule.v4 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.activated.mana.spend-rule.v4 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS) {
        return Err(LoweringError::native("ability.activated.mana.spend-rule.v4 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.activated.mana.spend-rule.v4") => {}
        _ => {
            return Err(LoweringError::native("ability.activated.mana.spend-rule.v4 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.activated.mana.spend-rule.v4 spec deserialize failed: {err}")))
}

pub fn parse_ability_static_all_creature_types_characteristic_definition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticAllCreatureTypesCharacteristicDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.all-creature-types-characteristic-definition.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.all-creature-types-characteristic-definition.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_ABILITY_STATIC_ALL_CREATURE_TYPES_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.all-creature-types-characteristic-definition.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.static.all-creature-types-characteristic-definition.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.all-creature-types-characteristic-definition.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.all-creature-types-characteristic-definition.v1 spec deserialize failed: {err}")))
}

pub fn parse_sacrifice_source_if_event_counter_threshold_spec(schema_version: u16, node: &Value) -> LoweringResult<SacrificeSourceIfEventCounterThresholdSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "sacrifice_source_if_event_counter_threshold requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("sacrifice_source_if_event_counter_threshold spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_SACRIFICE_SOURCE_IF_EVENT_COUNTER_THRESHOLD_EXACT_KEYS) {
        return Err(LoweringError::native("sacrifice_source_if_event_counter_threshold spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("sacrifice_source_if_event_counter_threshold") => {}
        _ => {
            return Err(LoweringError::native("sacrifice_source_if_event_counter_threshold spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("sacrifice_source_if_event_counter_threshold spec deserialize failed: {err}")))
}

pub fn parse_become_monarch_spec(schema_version: u16, node: &Value) -> LoweringResult<BecomeMonarchSpec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "become_monarch requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("become_monarch spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_BECOME_MONARCH_EXACT_KEYS) {
        return Err(LoweringError::native("become_monarch spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("become_monarch") => {}
        _ => {
            return Err(LoweringError::native("become_monarch spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("become_monarch spec deserialize failed: {err}")))
}

pub fn parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.characteristics.conditional-creature-type-removal.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.characteristics.conditional-creature-type-removal.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.characteristics.conditional-creature-type-removal.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.characteristics.conditional-creature-type-removal.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.characteristics.conditional-creature-type-removal.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.characteristics.conditional-creature-type-removal.v1 spec deserialize failed: {err}")))
}

pub fn parse_composed_spell_effect_sequence_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ComposedSpellEffectSequenceV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "composed-spell-effect-sequence-v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("composed-spell-effect-sequence-v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("composed-spell-effect-sequence-v1 spec has missing or unexpected keys"));
    }
    match map.get("ability_id").and_then(Value::as_str) {
        Some("spell:front") => {}
        _ => {
            return Err(LoweringError::native("composed-spell-effect-sequence-v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("composed-spell-effect-sequence-v1 spec deserialize failed: {err}")))
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_34(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2934Spec>> {
    if schema_version < MIN_W8_BULK_2_9_34_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_34 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_34_SCHEMA_VERSION,
            schema_version
        )));
    }
    match key {
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2934Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2934Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2934Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?))),
        "create_token" => Ok(Some(W8Bulk2934Spec::CreateToken(parse_create_token_spec(schema_version, node)?))),
        "casting.payment.convoke.v1" => Ok(Some(W8Bulk2934Spec::CastingPaymentConvokeV1(parse_casting_payment_convoke_v1_spec(schema_version, node)?))),
        "p2_b7_41_brightflame" => Ok(Some(W8Bulk2934Spec::P2B741Brightflame(parse_p2_b7_41_brightflame_spec(schema_version, node)?))),
        "apply_if_public_condition" => Ok(Some(W8Bulk2934Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?))),
        "linked_exile_return" => Ok(Some(W8Bulk2934Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?))),
        "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1" => Ok(Some(W8Bulk2934Spec::FixedNonrepeatingModal8921e30d4c7a7dd7V1(parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(schema_version, node)?))),
        "bounce" => Ok(Some(W8Bulk2934Spec::Bounce(parse_bounce_spec(schema_version, node)?))),
        "printed-keyword-list-v1" => Ok(Some(W8Bulk2934Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?))),
        "modification.cast-cost.self-public.v1" => Ok(Some(W8Bulk2934Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, node)?))),
        "damage" => Ok(Some(W8Bulk2934Spec::Damage(parse_damage_spec(schema_version, node)?))),
        "become_saddled" => Ok(Some(W8Bulk2934Spec::BecomeSaddled(parse_become_saddled_spec(schema_version, node)?))),
        "draw" => Ok(Some(W8Bulk2934Spec::Draw(parse_draw_spec(schema_version, node)?))),
        "ordinary-convoke-payment-v1" => Ok(Some(W8Bulk2934Spec::OrdinaryConvokePaymentV1(parse_ordinary_convoke_payment_v1_spec(schema_version, node)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2934Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, node)?))),
        "exile_public_graveyard_targets" => Ok(Some(W8Bulk2934Spec::ExilePublicGraveyardTargets(parse_exile_public_graveyard_targets_spec(schema_version, node)?))),
        "reveal_colored_hand_then_effect" => Ok(Some(W8Bulk2934Spec::RevealColoredHandThenEffect(parse_reveal_colored_hand_then_effect_spec(schema_version, node)?))),
        "activated-mana-fixed-output-v1" => Ok(Some(W8Bulk2934Spec::ActivatedManaFixedOutputV1(parse_activated_mana_fixed_output_v1_spec(schema_version, node)?))),
        "printed-keyword-list-v1__64c15098" => Ok(Some(W8Bulk2934Spec::PrintedKeywordListV164c15098(parse_printed_keyword_list_v1_64c15098_spec(schema_version, node)?))),
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2934Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, node)?))),
        "activated-ability-catalog-v1" => Ok(Some(W8Bulk2934Spec::ActivatedAbilityCatalogV1(parse_activated_ability_catalog_v1_spec(schema_version, node)?))),
        "colored-hand-reveal-result-v1" => Ok(Some(W8Bulk2934Spec::ColoredHandRevealResultV1(parse_colored_hand_reveal_result_v1_spec(schema_version, node)?))),
        "attached_attacker_opponent_pump_or_controller_loss" => Ok(Some(W8Bulk2934Spec::AttachedAttackerOpponentPumpOrControllerLoss(parse_attached_attacker_opponent_pump_or_controller_loss_spec(schema_version, node)?))),
        "continuous.characteristics.fixed-public-state.v1" => Ok(Some(W8Bulk2934Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, node)?))),
        "continuous.attached.fixed-characteristics.v1" => Ok(Some(W8Bulk2934Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?))),
        "replacement.zone.entry-designation.v1" => Ok(Some(W8Bulk2934Spec::ReplacementZoneEntryDesignationV1(parse_replacement_zone_entry_designation_v1_spec(schema_version, node)?))),
        "intrinsic-entry-faction-v1" => Ok(Some(W8Bulk2934Spec::IntrinsicEntryFactionV1(parse_intrinsic_entry_faction_v1_spec(schema_version, node)?))),
        "fixed-choose-one-modal-5be0dd76fec5f49d-v1" => Ok(Some(W8Bulk2934Spec::FixedChooseOneModal5be0dd76fec5f49dV1(parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(schema_version, node)?))),
        "draw-controller-v1" => Ok(Some(W8Bulk2934Spec::DrawControllerV1(parse_draw_controller_v1_spec(schema_version, node)?))),
        "sequential-public-condition-program-v1" => Ok(Some(W8Bulk2934Spec::SequentialPublicConditionProgramV1(parse_sequential_public_condition_program_v1_spec(schema_version, node)?))),
        "life" => Ok(Some(W8Bulk2934Spec::Life(parse_life_spec(schema_version, node)?))),
        "replacement.zone.self-entry-counter.v1" => Ok(Some(W8Bulk2934Spec::ReplacementZoneSelfEntryCounterV1(parse_replacement_zone_self_entry_counter_v1_spec(schema_version, node)?))),
        "self_zone_move" => Ok(Some(W8Bulk2934Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, node)?))),
        "reanimate" => Ok(Some(W8Bulk2934Spec::Reanimate(parse_reanimate_spec(schema_version, node)?))),
        "ability.static.trigger-participation.v2" => Ok(Some(W8Bulk2934Spec::AbilityStaticTriggerParticipationV2(parse_ability_static_trigger_participation_v2_spec(schema_version, node)?))),
        "replacement.damage.result.controller_life_floor.v2" => Ok(Some(W8Bulk2934Spec::ReplacementDamageResultControllerLifeFloorV2(parse_replacement_damage_result_controller_life_floor_v2_spec(schema_version, node)?))),
        "place_counters" => Ok(Some(W8Bulk2934Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?))),
        "ability.activated.mana.spend-rule.v4" => Ok(Some(W8Bulk2934Spec::AbilityActivatedManaSpendRuleV4(parse_ability_activated_mana_spend_rule_v4_spec(schema_version, node)?))),
        "ability.static.all-creature-types-characteristic-definition.v1" => Ok(Some(W8Bulk2934Spec::AbilityStaticAllCreatureTypesCharacteristicDefinitionV1(parse_ability_static_all_creature_types_characteristic_definition_v1_spec(schema_version, node)?))),
        "sacrifice_source_if_event_counter_threshold" => Ok(Some(W8Bulk2934Spec::SacrificeSourceIfEventCounterThreshold(parse_sacrifice_source_if_event_counter_threshold_spec(schema_version, node)?))),
        "become_monarch" => Ok(Some(W8Bulk2934Spec::BecomeMonarch(parse_become_monarch_spec(schema_version, node)?))),
        "continuous.characteristics.conditional-creature-type-removal.v1" => Ok(Some(W8Bulk2934Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version, node)?))),
        "composed-spell-effect-sequence-v1" => Ok(Some(W8Bulk2934Spec::ComposedSpellEffectSequenceV1(parse_composed_spell_effect_sequence_v1_spec(schema_version, node)?))),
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
        let n01 = sample_payload("{\"declared_pair_strike\": 1, \"keyword\": \"First strike\", \"op\": \"apply_source_characteristics_until_end_of_turn\"}");
        let s01 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n01).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "apply_source_characteristics_until_end_of_turn", &n01).expect("dispatch"), Some(W8Bulk2934Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s01));
        let n02 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s02 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n02).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ability.activated.mana.fixed-output.v1", &n02).expect("dispatch"), Some(W8Bulk2934Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s02));
        let n03 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 0}");
        let s03 = parse_modify_stats_until_end_of_turn_spec(6, &n03).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "modify_stats_until_end_of_turn", &n03).expect("dispatch"), Some(W8Bulk2934Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s03));
        let n04 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Vigilance\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Warrior\"}, \"controller\": \"$controller\", \"name\": \"Warrior Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s04 = parse_create_token_spec(6, &n04).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "create_token", &n04).expect("dispatch"), Some(W8Bulk2934Spec::CreateToken(ref d)) if d == &s04));
        let n05 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.payment.convoke.v1\", \"payment\": {\"kind\": \"convoke\", \"schema_version\": 1}, \"schema_version\": 1}");
        let s05 = parse_casting_payment_convoke_v1_spec(6, &n05).expect("casting.payment.convoke.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "casting.payment.convoke.v1", &n05).expect("dispatch"), Some(W8Bulk2934Spec::CastingPaymentConvokeV1(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"op\": \"p2_b7_41_brightflame\", \"p2_b7_41_version\": 1, \"player\": \"$controller\"}");
        let s06 = parse_p2_b7_41_brightflame_spec(6, &n06).expect("p2_b7_41_brightflame");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "p2_b7_41_brightflame", &n06).expect("dispatch"), Some(W8Bulk2934Spec::P2B741Brightflame(ref d)) if d == &s06));
        let n07 = sample_payload("{\"condition\": {\"kind\": \"current_target_replacement_condition\", \"queries_any\": [{\"colors_all\": [], \"colors_any\": [\"W\"], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}], \"schema_version\": 1, \"scope\": \"target\"}, \"condition_target\": \"$target.0\", \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -4, \"toughness\": -4}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -4, \"toughness\": -1}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 17, \"target_binding\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}");
        let s07 = parse_apply_if_public_condition_spec(6, &n07).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "apply_if_public_condition", &n07).expect("dispatch"), Some(W8Bulk2934Spec::ApplyIfPublicCondition(ref d)) if d == &s07));
        let n08 = sample_payload("{\"binding_id\": \"blink:post-return-spirit-counter\", \"cards\": \"$targets\", \"op\": \"linked_exile_return\", \"phase\": \"exile\", \"spec\": {\"controller\": \"owner\", \"entry_counters\": [], \"keywords\": [], \"schema_version\": 17, \"tapped\": false, \"timing\": \"immediate\"}}");
        let s08 = parse_linked_exile_return_spec(6, &n08).expect("linked_exile_return");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "linked_exile_return", &n08).expect("dispatch"), Some(W8Bulk2934Spec::LinkedExileReturn(ref d)) if d == &s08));
        let n09 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"damage.amount.positive\", \"damage.creature_power.fixed_interaction\", \"damage.result.multitype_permanent\", \"target.revalidate_resolution\", \"token.creation.fixed_copy\", \"token.creation.fixed_definition\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Brigid's Command\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"target\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"kithkin\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-111-tokens\", \"cr-115-targets\", \"cr-707-copying-objects\", \"fixed-token-copy\", \"fixed-token-production\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Kithkin\"}, \"name\": \"Kithkin Token\", \"op\": \"create_token\", \"quantity\": 1, \"target\": \"$target.0\"}], \"groups\": [{\"categories\": [\"player\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"player_relation\": \"any\", \"zones\": [\"player\"]}], \"mechanics\": [\"cr-111-tokens\", \"cr-115-targets\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 3, \"toughness\": 3}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_3_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_id\": \"mode_3\"}, {\"definition\": {\"effects\": [{\"kind\": \"fight\", \"op\": \"creature_power_damage\", \"source\": \"$target.0\", \"source_lki\": null, \"target\": \"$target.1\", \"target_must_be_creature\": true}], \"globally_distinct\": true, \"group_scope\": \"mode\", \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"fighter\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, {\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count\": 1, \"id\": \"opponent\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"fixed-creature-power-damage\", \"fight\", \"cr-115-targets\", \"cr-120-damage\"]}, \"mode_id\": \"mode_4\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-nonrepeating-modal\", \"cr-111-tokens\", \"cr-115-targets\", \"cr-707-copying-objects\", \"fixed-token-copy\", \"fixed-token-production\", \"cr-611-continuous-effects\", \"fixed-creature-power-damage\", \"fight\", \"cr-120-damage\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"e55f8ded808cc6410def2b979dec49f97516c49f1b0ef82f5d59f350cdda6e43\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"6e1216cadcbbc1445d2bb7b8ffa8f2b86afd0b56c6fa0e282e2efa95f81650e6\", \"source_oracle_hash\": \"0037ca31953714cbc2a62b1e4c3381a97dd370046b02b678f793c37ddca7d2dc\", \"source_rulings_hash\": \"e3449ae0613babbd20abb32c3f72f0aa86b1a9ff7eb827d59fea743fbf075641\", \"source_span\": {\"end\": 279, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"6487fc1b-5c83-4d09-94d3-175725bcb922:spell:front\", \"source_span\": {\"end\": 279, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 2, \"min_modes\": 2, \"mode_count\": 2, \"modes\": {\"mode_1\": {\"effects\": [{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"target\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_1_target_1\", \"subtypes_any\": [\"kithkin\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-111-tokens\", \"cr-115-targets\", \"cr-707-copying-objects\", \"fixed-token-copy\", \"fixed-token-production\"]}, \"mode_2\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Kithkin\"}, \"name\": \"Kithkin Token\", \"op\": \"create_token\", \"quantity\": 1, \"target\": \"$target.0\"}], \"groups\": [{\"categories\": [\"player\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"player_relation\": \"any\", \"zones\": [\"player\"]}], \"mechanics\": [\"cr-111-tokens\", \"cr-115-targets\"]}, \"mode_3\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 3, \"toughness\": 3}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"mode_3_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_4\": {\"effects\": [{\"kind\": \"fight\", \"op\": \"creature_power_damage\", \"source\": \"$target.0\", \"source_lki\": null, \"target\": \"$target.1\", \"target_must_be_creature\": true}], \"globally_distinct\": true, \"group_scope\": \"mode\", \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"id\": \"fighter\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, {\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count\": 1, \"id\": \"opponent\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"fixed-creature-power-damage\", \"fight\", \"cr-115-targets\", \"cr-120-damage\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"e55f8ded808cc6410def2b979dec49f97516c49f1b0ef82f5d59f350cdda6e43\", \"profile\": \"commander_review\", \"reachable\": [\"attachment.aura.simple_object\", \"attachment.aura.typed_restriction\", \"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"counter.removal.rule_generated\", \"damage.amount.positive\", \"damage.creature_power.fixed_interaction\", \"damage.result.battle_defense\", \"damage.result.creature_mark\", \"damage.result.multitype_permanent\", \"damage.result.planeswalker_loyalty\", \"damage.result.player_life\", \"permanent.transform.face_change\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"token.creation.defined_transforming\", \"token.creation.fixed_copy\", \"token.creation.fixed_definition\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"damage.amount.positive\", \"damage.creature_power.fixed_interaction\", \"damage.result.multitype_permanent\", \"target.revalidate_resolution\", \"token.creation.fixed_copy\", \"token.creation.fixed_definition\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s09 = parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(6, &n09).expect("fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1", &n09).expect("dispatch"), Some(W8Bulk2934Spec::FixedNonrepeatingModal8921e30d4c7a7dd7V1(ref d)) if d == &s09));
        let n10 = sample_payload("{\"card\": \"$target.0\", \"op\": \"bounce\"}");
        let s10 = parse_bounce_spec(6, &n10).expect("bounce");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "bounce", &n10).expect("dispatch"), Some(W8Bulk2934Spec::Bounce(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Cloudskate \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"54b2da72f1f67c698bb176aee0f9c3d26c4336d19ab48b0bcb8626e43f46cb94\", \"source_oracle_hash\": \"03e43ad243b8b19ba240f33bb09a9ad3a62c1ccf399c083504cfc7705e13be55\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"648e4072-b991-46fd-b057-1e807091dcdf:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s11 = parse_printed_keyword_list_v1_spec(6, &n11).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "printed-keyword-list-v1", &n11).expect("dispatch"), Some(W8Bulk2934Spec::PrintedKeywordListV1(ref d)) if d == &s11));
        let n12 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"public_player_permanent_counter_total\", \"maximum\": null, \"minimum\": null, \"queries\": [], \"require_all\": false, \"schema_version\": 2, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 1}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s12 = parse_modification_cast_cost_self_public_v1_spec(6, &n12).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "modification.cast-cost.self-public.v1", &n12).expect("dispatch"), Some(W8Bulk2934Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s13 = parse_damage_spec(6, &n13).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "damage", &n13).expect("dispatch"), Some(W8Bulk2934Spec::Damage(ref d)) if d == &s13));
        let n14 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"become_saddled\"}");
        let s14 = parse_become_saddled_spec(6, &n14).expect("become_saddled");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "become_saddled", &n14).expect("dispatch"), Some(W8Bulk2934Spec::BecomeSaddled(ref d)) if d == &s14));
        let n15 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s15 = parse_draw_spec(6, &n15).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "draw", &n15).expect("dispatch"), Some(W8Bulk2934Spec::Draw(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability_id\": \"static:front:n1:convoke\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.payment.convoke\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Collective Inferno \u{2014} Convoke\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\", \"typed_convoke_payment\", \"convoke\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"event\": \"cast.cost\", \"handler_id\": \"casting.payment.convoke.v1\", \"payment\": {\"kind\": \"convoke\", \"schema_version\": 1}, \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"070ba08b2e93e2345642db1b229a52114d22717ec1ec260de884127226ac08b5\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"4cf53f6f577dc7b8593e0bd7982444c462d6c58ff55b9ea21695a382e2eacfc6\", \"source_oracle_hash\": \"115f74553d473dc01344299cbf95654135abb9a0c2416e6202e7327abcf77eee\", \"source_rulings_hash\": \"d4af79c6819e191930a8bd0bd3c8bdeeddac23cadc51f3decfd36856257abe47\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"ordinary-convoke-payment-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:ordinary-convoke-payment-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"649e4969-71d4-434f-85b0-205ec2c6b24f:static:front:n1:convoke\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"cast.cost\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"070ba08b2e93e2345642db1b229a52114d22717ec1ec260de884127226ac08b5\", \"profile\": \"commander_review\", \"reachable\": [\"casting.payment.convoke\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.payment.convoke\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s16 = parse_ordinary_convoke_payment_v1_spec(6, &n16).expect("ordinary-convoke-payment-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ordinary-convoke-payment-v1", &n16).expect("dispatch"), Some(W8Bulk2934Spec::OrdinaryConvokePaymentV1(ref d)) if d == &s16));
        let n17 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"64a9a6b4-26b5-4d23-be86-85c54e9c4727:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"+1\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Up to one target creature gets -2/-1 until your next turn.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": 1, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"+1: Up to one target creature gets -2/-1 until your next turn.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"types_any\": [\"creature\"], \"up_to\": 1, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s17 = parse_activation_catalog_pinned_v1_spec(6, &n17).expect("activation.catalog.pinned.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "activation.catalog.pinned.v1", &n17).expect("dispatch"), Some(W8Bulk2934Spec::ActivationCatalogPinnedV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"cards\": \"$targets\", \"followup\": {\"outcome\": \"gain_one_per_creature\", \"schema_version\": 1, \"scope\": \"up_to_two\"}, \"maximum_targets\": 2, \"op\": \"exile_public_graveyard_targets\"}");
        let s18 = parse_exile_public_graveyard_targets_spec(6, &n18).expect("exile_public_graveyard_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "exile_public_graveyard_targets", &n18).expect("dispatch"), Some(W8Bulk2934Spec::ExilePublicGraveyardTargets(ref d)) if d == &s18));
        let n19 = sample_payload("{\"op\": \"reveal_colored_hand_then_effect\", \"player\": \"$controller\", \"reveal\": {\"color\": \"R\", \"result\": {\"effect\": {\"amount\": {\"coefficient\": 1, \"kind\": \"selected_hand_reveal_count\", \"schema_version\": 1}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}, \"kind\": \"colored_hand_result_template\", \"schema_version\": 1, \"target_schema\": {\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}}, \"schema_version\": 1}}");
        let s19 = parse_reveal_colored_hand_then_effect_spec(6, &n19).expect("reveal_colored_hand_then_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "reveal_colored_hand_then_effect", &n19).expect("dispatch"), Some(W8Bulk2934Spec::RevealColoredHandThenEffect(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": true, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{3}, Sacrifice this creature\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Coal Golem \u{2014} {3}, Sacrifice this creature: Add {R}{R}{R}.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_mana_ability\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{3}, Sacrifice this creature\", \"effect_text\": \"Add {R}{R}{R}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 3, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{3}, Sacrifice this creature: Add {R}{R}{R}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}, {\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"64b63847-27dd-469b-aad3-58e061f92817:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}, Sacrifice this creature\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Add {R}{R}{R}.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 3, \"U\": 0, \"W\": 0}}], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": true, \"mana_spend_restriction\": null, \"oracle_line\": \"{3}, Sacrifice this creature: Add {R}{R}{R}.\", \"sacrifice_source\": true, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"c0f2a15ef4d990b19090857af52a83d2b649e52f755ab04173ee8e9ba55fa4e3\", \"source_oracle_hash\": \"48c2376c0438f9116d6de8e26e020f3d3304c2ee908f5f823f153051af6d803e\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 44, \"line\": 1, \"start\": 0}, \"template_id\": \"activated-mana-fixed-output-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:activated-mana-fixed-output-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64b63847-27dd-469b-aad3-58e061f92817:ability:ab1\", \"source_span\": {\"end\": 44, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"mana.activated.fixed_output\", \"mana.activated.restricted_fixed_output\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s20 = parse_activated_mana_fixed_output_v1_spec(6, &n20).expect("activated-mana-fixed-output-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "activated-mana-fixed-output-v1", &n20).expect("dispatch"), Some(W8Bulk2934Spec::ActivatedManaFixedOutputV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"target.protection.hexproof_qualified\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"General Ferrous Rokiric \u{2014} Hexproof from monocolored\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"hexproof from monocolored\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"b0e440e63d9dd688f44227e70e620f52875ac7b826211faf0f1ab26b09c0f3cf\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"f118a67c8b94ef9c7d076034d7b54e9952c9c1d25d3ca0bc728f4712fa64d5dc\", \"source_oracle_hash\": \"8d1a07e4473a526211072adf88a80f0b32672181da4c69e8a04eec6234eb4646\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 25, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64c15098-f893-44f2-bf7f-162db8ab80e9:static:front:n1\", \"source_span\": {\"end\": 25, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"b0e440e63d9dd688f44227e70e620f52875ac7b826211faf0f1ab26b09c0f3cf\", \"profile\": \"commander_review\", \"reachable\": [\"target.prohibition.fixed_source_quality\", \"target.protection.hexproof_permanent\", \"target.protection.hexproof_qualified\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"target.protection.hexproof_qualified\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s21 = parse_printed_keyword_list_v1_64c15098_spec(6, &n21).expect("printed-keyword-list-v1__64c15098");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "printed-keyword-list-v1__64c15098", &n21).expect("dispatch"), Some(W8Bulk2934Spec::PrintedKeywordListV164c15098(ref d)) if d == &s21));
        let n22 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s22 = parse_ability_static_enchant_v1_spec(6, &n22).expect("ability.static.enchant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ability.static.enchant.v1", &n22).expect("dispatch"), Some(W8Bulk2934Spec::AbilityStaticEnchantV1(ref d)) if d == &s22));
        let n23 = sample_payload("{\"ability_id\": \"ability:catalog:front:ab3\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Citizen's Crowbar activated ability catalog\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab3\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 2, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"face_id\": \"front\", \"review_status\": \"generated_review_required\", \"source_oracle_hash\": \"ae0a8852441f0eb9a2ba5b5477f4510b45f49e0b50d1410279499c1e89b228d1\", \"source_rulings_hash\": \"059ad3ef0c57c7bfb046255baa652bd569650b041c0020b835490c917ac6cba6\", \"template_id\": \"activated-ability-catalog-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [], \"trust_level\": \"provisional\", \"version\": 1}, \"semantic_key\": \"64c7e03d-ba38-4979-8889-9bf0e7b8c66e:catalog:front:ability:ab3\", \"source_span\": null, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": null, \"zone_permissions\": []}");
        let s23 = parse_activated_ability_catalog_v1_spec(6, &n23).expect("activated-ability-catalog-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "activated-ability-catalog-v1", &n23).expect("dispatch"), Some(W8Bulk2934Spec::ActivatedAbilityCatalogV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"ability_id\": \"ability:ab1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"hand.reveal.colored_count_activation\", \"hand.reveal.colored_count_result\", \"stack.counter.controller_payment\", \"stack.counter.effect\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 1, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": true, \"text\": \"{2}{U}, {T}\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"op\": \"reveal_colored_hand_then_effect\", \"player\": \"$controller\", \"reveal\": {\"color\": \"U\", \"result\": {\"effect\": {\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": {\"coefficient\": 1, \"kind\": \"selected_hand_reveal_count\", \"schema_version\": 1}, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"player\": \"$target.current_controller.0\", \"schema_version\": 2, \"stack\": \"$target.0\"}, \"kind\": \"colored_hand_result_template\", \"schema_version\": 1, \"target_schema\": {\"categories\": [\"spell\"], \"count\": 1, \"source_exclusion\": true, \"zones\": [\"stack\"]}}, \"schema_version\": 1}}], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Brine Seer \u{2014} {2}{U}, {T}: Reveal any number of blue cards in your hand. Counter target spell unless its controller pays {1} for each card revealed this way.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"colored-hand-reveal-results\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab1\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"64c88c94-3a9d-4fd4-b58c-4d2167c2b8d5:ability:ab1\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{2}{U}, {T}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Reveal any number of blue cards in your hand. Counter target spell unless its controller pays {1} for each card revealed this way.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 1, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{2}{U}, {T}: Reveal any number of blue cards in your hand. Counter target spell unless its controller pays {1} for each card revealed this way.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": true, \"target_schema\": {\"categories\": [\"spell\"], \"count\": 1, \"source_exclusion\": true, \"zones\": [\"stack\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"72c1aff551dec475da5239059eaedc1f7f8ac829b0fd72dcdf13fcda80dfcd59\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"617fcc11ffe8e9bc4595c8db2bf3e8ae289f0dcff22613e33d4e9f0d452622ca\", \"source_oracle_hash\": \"bd4f4bf5688cf83d3719b5863635f4f17c4e912c5ec0a3a21ff528f9c2ea6fce\", \"source_rulings_hash\": \"c5726275a69fcefdc7da694548936e00d3a6277e29057594f36a5c94a88963fc\", \"source_span\": {\"end\": 143, \"line\": 1, \"start\": 0}, \"template_id\": \"colored-hand-reveal-result-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:colored-hand-reveal-result-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64c88c94-3a9d-4fd4-b58c-4d2167c2b8d5:ability:ab1\", \"source_span\": {\"end\": 143, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"categories\": [\"spell\"], \"count\": 1, \"source_exclusion\": true, \"zones\": [\"stack\"]}, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"72c1aff551dec475da5239059eaedc1f7f8ac829b0fd72dcdf13fcda80dfcd59\", \"profile\": \"commander_review\", \"reachable\": [\"effect.choice.optional_fixed_mana_payment\", \"hand.reveal.colored_count_activation\", \"hand.reveal.colored_count_result\", \"stack.counter.controller_payment\", \"stack.counter.effect\", \"stack.counter.prohibition.intrinsic\", \"target.revalidate_resolution\", \"trigger.event.normalized_zone_change\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"hand.reveal.colored_count_activation\", \"hand.reveal.colored_count_result\", \"stack.counter.controller_payment\", \"stack.counter.effect\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s24 = parse_colored_hand_reveal_result_v1_spec(6, &n24).expect("colored-hand-reveal-result-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "colored-hand-reveal-result-v1", &n24).expect("dispatch"), Some(W8Bulk2934Spec::ColoredHandRevealResultV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"attacker_controller\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}, \"op\": \"attached_attacker_opponent_pump_or_controller_loss\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s25 = parse_attached_attacker_opponent_pump_or_controller_loss_spec(6, &n25).expect("attached_attacker_opponent_pump_or_controller_loss");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "attached_attacker_opponent_pump_or_controller_loss", &n25).expect("dispatch"), Some(W8Bulk2934Spec::AttachedAttackerOpponentPumpOrControllerLoss(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [], \"power\": 3, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"any_graveyard_count_at_least\", \"fact_parameter\": \"10\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}");
        let s26 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n26).expect("continuous.characteristics.fixed-public-state.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "continuous.characteristics.fixed-public-state.v1", &n26).expect("dispatch"), Some(W8Bulk2934Spec::ContinuousCharacteristicsFixedPublicStateV1(ref d)) if d == &s26));
        let n27 = sample_payload("{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"creature\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 3, \"quantity\": null, \"quantity_power\": 0, \"quantity_toughness\": 0, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 1, \"type_operations\": []}, \"schema_version\": 1}");
        let s27 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n27).expect("continuous.attached.fixed-characteristics.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "continuous.attached.fixed-characteristics.v1", &n27).expect("dispatch"), Some(W8Bulk2934Spec::ContinuousAttachedFixedCharacteristicsV1(ref d)) if d == &s27));
        let n28 = sample_payload("{\"designation\": \"creature_type\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-designation.v1\", \"schema_version\": 1}");
        let s28 = parse_replacement_zone_entry_designation_v1_spec(6, &n28).expect("replacement.zone.entry-designation.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "replacement.zone.entry-designation.v1", &n28).expect("dispatch"), Some(W8Bulk2934Spec::ReplacementZoneEntryDesignationV1(ref d)) if d == &s28));
        let n29 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"all\"], \"capability_dependencies\": [\"zone.entry.mardu_jeskai_designation\", \"zone.entry.public_designation\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Windcrag Siege \u{2014} As this enchantment enters, choose Mardu or Jeskai.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"runtime_static_handler\", \"current_ability_fragment_required\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"designation\": \"mardu_jeskai_faction\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.entry-designation.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"d2bae5b7d3969f552c3eb059e7d2e4d6397585ba3ca0d34b6ccef218be0ab998\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"d868d0af22fe4090fcaca385408ada8b14d0ec6d58fe96a2deb21928e6465af9\", \"source_oracle_hash\": \"51d26b68e350b6e7aa9d8b40f358ed04b192a07b74e010439b2d1ee54c7e710f\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 51, \"line\": 1, \"start\": 0}, \"template_id\": \"intrinsic-entry-faction-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:intrinsic-entry-faction-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64df560a-905f-45d1-bc70-14d99e3112d3:static:front:n1\", \"source_span\": {\"end\": 51, \"line\": 1, \"start\": 0}, \"static_effects\": [{\"effect_nodes\": []}], \"targets\": null, \"timing_permissions\": {\"event\": \"zone.change\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"d2bae5b7d3969f552c3eb059e7d2e4d6397585ba3ca0d34b6ccef218be0ab998\", \"profile\": \"commander_review\", \"reachable\": [\"zone.entry.mardu_jeskai_designation\", \"zone.entry.public_designation\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"zone.entry.mardu_jeskai_designation\", \"zone.entry.public_designation\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s29 = parse_intrinsic_entry_faction_v1_spec(6, &n29).expect("intrinsic-entry-faction-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "intrinsic-entry-faction-v1", &n29).expect("dispatch"), Some(W8Bulk2934Spec::IntrinsicEntryFactionV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.lifecycle.airbend_exile_incarnation\", \"choice.modal.fixed_one\", \"keyword_action.airbend_modal_controlled_creature\", \"permanent.destroy.effect\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"zone.change.destination_replacement\", \"zone.move.fixed_public_set\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Airbender's Reversal\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"categories\": [\"permanent\"], \"combat_state\": \"attacking\", \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"mechanics\": [\"destroy\", \"cr-115-targets\"], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"effects\": [{\"airbend_selected_permanents\": 5, \"cards\": \"$targets\", \"op\": \"exile_all\"}], \"mechanics\": [\"cr-115-targets\"], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-choose-one-modal-spell\", \"destroy\", \"cr-115-targets\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0599bcd07b605e0d7935f0cba77d9ad64a92a10cdadcd0138e2d72915c58085a\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"653a219ec5ce22a565349e51550bd72a93b3de4ae20298533d1e4a46339583c2\", \"source_oracle_hash\": \"2d2b910c11fa72b13d341fdd5c5a12637a4f4444375aaa22a22cdf4d192d7a72\", \"source_rulings_hash\": \"6c5069823b77bbdc19468f7c3a13fc0ef6c51e5c30d9a848f1536322ec5ba5a0\", \"source_span\": {\"end\": 176, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-choose-one-modal-5be0dd76fec5f49d-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-choose-one-modal-5be0dd76fec5f49d-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64e3791b-de99-4eed-af49-cbec218c28aa:spell:front\", \"source_span\": {\"end\": 176, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"mode_count\": 1, \"modes\": {\"mode_1\": {\"categories\": [\"permanent\"], \"combat_state\": \"attacking\", \"count\": 1, \"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"mechanics\": [\"destroy\", \"cr-115-targets\"], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"mode_2\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"effects\": [{\"airbend_selected_permanents\": 5, \"cards\": \"$targets\", \"op\": \"exile_all\"}], \"mechanics\": [\"cr-115-targets\"], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0599bcd07b605e0d7935f0cba77d9ad64a92a10cdadcd0138e2d72915c58085a\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"casting.additional_cost.zone_change.fixed_discard\", \"casting.additional_cost.zone_change.fixed_exile\", \"casting.lifecycle.airbend_exile_incarnation\", \"casting.lifecycle.fixed_public\", \"casting.lifecycle.fixed_zone_cast\", \"casting.permission.one_shot_exile_without_mana\", \"choice.modal.fixed_one\", \"combat.attack.haste\", \"continuous.resolution.fixed_keyword_until_control_change\", \"continuous.resolution.fixed_keyword_zone_object\", \"counter.placement.quantity_replacement\", \"counter.removal.rule_generated\", \"keyword_action.airbend_modal_controlled_creature\", \"permanent.destroy.effect\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"trigger.event.normalized_spell_cast\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\", \"variant.commander.zone_return\", \"zone.change.destination_replacement\", \"zone.move.fixed_public_set\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.lifecycle.airbend_exile_incarnation\", \"choice.modal.fixed_one\", \"keyword_action.airbend_modal_controlled_creature\", \"permanent.destroy.effect\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"zone.change.destination_replacement\", \"zone.move.fixed_public_set\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s30 = parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(6, &n30).expect("fixed-choose-one-modal-5be0dd76fec5f49d-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "fixed-choose-one-modal-5be0dd76fec5f49d-v1", &n30).expect("dispatch"), Some(W8Bulk2934Spec::FixedChooseOneModal5be0dd76fec5f49dV1(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"ability_id\": \"ability:ab2\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.selected_zone_change.fixed\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"choices\": [{\"k\": \"sacrifice_one\", \"n\": 1, \"predicate_union\": {\"predicates\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": \"$source\", \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [\"treasure\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}], \"schema_version\": 3}, \"q\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"z\": \"battlefield\"}], \"complex_symbols\": [], \"discard_source\": false, \"energy_payment\": 0, \"exile_source\": false, \"life_payment\": 0, \"loyalty_delta\": null, \"mana\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"sacrifice_source\": false, \"source_counter_removal_cost\": null, \"tap_source\": false, \"text\": \"{1}{B}, Sacrifice another creature or a Treasure\", \"uncompiled_costs\": [], \"untap_source\": false}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"face_id\": \"front\", \"kind\": \"activated\", \"label\": \"Skullport Merchant \u{2014} {1}{B}, Sacrifice another creature or a Treasure: Draw a card.\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"cr-121-drawing-a-card\"], \"destination\": null, \"event_condition\": null, \"handlers\": [{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"64ed5c35-8185-4e68-8028-b7b632ef5828:ability:ab2\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 1, \"kind\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"predicate_union\": {\"predicates\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": \"$source\", \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [\"treasure\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}], \"schema_version\": 3}, \"zone\": \"battlefield\"}], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{1}{B}, Sacrifice another creature or a Treasure\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Draw a card.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"{1}{B}, Sacrifice another creature or a Treasure: Draw a card.\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": false, \"tap_source\": false, \"target_schema\": null, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"046845379a50e34fb90c15be87604dcc9d0632121239d434a110893414652b15\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3d860858e79a257ab26036750493e280ce6d1d32634a67898d282bdc935e97bc\", \"source_oracle_hash\": \"eb6d14c394ea5a7ea68491af22c2f133a0bb4e5ff2bb5701d124d5c0f0a78d0c\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 194, \"line\": 2, \"start\": 132}, \"template_id\": \"draw-controller-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:draw-controller-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64ed5c35-8185-4e68-8028-b7b632ef5828:ability:ab2\", \"source_span\": {\"end\": 194, \"line\": 2, \"start\": 132}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"activate\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"046845379a50e34fb90c15be87604dcc9d0632121239d434a110893414652b15\", \"profile\": \"commander_review\", \"reachable\": [\"activation.selected_zone_change.fixed\", \"trigger.event.normalized_zone_change\", \"zone.change.destination_replacement\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.selected_zone_change.fixed\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s31 = parse_draw_controller_v1_spec(6, &n31).expect("draw-controller-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "draw-controller-v1", &n31).expect("dispatch"), Some(W8Bulk2934Spec::DrawControllerV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"condition.player.opponent_greater_metric\", \"life.change.effect\", \"resolution.effect.public_condition\", \"resolution.effect_program.closed_components\", \"resolution.effect_program.sequential_public_conditions\", \"token.creation.fixed_definition\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"opponent_has_greater_metric\", \"fact_parameter\": \"life\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"effects\": [{\"delta\": 6, \"op\": \"life\", \"player\": \"$controller\"}], \"mechanic_ids\": [\"cr-119-life\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": []}, {\"condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"opponent_has_greater_metric\", \"fact_parameter\": \"creature_count\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"effects\": [{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Soldier\"}, \"controller\": \"$controller\", \"name\": \"Soldier Token\", \"op\": \"create_token\", \"quantity\": 3}], \"mechanic_ids\": [\"cr-111-tokens\"], \"op\": \"apply_if_public_condition\", \"player\": \"$controller\", \"prefix_mechanic_ids\": []}], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Timely Reinforcements\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"closed-effect-program\", \"sequential-public-conditions\", \"fixed-resolution-public-condition\", \"cr-119-life\", \"cr-111-tokens\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"3fafcc2fe6e5b8b1df1f54069ffac8d1344f6263c356b09f2c10061291efc730\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"55c2f892d72df231737f7f496a7fb6b87f8f9b4c0bf8ac5b413d10c98e341de8\", \"source_oracle_hash\": \"c8ad68c2913d30c5bd2c2bb16a357e725c3823eceeb37917421321e0826df21b\", \"source_rulings_hash\": \"c90a8d7dae927d871b6a3f57d39a96b1f2f56c38fa2aa2a97a8c35a84fa5e63b\", \"source_span\": {\"end\": 153, \"line\": 1, \"start\": 0}, \"template_id\": \"sequential-public-condition-program-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:sequential-public-condition-program-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"64f4f0ed-e924-459e-86a4-8202fae6ef3e:spell:front\", \"source_span\": {\"end\": 153, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"3fafcc2fe6e5b8b1df1f54069ffac8d1344f6263c356b09f2c10061291efc730\", \"profile\": \"commander_review\", \"reachable\": [\"condition.player.opponent_greater_metric\", \"continuous.characteristics.fixed_public_state\", \"life.change.effect\", \"resolution.effect.public_condition\", \"resolution.effect_program.closed_components\", \"resolution.effect_program.sequential_public_conditions\", \"state_query.permanent.public_state_predicate\", \"token.creation.fixed_definition\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"condition.player.opponent_greater_metric\", \"life.change.effect\", \"resolution.effect.public_condition\", \"resolution.effect_program.closed_components\", \"resolution.effect_program.sequential_public_conditions\", \"token.creation.fixed_definition\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s32 = parse_sequential_public_condition_program_v1_spec(6, &n32).expect("sequential-public-condition-program-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "sequential-public-condition-program-v1", &n32).expect("dispatch"), Some(W8Bulk2934Spec::SequentialPublicConditionProgramV1(ref d)) if d == &s32));
        let n33 = sample_payload("{\"delta\": 5, \"op\": \"life\", \"player\": \"$controller\"}");
        let s33 = parse_life_spec(6, &n33).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "life", &n33).expect("dispatch"), Some(W8Bulk2934Spec::Life(ref d)) if d == &s33));
        let n34 = sample_payload("{\"amount\": 4, \"counter_name\": \"time\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.self-entry-counter.v1\", \"optional\": false, \"rule_id\": \"702.63a\", \"schema_version\": 1}");
        let s34 = parse_replacement_zone_self_entry_counter_v1_spec(6, &n34).expect("replacement.zone.self-entry-counter.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "replacement.zone.self-entry-counter.v1", &n34).expect("dispatch"), Some(W8Bulk2934Spec::ReplacementZoneSelfEntryCounterV1(ref d)) if d == &s34));
        let n35 = sample_payload("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}");
        let s35 = parse_self_zone_move_spec(6, &n35).expect("self_zone_move");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "self_zone_move", &n35).expect("dispatch"), Some(W8Bulk2934Spec::SelfZoneMove(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}");
        let s36 = parse_reanimate_spec(6, &n36).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "reanimate", &n36).expect("dispatch"), Some(W8Bulk2934Spec::Reanimate(ref d)) if d == &s36));
        let n37 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"trigger_multiplier\", \"value\": {\"predicate\": \"typed_source_event\", \"rule\": \"creature_attacks\", \"schema_version\": 2, \"subtype\": null}}, \"handler_id\": \"ability.static.trigger-participation.v2\", \"schema_version\": 1}");
        let s37 = parse_ability_static_trigger_participation_v2_spec(6, &n37).expect("ability.static.trigger-participation.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ability.static.trigger-participation.v2", &n37).expect("dispatch"), Some(W8Bulk2934Spec::AbilityStaticTriggerParticipationV2(ref d)) if d == &s37));
        let n38 = sample_payload("{\"condition\": {\"affected_player_relation\": \"source_controller\", \"requires_controlled_creature\": false}, \"event\": \"damage.results\", \"handler_id\": \"replacement.damage.result.controller_life_floor.v2\", \"modification\": {\"minimum_life\": 1}, \"schema_version\": 2}");
        let s38 = parse_replacement_damage_result_controller_life_floor_v2_spec(6, &n38).expect("replacement.damage.result.controller_life_floor.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "replacement.damage.result.controller_life_floor.v2", &n38).expect("dispatch"), Some(W8Bulk2934Spec::ReplacementDamageResultControllerLifeFloorV2(ref d)) if d == &s38));
        let n39 = sample_payload("{\"amount\": 2, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s39 = parse_place_counters_spec(6, &n39).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "place_counters", &n39).expect("dispatch"), Some(W8Bulk2934Spec::PlaceCounters(ref d)) if d == &s39));
        let n40 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {R}. If that mana is spent on a Dragon creature spell, it gains haste until end of turn.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {R}. If that mana is spent on a Dragon creature spell, it gains haste until end of turn.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-spend-rule-v2|dragon_creature_temporary_haste\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.spend-rule.v4\", \"schema_version\": 4}");
        let s40 = parse_ability_activated_mana_spend_rule_v4_spec(6, &n40).expect("ability.activated.mana.spend-rule.v4");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ability.activated.mana.spend-rule.v4", &n40).expect("dispatch"), Some(W8Bulk2934Spec::AbilityActivatedManaSpendRuleV4(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"all_creature_types_characteristic_definition\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.all-creature-types-characteristic-definition.v1\", \"schema_version\": 1}");
        let s41 = parse_ability_static_all_creature_types_characteristic_definition_v1_spec(6, &n41).expect("ability.static.all-creature-types-characteristic-definition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "ability.static.all-creature-types-characteristic-definition.v1", &n41).expect("dispatch"), Some(W8Bulk2934Spec::AbilityStaticAllCreatureTypesCharacteristicDefinitionV1(ref d)) if d == &s41));
        let n42 = sample_payload("{\"counter\": \"+1/+1\", \"minimum\": 3, \"observed\": \"$event.counter_threshold_count\", \"op\": \"sacrifice_source_if_event_counter_threshold\", \"player\": \"$controller\", \"schema_version\": 1, \"source\": \"$source.zone_object\"}");
        let s42 = parse_sacrifice_source_if_event_counter_threshold_spec(6, &n42).expect("sacrifice_source_if_event_counter_threshold");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "sacrifice_source_if_event_counter_threshold", &n42).expect("dispatch"), Some(W8Bulk2934Spec::SacrificeSourceIfEventCounterThreshold(ref d)) if d == &s42));
        let n43 = sample_payload("{\"op\": \"become_monarch\", \"player\": \"$controller\"}");
        let s43 = parse_become_monarch_spec(6, &n43).expect("become_monarch");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "become_monarch", &n43).expect("dispatch"), Some(W8Bulk2934Spec::BecomeMonarch(ref d)) if d == &s43));
        let n44 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.conditional-creature-type-removal.v1\", \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"source_paid_impending_with_time_counter\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}}");
        let s44 = parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(6, &n44).expect("continuous.characteristics.conditional-creature-type-removal.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "continuous.characteristics.conditional-creature-type-removal.v1", &n44).expect("dispatch"), Some(W8Bulk2934Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ref d)) if d == &s44));
        let n45 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"continuous.resolution.fixed_target_card_type_addition\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": [0, 1]}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [{\"card\": \"$target.0\", \"characteristics\": {\"card_type\": \"Artifact\", \"duration\": \"until_end_of_turn\", \"power\": 0, \"toughness\": 0}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 20}, {\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Argent Mutation\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"cr-611-continuous-effects\", \"cr-115-targets\", \"fixed-target-card-type-addition\", \"cr-121-drawing-a-card\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"950606d6794bc9f16b5886e1c696549784f1a0349dc9cca2acf53ad29c0b249e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"components\": [{\"capability_dependencies\": [\"continuous.resolution.fixed_target_card_type_addition\", \"target.revalidate_resolution\"], \"cost_schema\": null, \"coverage\": [\"cr-611-continuous-effects\", \"cr-115-targets\", \"fixed-target-card-type-addition\"], \"effect_count\": 1, \"event_condition\": null, \"source_span\": {\"end\": 86, \"line\": 1, \"start\": 0}, \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"zones\": [\"battlefield\"]}, \"template_id\": \"fixed-target-card-type-addition-v1\"}, {\"capability_dependencies\": [\"zone.draw.library_to_hand\"], \"cost_schema\": null, \"coverage\": [\"cr-121-drawing-a-card\"], \"effect_count\": 1, \"event_condition\": null, \"source_span\": {\"end\": 99, \"line\": 2, \"start\": 87}, \"target_schema\": null, \"template_id\": \"draw-controller-v1\"}], \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"497e5ee18b787c14447c864b70bc37ed70f577d31711b4e23c12e3f6b61351dc\", \"source_oracle_hash\": \"45eaaf4be7fe0a62b38237d08be0ff051a5b64d15e463bea0b29e4b34f9e24bc\", \"source_rulings_hash\": \"c8e9e33f8b406d5c35c4c1d5abf22b971397ea2e45c33bc0e10c53e34ce09187\", \"source_span\": {\"end\": 99, \"line\": 1, \"start\": 0}, \"source_spans\": [{\"end\": 86, \"line\": 1, \"start\": 0}, {\"end\": 99, \"line\": 2, \"start\": 87}], \"template_id\": \"composed-spell-effect-sequence-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-target-card-type-addition-v1\", \"oracle_template:draw-controller-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"652ef093-06e9-4bf1-b9cf-950fe043b319:spell:front\", \"source_span\": {\"end\": 99, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"categories\": [\"permanent\"], \"count\": 1, \"zones\": [\"battlefield\"]}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"950606d6794bc9f16b5886e1c696549784f1a0349dc9cca2acf53ad29c0b249e\", \"profile\": \"commander_review\", \"reachable\": [\"continuous.resolution.fixed_target_card_type_addition\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"continuous.resolution.fixed_target_card_type_addition\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s45 = parse_composed_spell_effect_sequence_v1_spec(6, &n45).expect("composed-spell-effect-sequence-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_34(6, "composed-spell-effect-sequence-v1", &n45).expect("dispatch"), Some(W8Bulk2934Spec::ComposedSpellEffectSequenceV1(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"declared_pair_strike\": 1, \"keyword\": \"First strike\", \"op\": \"apply_source_characteristics_until_end_of_turn\"}");
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_34(5, "apply_source_characteristics_until_end_of_turn", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("declared_pair_strike");
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_34(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
