//! W8_HOOKLIST:
//! Additive Wave 8Y-11 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 30)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `e` or `f`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_11_bulk_2_9_30.json`).
//!
//! Covered families (45 total):
//!  1. `fixed-typed-effect-spell-cast-trigger-v1` (`FixedTypedEffectSpellCastTriggerV1Spec`) — Cosmogrand Zenith (e2cd65f6-7cbc-497c-bdc9-698ff17da31e)
//!  2. `delayed_trigger__e2d21635` (`DelayedTriggerE2d21635Spec`) — Flamehold Grappler (e2d21635-182f-4ebf-a6f5-d4c1fd7f9705)
//!  3. `p2_b6_39_fertilids_favor` (`P2B639FertilidsFavorSpec`) — Fertilid's Favor (e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60)
//!  4. `mill` (`MillSpec`) — Traumatize (e2ea7d01-6564-4a7f-b935-49a5e3978dac)
//!  5. `continuous.characteristics.chosen-designation.v1` (`ContinuousCharacteristicsChosenDesignationV1Spec`) — Obelisk of Urd (e2ef3a24-9e78-47fc-9192-049aa0ddb7a0)
//!  6. `choose_damage_source__e2f73743` (`ChooseDamageSourceE2f73743Spec`) — Pilgrim of Virtue (e2f73743-95e7-4f03-9b98-5ab5ebc4b724)
//!  7. `ability.activated.mana.selected-cost.v3__e2f98813` (`AbilityActivatedManaSelectedCostV3E2f98813Spec`) — Jaspera Sentinel (e2f98813-4f39-4135-b05b-407e9eb797f6)
//!  8. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Morkrut Banshee (e2fe1847-4003-41c5-a64b-03afd888b81e)
//!  9. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Rehearsed Debater (e30ccf07-0969-4e81-ba43-c50a2ff9c040)
//!  10. `create_token` (`CreateTokenSpec`) — Hallowed Haunting (e310ab58-180e-4840-bc8d-9f9b06f1b478)
//!  11. `delayed_trigger__e31235f0` (`DelayedTriggerE31235f0Spec`) — Overpowering Attack (e31235f0-1f25-4158-b46e-cacde2f58b7e)
//!  12. `regenerate` (`RegenerateSpec`) — Mending Touch (e3172ac0-213c-4da4-8b7a-8f84bc237cde)
//!  13. `ability.activated.mana.public-quantity.v1__e3174070` (`AbilityActivatedManaPublicQuantityV1E3174070Spec`) — Soldevi Adnate (e3174070-542f-429e-9149-b572f6614537)
//!  14. `ability.activated.mana.selected-cost.v3__e31808bb` (`AbilityActivatedManaSelectedCostV3E31808bbSpec`) — The Cabbage Merchant (e31808bb-fb6e-487b-a973-db44961c84ee)
//!  15. `place_counters__e3191093` (`PlaceCountersE3191093Spec`) — Bannerhide Krushok (e3191093-1aaa-4002-a603-7c8d132b6a31)
//!  16. `prevention.damage.all.v1` (`PreventionDamageAllV1Spec`) — Wall of Putrid Flesh (e31d4be7-cd24-4287-b8ca-66f8612731a6)
//!  17. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) — Bast, Panther Goddess (e3233686-7703-460c-80ee-8cd37b3014ff)
//!  18. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) — Game Over (e326b5a1-f8ce-471b-8663-ec1ba649b24f)
//!  19. `exile_all` (`ExileAllSpec`) — Avatar's Wrath (e3431dae-969c-4896-9f9e-a80e7bec4bdf)
//!  20. `casting.lifecycle.fixed-public.v1` (`CastingLifecycleFixedPublicV1Spec`) — Throes of Chaos (e3444fcf-70ed-4d6e-aea9-030af15cad56)
//!  21. `adjust_each_counter_kind_on_target` (`AdjustEachCounterKindOnTargetSpec`) — Dramatist's Puppet (e3473ed5-f2b2-4a41-aed9-ee37caa9d7be)
//!  22. `choose_cards_apnap` (`ChooseCardsApnapSpec`) — Stunted Growth (e3480c8f-15ad-451b-bb34-b129805569e1)
//!  23. `place_counters__e349be42` (`PlaceCountersE349be42Spec`) — Marauding Mako (e349be42-5f14-44a9-9608-281985c10e2d)
//!  24. `opponent_choose_lone_blocker` (`OpponentChooseLoneBlockerSpec`) — Eunuchs' Intrigues (e34f8aae-bf55-4bba-9524-c841591bb14b)
//!  25. `opponent_total_mana_exile_only_scan` (`OpponentTotalManaExileOnlyScanSpec`) — Tasha's Hideous Laughter (e352f5b9-6406-4914-bc79-f24608be6bc9)
//!  26. `damage` (`DamageSpec`) — Goblin Javelineer (e35c8206-98d0-44ab-8770-823a5ff7ab72)
//!  27. `fixed_self_counter_keyword_action__e36a92be` (`FixedSelfCounterKeywordActionE36a92beSpec`) — Parallax Tide (e36a92be-537d-4a63-858a-afaab064fbf7)
//!  28. `fixed-permanent-additional-cost-v1` (`FixedPermanentAdditionalCostV1Spec`) — Titania, Rugged Rumbler (e380e37d-926b-4a4b-a275-7844bf4956d5)
//!  29. `counter_stack_target` (`CounterStackTargetSpec`) — Unwind (e38b8ecb-e7ae-474d-b6a4-29cc1aa8ccd9)
//!  30. `offer_optional_effect__e3955573` (`OfferOptionalEffectE3955573Spec`) — Hammer of Nazahn (e3955573-3db5-490e-903e-65e0172a9202)
//!  31. `ability.static.flash.v1` (`AbilityStaticFlashV1Spec`) — Vexilus Praetor (e3a65df1-ba3a-4635-a321-8cab9a1f0740)
//!  32. `place_counters__e3aa16cf` (`PlaceCountersE3aa16cfSpec`) — Gyre Sage (e3aa16cf-079b-4737-9ffd-7bfdffef0cb2)
//!  33. `choose_damage_source__e3b22777` (`ChooseDamageSourceE3b22777Spec`) — Healing Grace (e3b22777-4d5b-4f6c-a339-24d204bd007e)
//!  34. `continuous.characteristics.fixed-query-grant.v1` (`ContinuousCharacteristicsFixedQueryGrantV1Spec`) — Dinosaurs on a Spaceship (e3b4314b-e7a2-449a-af5a-817c8260adf1)
//!  35. `draw__e3b70a85` (`DrawE3b70a85Spec`) — Attuma, Atlantean Warlord (e3b70a85-4296-411f-a673-7992b0c8a9aa)
//!  36. `offer_optional_effect__e3b9c9e3` (`OfferOptionalEffectE3b9c9e3Spec`) — Riddlesmith (e3b9c9e3-5a35-4dd2-ab17-d1b6a140b185)
//!  37. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Force of Nature (e3c4c27d-f263-4c69-a4fe-2928136ff68b)
//!  38. `fixed_self_counter_keyword_action__e3c8cdf7` (`FixedSelfCounterKeywordActionE3c8cdf7Spec`) — Fleecemane Lion (e3c8cdf7-a26a-45eb-9498-99b618cfba99)
//!  39. `ability.trigger.ward.fixed-blight.v1` (`AbilityTriggerWardFixedBlightV1Spec`) — Auntie Ool, Cursewretch (e3cd53c1-86bd-4177-adb0-a1fa693b44c6)
//!  40. `lose_life` (`LoseLifeSpec`) — Mage Hunter (e3d2df4d-8c79-4391-bc4e-69325958a5be)
//!  41. `draw__e3d7cea4` (`DrawE3d7cea4Spec`) — Edgewall Innkeeper (e3d7cea4-0d4c-4320-966d-17ef69b5e433)
//!  42. `suspect_permanent` (`SuspectPermanentSpec`) — Barbed Servitor (e3d82066-d8b9-47bf-8821-1370c506970b)
//!  43. `ability.activated.mana.public-quantity.v1__e3e255e0` (`AbilityActivatedManaPublicQuantityV1E3e255e0Spec`) — Heronblade Elite (e3e255e0-ab04-4488-bdc1-bb1542f51e16)
//!  44. `modification.activation-cost.fixed-generic.v1` (`ModificationActivationCostFixedGenericV1Spec`) — Auriok Steelshaper (e3ee8b0e-9bdc-4b9a-b4f9-59189dd6a80d)
//!  45. `place_counters__e3f0a2a6` (`PlaceCountersE3f0a2a6Spec`) — Molly Hayes, Runaway (e3f0a2a6-7a42-46bc-9736-d0f6a0ce0b37)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_30;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_30_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_30::dispatch_w8_bulk_2_9_30`
//!      (or directly to `super::w8_bulk_2_9_30::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_30_SCHEMA_VERSION: u16 = 6;

const K01_FIXED_TYPED_EFFECT_SPELL_CAST_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K02_DELAYED_TRIGGER_E2D21635_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K03_P2_B6_39_FERTILIDS_FAVOR_EXACT_KEYS: &[&str] = &["op", "p2_b6_39_version", "player"];
const K04_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K05_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS: &[&str] = &["body", "designation", "event", "handler_id", "schema_version"];
const K06_CHOOSE_DAMAGE_SOURCE_E2F73743_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K07_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E2F98813_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K08_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K10_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K11_DELAYED_TRIGGER_E31235F0_EXACT_KEYS: &[&str] = &["fixed_combats_after_main", "op"];
const K12_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K13_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3174070_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K14_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E31808BB_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K15_PLACE_COUNTERS_E3191093_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K16_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K17_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K18_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K19_EXILE_ALL_EXACT_KEYS: &[&str] = &["airbend_other_creatures", "op"];
const K20_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "lifecycle", "requires_complete_card_program", "schema_version"];
const K21_ADJUST_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];
const K22_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const K23_PLACE_COUNTERS_E349BE42_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K24_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS: &[&str] = &["op", "opponent_choose_lone_blocker_version", "player", "restriction"];
const K25_OPPONENT_TOTAL_MANA_EXILE_ONLY_SCAN_EXACT_KEYS: &[&str] = &["minimum_total", "op", "player", "schema_version", "scope"];
const K26_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K27_FIXED_SELF_COUNTER_KEYWORD_ACTION_E36A92BE_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K28_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K29_COUNTER_STACK_TARGET_EXACT_KEYS: &[&str] = &["op", "stack"];
const K30_OFFER_OPTIONAL_EFFECT_E3955573_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K31_ABILITY_STATIC_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K32_PLACE_COUNTERS_E3AA16CF_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K33_CHOOSE_DAMAGE_SOURCE_E3B22777_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K34_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K35_DRAW_E3B70A85_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K36_OFFER_OPTIONAL_EFFECT_E3B9C9E3_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K37_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "declined_effects", "effects", "op", "payment", "player", "schema_version"];
const K38_FIXED_SELF_COUNTER_KEYWORD_ACTION_E3C8CDF7_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K39_ABILITY_TRIGGER_WARD_FIXED_BLIGHT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K40_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K41_DRAW_E3D7CEA4_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K42_SUSPECT_PERMANENT_EXACT_KEYS: &[&str] = &["card", "op"];
const K43_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3E255E0_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K44_MODIFICATION_ACTIVATION_COST_FIXED_GENERIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K45_PLACE_COUNTERS_E3F0A2A6_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionEffectsItemCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionCreateTokenEffect {
    pub characteristics: FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionEffectsItemCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionEffectsItem {
    CreateToken(FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionCreateTokenEffect),
    PlaceCountersOnSet(FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItem),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinition {
    pub effects: Vec<FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinitionEffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecModesItem {
    pub definition: FixedTypedEffectSpellCastTriggerV1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecRuntimeEventCondition {
    pub all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecRuntimeProvenance {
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
    pub source_span: FixedTypedEffectSpellCastTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectSpellCastTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectSpellCastTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1EffectsItemCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1EffectsItem {
    pub characteristics: FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1EffectsItemCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1 {
    pub effects: Vec<FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItemSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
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
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItemSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItemSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItem {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub set: FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItemSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2 {
    pub effects: Vec<FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargetsModes {
    pub mode_1: FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode1,
    pub mode_2: FixedTypedEffectSpellCastTriggerV1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedTypedEffectSpellCastTriggerV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTriggersItemCondition {
    pub all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTriggersItem {
    pub condition: FixedTypedEffectSpellCastTriggerV1SpecTriggersItemCondition,
    pub effect_nodes: Vec<Value>,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSpellCastTriggerV1SpecTrustClosure {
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
pub struct FixedTypedEffectSpellCastTriggerV1Spec {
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
    pub modes: Vec<FixedTypedEffectSpellCastTriggerV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectSpellCastTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectSpellCastTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedTypedEffectSpellCastTriggerV1SpecTargets,
    pub timing_permissions: FixedTypedEffectSpellCastTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectSpellCastTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectSpellCastTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerE2d21635SpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerE2d21635Spec {
    pub controller: String,
    pub next_cast_copy: DelayedTriggerE2d21635SpecNextCastCopy,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B639FertilidsFavorSpec {
    pub op: String,
    pub p2_b6_39_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpecCount {
    pub divisor: i64,
    pub kind: String,
    pub rounding: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: MillSpecCount,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyConditionPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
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
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousCharacteristicsChosenDesignationV1SpecBodyConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyModifier {
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBody {
    pub condition: ContinuousCharacteristicsChosenDesignationV1SpecBodyCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsChosenDesignationV1SpecBodyModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1Spec {
    pub body: ContinuousCharacteristicsChosenDesignationV1SpecBody,
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE2f73743SpecShield {
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE2f73743SpecSourcePredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<String>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE2f73743Spec {
    pub op: String,
    pub prompt: String,
    pub shield: ChooseDamageSourceE2f73743SpecShield,
    pub source_predicate: ChooseDamageSourceE2f73743SpecSourcePredicate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityChoicesItemPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: String,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: bool,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityChoicesItemPredicate,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813SpecAbility {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaSelectedCostV3E2f98813SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E2f98813Spec {
    pub ability: AbilityActivatedManaSelectedCostV3E2f98813SpecAbility,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristicsAbilityFragmentsItemValueQuantityQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristicsAbilityFragmentsItemValueQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: CreateTokenSpecCharacteristicsAbilityFragmentsItemValueQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristicsAbilityFragmentsItemValue {
    pub define_power: bool,
    pub define_toughness: bool,
    pub quantity: CreateTokenSpecCharacteristicsAbilityFragmentsItemValueQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: CreateTokenSpecCharacteristicsAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
    pub ability_fragments: Vec<CreateTokenSpecCharacteristicsAbilityFragmentsItem>,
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
pub struct DelayedTriggerE31235f0Spec {
    pub fixed_combats_after_main: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicateUnionPredicatesItem {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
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
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicateUnion {
    pub predicates: Vec<AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicateUnionPredicatesItem>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicate,
    pub predicate_union: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItemPredicateUnion,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsModesItem {
    pub bundle: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCosts {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsManaCost,
    pub modes: Vec<AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCostsModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityOutputAmount {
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
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: Option<Value>,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070SpecAbility {
    pub costs: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityCosts,
    pub output: AbilityActivatedManaPublicQuantityV1E3174070SpecAbilityOutput,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3174070Spec {
    pub ability: AbilityActivatedManaPublicQuantityV1E3174070SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityChoicesItemPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: String,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: bool,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityChoicesItemPredicate,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityModesItem {
    pub bundle: AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpecAbility {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaSelectedCostV3E31808bbSpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3E31808bbSpec {
    pub ability: AbilityActivatedManaSelectedCostV3E31808bbSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersE3191093Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecConditionScopesItemScope {
    pub excluded_source_ref: Option<Value>,
    pub excluded_target_ref: Option<Value>,
    pub source_characteristics_all: Vec<String>,
    pub source_characteristics_any: Vec<Value>,
    pub source_characteristics_none: Vec<Value>,
    pub source_colors_any: Vec<Value>,
    pub source_colors_none: Vec<Value>,
    pub source_controller_relation: String,
    pub source_ref: Option<Value>,
    pub target_characteristics_all: Vec<Value>,
    pub target_characteristics_any: Vec<Value>,
    pub target_characteristics_none: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<Value>,
    pub target_ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecConditionScopesItem {
    pub damage_kind: String,
    pub scope: PreventionDamageAllV1SpecConditionScopesItemScope,
    pub source_controller_turn_only: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecCondition {
    pub scopes: Vec<PreventionDamageAllV1SpecConditionScopesItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecModification {
    pub amount: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1Spec {
    pub condition: PreventionDamageAllV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: PreventionDamageAllV1SpecModification,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueConditionPredicatesAnyItem {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<String>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueCondition {
    pub compare_player: Option<Value>,
    pub exclude_source: bool,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: i64,
    pub player: String,
    pub predicates_any: Vec<AbilityStaticDeclarationRestrictionV1SpecFragmentValueConditionPredicatesAnyItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposing {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubject {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub stat: Option<Value>,
    pub subtypes_any: Vec<Value>,
    pub subtypes_none: Vec<Value>,
    pub supertypes_any: Vec<Value>,
    pub supertypes_none: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Vec<Value>,
    pub types_none: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: AbilityStaticDeclarationRestrictionV1SpecFragmentValueCondition,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposing,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubject,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRestrictionV1SpecFragmentValue,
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
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemMetricPublicStateQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: Option<Value>,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemMetricPublicState {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: ModificationCastCostSelfPublicV1SpecReductionTermsItemMetricPublicStateQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemMetric {
    pub color: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub maximum: Option<Value>,
    pub minimum: Option<Value>,
    pub public_state: ModificationCastCostSelfPublicV1SpecReductionTermsItemMetricPublicState,
    pub queries: Vec<Value>,
    pub require_all: bool,
    pub schema_version: i64,
    pub turn_fact: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItemReduction {
    #[serde(rename = "GENERIC")]
    pub generic: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItem {
    pub metric: ModificationCastCostSelfPublicV1SpecReductionTermsItemMetric,
    pub reduction: ModificationCastCostSelfPublicV1SpecReductionTermsItemReduction,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1SpecReduction {
    pub schema_version: i64,
    pub terms: Vec<ModificationCastCostSelfPublicV1SpecReductionTermsItem>,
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
pub struct ExileAllSpec {
    pub airbend_other_creatures: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingLifecycleFixedPublicV1SpecLifecycle {
    pub ability_id: String,
    pub cost_text: Option<Value>,
    pub kind: String,
    pub line_index: i64,
    pub mana_cost: Option<Value>,
    pub oracle_line: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingLifecycleFixedPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub lifecycle: CastingLifecycleFixedPublicV1SpecLifecycle,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdjustEachCounterKindOnTargetSpec {
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersE349be42Spec {
    pub amount: String,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentChooseLoneBlockerSpec {
    pub op: String,
    pub opponent_choose_lone_blocker_version: i64,
    pub player: String,
    pub restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentTotalManaExileOnlyScanSpec {
    pub minimum_total: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scope: String,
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
pub struct FixedSelfCounterKeywordActionE36a92beSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem {
    pub kind: String,
    pub options: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCosts {
    pub additional_costs: Vec<FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission {
    pub material_residual_count: i64,
    pub oracle_ir_status: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceCardProgramAdmission,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedPermanentAdditionalCostV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecTrustClosure {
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
pub struct FixedPermanentAdditionalCostV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: FixedPermanentAdditionalCostV1SpecCosts,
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
    pub runtime: FixedPermanentAdditionalCostV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedPermanentAdditionalCostV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: FixedPermanentAdditionalCostV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedPermanentAdditionalCostV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectE3955573SpecEffectsItem {
    pub attachment_kind: String,
    pub entry_attachment_version: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectE3955573Spec {
    pub effects: Vec<OfferOptionalEffectE3955573SpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1SpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: AbilityStaticFlashV1SpecPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersE3aa16cfSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE3b22777SpecShield {
    pub amount: i64,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE3b22777SpecSourcePredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceE3b22777Spec {
    pub op: String,
    pub prompt: String,
    pub shield: ChooseDamageSourceE3b22777SpecShield,
    pub source_predicate: ChooseDamageSourceE3b22777SpecSourcePredicate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecConditionPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousCharacteristicsFixedQueryGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1Spec {
    pub condition: ContinuousCharacteristicsFixedQueryGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedQueryGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawE3b70a85Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectE3b9c9e3Spec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecDeclinedEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPaymentRequirements {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPaymentSpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: OfferOptionalManaPaymentSpecCost,
    pub declined_effects: Vec<OfferOptionalManaPaymentSpecDeclinedEffectsItem>,
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionE3c8cdf7Spec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedBlightV1SpecFragmentValue {
    pub blight_amount: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedBlightV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerWardFixedBlightV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedBlightV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerWardFixedBlightV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawE3d7cea4Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuspectPermanentSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsModesItem {
    pub bundle: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCosts {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsManaCost,
    pub modes: Vec<AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCostsModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityOutputAmount {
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
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: Option<Value>,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbility {
    pub costs: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityCosts,
    pub output: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbilityOutput,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1E3e255e0Spec {
    pub ability: AbilityActivatedManaPublicQuantityV1E3e255e0SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostFixedGenericV1SpecModifierPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostFixedGenericV1SpecModifier {
    pub ability_scope: String,
    pub controller_relation: String,
    pub generic_adjustment: i64,
    pub minimum_mana: i64,
    pub predicate: ModificationActivationCostFixedGenericV1SpecModifierPredicate,
    pub schema_version: i64,
    pub subject_relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostFixedGenericV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ModificationActivationCostFixedGenericV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersE3f0a2a6Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

// ---------------------------------------------------------------------------
// Typed Family Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_fixed_typed_effect_spell_cast_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedTypedEffectSpellCastTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_FIXED_TYPED_EFFECT_SPELL_CAST_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_FIXED_TYPED_EFFECT_SPELL_CAST_TRIGGER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: missing string ability_id"))?;
    if tag_value != "trigger:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: expected ability_id trigger:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedTypedEffectSpellCastTriggerV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::fixed-typed-effect-spell-cast-trigger-v1: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_e2d21635_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTriggerE2d21635Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e2d21635: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::delayed_trigger__e2d21635: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_DELAYED_TRIGGER_E2D21635_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e2d21635: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_DELAYED_TRIGGER_E2D21635_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::delayed_trigger__e2d21635: missing string op"))?;
    if tag_value != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e2d21635: expected op delayed_trigger, got {tag_value}"
        )));
    }
    serde_json::from_value::<DelayedTriggerE2d21635Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::delayed_trigger__e2d21635: invalid spec: {err}"))
    })
}

pub fn parse_p2_b6_39_fertilids_favor_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B639FertilidsFavorSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::p2_b6_39_fertilids_favor: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::p2_b6_39_fertilids_favor: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_P2_B6_39_FERTILIDS_FAVOR_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::p2_b6_39_fertilids_favor: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_P2_B6_39_FERTILIDS_FAVOR_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::p2_b6_39_fertilids_favor: missing string op"))?;
    if tag_value != "p2_b6_39_fertilids_favor" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::p2_b6_39_fertilids_favor: expected op p2_b6_39_fertilids_favor, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B639FertilidsFavorSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::p2_b6_39_fertilids_favor: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::mill: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::mill: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_chosen_designation_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsChosenDesignationV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.chosen-designation.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: expected handler_id continuous.characteristics.chosen-designation.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsChosenDesignationV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::continuous.characteristics.chosen-designation.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_e2f73743_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceE2f73743Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e2f73743: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::choose_damage_source__e2f73743: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_CHOOSE_DAMAGE_SOURCE_E2F73743_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e2f73743: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_CHOOSE_DAMAGE_SOURCE_E2F73743_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::choose_damage_source__e2f73743: missing string op"))?;
    if tag_value != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e2f73743: expected op choose_damage_source, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceE2f73743Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::choose_damage_source__e2f73743: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_e2f98813_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3E2f98813Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E2F98813_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E2F98813_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: expected handler_id ability.activated.mana.selected-cost.v3, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV3E2f98813Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e2f98813: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::create_token: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::create_token: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::create_token: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::create_token: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_e31235f0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTriggerE31235f0Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e31235f0: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::delayed_trigger__e31235f0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_DELAYED_TRIGGER_E31235F0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e31235f0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_DELAYED_TRIGGER_E31235F0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::delayed_trigger__e31235f0: missing string op"))?;
    if tag_value != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::delayed_trigger__e31235f0: expected op delayed_trigger, got {tag_value}"
        )));
    }
    serde_json::from_value::<DelayedTriggerE31235f0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::delayed_trigger__e31235f0: invalid spec: {err}"))
    })
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RegenerateSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::regenerate: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::regenerate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::regenerate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_REGENERATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::regenerate: missing string op"))?;
    if tag_value != "regenerate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::regenerate: expected op regenerate, got {tag_value}"
        )));
    }
    serde_json::from_value::<RegenerateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::regenerate: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_public_quantity_v1_e3174070_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1E3174070Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3174070_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3174070_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: expected handler_id ability.activated.mana.public-quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaPublicQuantityV1E3174070Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3174070: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_e31808bb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3E31808bbSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E31808BB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_E31808BB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: expected handler_id ability.activated.mana.selected-cost.v3, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV3E31808bbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.activated.mana.selected-cost.v3__e31808bb: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_e3191093_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersE3191093Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3191093: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::place_counters__e3191093: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_PLACE_COUNTERS_E3191093_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3191093: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_PLACE_COUNTERS_E3191093_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::place_counters__e3191093: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3191093: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersE3191093Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::place_counters__e3191093: invalid spec: {err}"))
    })
}

pub fn parse_prevention_damage_all_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PreventionDamageAllV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::prevention.damage.all.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::prevention.damage.all.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::prevention.damage.all.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::prevention.damage.all.v1: missing string handler_id"))?;
    if tag_value != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::prevention.damage.all.v1: expected handler_id prevention.damage.all.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PreventionDamageAllV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::prevention.damage.all.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.declaration-restriction.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.static.declaration-restriction.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.declaration-restriction.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.static.declaration-restriction.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.declaration-restriction.v1: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.static.declaration-restriction.v1: invalid spec: {err}"))
    })
}

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.cast-cost.self-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::modification.cast-cost.self-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.cast-cost.self-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::modification.cast-cost.self-public.v1: missing string handler_id"))?;
    if tag_value != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.cast-cost.self-public.v1: expected handler_id modification.cast-cost.self-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationCastCostSelfPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::modification.cast-cost.self-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_exile_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::exile_all: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::exile_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_EXILE_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::exile_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_EXILE_ALL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::exile_all: missing string op"))?;
    if tag_value != "exile_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::exile_all: expected op exile_all, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExileAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::exile_all: invalid spec: {err}"))
    })
}

pub fn parse_casting_lifecycle_fixed_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingLifecycleFixedPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: missing string handler_id"))?;
    if tag_value != "casting.lifecycle.fixed-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: expected handler_id casting.lifecycle.fixed-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingLifecycleFixedPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::casting.lifecycle.fixed-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_adjust_each_counter_kind_on_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AdjustEachCounterKindOnTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::adjust_each_counter_kind_on_target: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::adjust_each_counter_kind_on_target: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_ADJUST_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::adjust_each_counter_kind_on_target: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_ADJUST_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::adjust_each_counter_kind_on_target: missing string op"))?;
    if tag_value != "adjust_each_counter_kind_on_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::adjust_each_counter_kind_on_target: expected op adjust_each_counter_kind_on_target, got {tag_value}"
        )));
    }
    serde_json::from_value::<AdjustEachCounterKindOnTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::adjust_each_counter_kind_on_target: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_cards_apnap: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::choose_cards_apnap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_cards_apnap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_CHOOSE_CARDS_APNAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::choose_cards_apnap: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_cards_apnap: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::choose_cards_apnap: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_e349be42_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersE349be42Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e349be42: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::place_counters__e349be42: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_PLACE_COUNTERS_E349BE42_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e349be42: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_PLACE_COUNTERS_E349BE42_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::place_counters__e349be42: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e349be42: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersE349be42Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::place_counters__e349be42: invalid spec: {err}"))
    })
}

pub fn parse_opponent_choose_lone_blocker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentChooseLoneBlockerSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_choose_lone_blocker: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::opponent_choose_lone_blocker: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_choose_lone_blocker: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::opponent_choose_lone_blocker: missing string op"))?;
    if tag_value != "opponent_choose_lone_blocker" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_choose_lone_blocker: expected op opponent_choose_lone_blocker, got {tag_value}"
        )));
    }
    serde_json::from_value::<OpponentChooseLoneBlockerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::opponent_choose_lone_blocker: invalid spec: {err}"))
    })
}

pub fn parse_opponent_total_mana_exile_only_scan_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentTotalManaExileOnlyScanSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_OPPONENT_TOTAL_MANA_EXILE_ONLY_SCAN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_OPPONENT_TOTAL_MANA_EXILE_ONLY_SCAN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: missing string op"))?;
    if tag_value != "opponent_total_mana_exile_only_scan" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: expected op opponent_total_mana_exile_only_scan, got {tag_value}"
        )));
    }
    serde_json::from_value::<OpponentTotalManaExileOnlyScanSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::opponent_total_mana_exile_only_scan: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::damage: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::damage: invalid spec: {err}"))
    })
}

pub fn parse_fixed_self_counter_keyword_action_e36a92be_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionE36a92beSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_FIXED_SELF_COUNTER_KEYWORD_ACTION_E36A92BE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_FIXED_SELF_COUNTER_KEYWORD_ACTION_E36A92BE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: missing string op"))?;
    if tag_value != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: expected op fixed_self_counter_keyword_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionE36a92beSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e36a92be: invalid spec: {err}"))
    })
}

pub fn parse_fixed_permanent_additional_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedPermanentAdditionalCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: missing string ability_id"))?;
    if tag_value != "spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: expected ability_id spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedPermanentAdditionalCostV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::fixed-permanent-additional-cost-v1: invalid spec: {err}"))
    })
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterStackTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::counter_stack_target: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::counter_stack_target: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_COUNTER_STACK_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::counter_stack_target: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_COUNTER_STACK_TARGET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::counter_stack_target: missing string op"))?;
    if tag_value != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::counter_stack_target: expected op counter_stack_target, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterStackTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::counter_stack_target: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_e3955573_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectE3955573Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3955573: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::offer_optional_effect__e3955573: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_OFFER_OPTIONAL_EFFECT_E3955573_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3955573: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_OFFER_OPTIONAL_EFFECT_E3955573_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::offer_optional_effect__e3955573: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3955573: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectE3955573Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::offer_optional_effect__e3955573: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_flash_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticFlashV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.flash.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.static.flash.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_ABILITY_STATIC_FLASH_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.flash.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_ABILITY_STATIC_FLASH_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.static.flash.v1: missing string handler_id"))?;
    if tag_value != "ability.static.flash.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.static.flash.v1: expected handler_id ability.static.flash.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.static.flash.v1: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_e3aa16cf_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersE3aa16cfSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3aa16cf: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::place_counters__e3aa16cf: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_PLACE_COUNTERS_E3AA16CF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3aa16cf: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_PLACE_COUNTERS_E3AA16CF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::place_counters__e3aa16cf: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3aa16cf: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersE3aa16cfSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::place_counters__e3aa16cf: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_e3b22777_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceE3b22777Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e3b22777: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::choose_damage_source__e3b22777: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_CHOOSE_DAMAGE_SOURCE_E3B22777_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e3b22777: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_CHOOSE_DAMAGE_SOURCE_E3B22777_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::choose_damage_source__e3b22777: missing string op"))?;
    if tag_value != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::choose_damage_source__e3b22777: expected op choose_damage_source, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceE3b22777Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::choose_damage_source__e3b22777: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_query_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-query-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: expected handler_id continuous.characteristics.fixed-query-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedQueryGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::continuous.characteristics.fixed-query-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_draw_e3b70a85_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawE3b70a85Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3b70a85: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::draw__e3b70a85: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_DRAW_E3B70A85_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3b70a85: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_DRAW_E3B70A85_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::draw__e3b70a85: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3b70a85: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawE3b70a85Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::draw__e3b70a85: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_e3b9c9e3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectE3b9c9e3Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_OFFER_OPTIONAL_EFFECT_E3B9C9E3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_OFFER_OPTIONAL_EFFECT_E3B9C9E3_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectE3b9c9e3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::offer_optional_effect__e3b9c9e3: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_fixed_self_counter_keyword_action_e3c8cdf7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedSelfCounterKeywordActionE3c8cdf7Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_FIXED_SELF_COUNTER_KEYWORD_ACTION_E3C8CDF7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_FIXED_SELF_COUNTER_KEYWORD_ACTION_E3C8CDF7_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: missing string op"))?;
    if tag_value != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: expected op fixed_self_counter_keyword_action, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedSelfCounterKeywordActionE3c8cdf7Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::fixed_self_counter_keyword_action__e3c8cdf7: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_ward_fixed_blight_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerWardFixedBlightV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_ABILITY_TRIGGER_WARD_FIXED_BLIGHT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_ABILITY_TRIGGER_WARD_FIXED_BLIGHT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: missing string handler_id"))?;
    if tag_value != "ability.trigger.ward.fixed-blight.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: expected handler_id ability.trigger.ward.fixed-blight.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityTriggerWardFixedBlightV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.trigger.ward.fixed-blight.v1: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::lose_life: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::lose_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::lose_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_LOSE_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::lose_life: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::lose_life: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::lose_life: invalid spec: {err}"))
    })
}

pub fn parse_draw_e3d7cea4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawE3d7cea4Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3d7cea4: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::draw__e3d7cea4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_DRAW_E3D7CEA4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3d7cea4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_DRAW_E3D7CEA4_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::draw__e3d7cea4: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::draw__e3d7cea4: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawE3d7cea4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::draw__e3d7cea4: invalid spec: {err}"))
    })
}

pub fn parse_suspect_permanent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SuspectPermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::suspect_permanent: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::suspect_permanent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_SUSPECT_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::suspect_permanent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_SUSPECT_PERMANENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::suspect_permanent: missing string op"))?;
    if tag_value != "suspect_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::suspect_permanent: expected op suspect_permanent, got {tag_value}"
        )));
    }
    serde_json::from_value::<SuspectPermanentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::suspect_permanent: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_public_quantity_v1_e3e255e0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1E3e255e0Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3E255E0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_E3E255E0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: expected handler_id ability.activated.mana.public-quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaPublicQuantityV1E3e255e0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::ability.activated.mana.public-quantity.v1__e3e255e0: invalid spec: {err}"))
    })
}

pub fn parse_modification_activation_cost_fixed_generic_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationActivationCostFixedGenericV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_MODIFICATION_ACTIVATION_COST_FIXED_GENERIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_MODIFICATION_ACTIVATION_COST_FIXED_GENERIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: missing string handler_id"))?;
    if tag_value != "modification.activation-cost.fixed-generic.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: expected handler_id modification.activation-cost.fixed-generic.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationActivationCostFixedGenericV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::modification.activation-cost.fixed-generic.v1: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_e3f0a2a6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersE3f0a2a6Spec> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3f0a2a6: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_30::place_counters__e3f0a2a6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_PLACE_COUNTERS_E3F0A2A6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3f0a2a6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_PLACE_COUNTERS_E3F0A2A6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_30::place_counters__e3f0a2a6: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::place_counters__e3f0a2a6: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersE3f0a2a6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_30::place_counters__e3f0a2a6: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2930Spec {
    FixedTypedEffectSpellCastTriggerV1(FixedTypedEffectSpellCastTriggerV1Spec),
    DelayedTriggerE2d21635(DelayedTriggerE2d21635Spec),
    P2B639FertilidsFavor(P2B639FertilidsFavorSpec),
    Mill(MillSpec),
    ContinuousCharacteristicsChosenDesignationV1(ContinuousCharacteristicsChosenDesignationV1Spec),
    ChooseDamageSourceE2f73743(ChooseDamageSourceE2f73743Spec),
    AbilityActivatedManaSelectedCostV3E2f98813(AbilityActivatedManaSelectedCostV3E2f98813Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    CreateToken(CreateTokenSpec),
    DelayedTriggerE31235f0(DelayedTriggerE31235f0Spec),
    Regenerate(RegenerateSpec),
    AbilityActivatedManaPublicQuantityV1E3174070(AbilityActivatedManaPublicQuantityV1E3174070Spec),
    AbilityActivatedManaSelectedCostV3E31808bb(AbilityActivatedManaSelectedCostV3E31808bbSpec),
    PlaceCountersE3191093(PlaceCountersE3191093Spec),
    PreventionDamageAllV1(PreventionDamageAllV1Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    ExileAll(ExileAllSpec),
    CastingLifecycleFixedPublicV1(CastingLifecycleFixedPublicV1Spec),
    AdjustEachCounterKindOnTarget(AdjustEachCounterKindOnTargetSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    PlaceCountersE349be42(PlaceCountersE349be42Spec),
    OpponentChooseLoneBlocker(OpponentChooseLoneBlockerSpec),
    OpponentTotalManaExileOnlyScan(OpponentTotalManaExileOnlyScanSpec),
    Damage(DamageSpec),
    FixedSelfCounterKeywordActionE36a92be(FixedSelfCounterKeywordActionE36a92beSpec),
    FixedPermanentAdditionalCostV1(FixedPermanentAdditionalCostV1Spec),
    CounterStackTarget(CounterStackTargetSpec),
    OfferOptionalEffectE3955573(OfferOptionalEffectE3955573Spec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    PlaceCountersE3aa16cf(PlaceCountersE3aa16cfSpec),
    ChooseDamageSourceE3b22777(ChooseDamageSourceE3b22777Spec),
    ContinuousCharacteristicsFixedQueryGrantV1(ContinuousCharacteristicsFixedQueryGrantV1Spec),
    DrawE3b70a85(DrawE3b70a85Spec),
    OfferOptionalEffectE3b9c9e3(OfferOptionalEffectE3b9c9e3Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    FixedSelfCounterKeywordActionE3c8cdf7(FixedSelfCounterKeywordActionE3c8cdf7Spec),
    AbilityTriggerWardFixedBlightV1(AbilityTriggerWardFixedBlightV1Spec),
    LoseLife(LoseLifeSpec),
    DrawE3d7cea4(DrawE3d7cea4Spec),
    SuspectPermanent(SuspectPermanentSpec),
    AbilityActivatedManaPublicQuantityV1E3e255e0(AbilityActivatedManaPublicQuantityV1E3e255e0Spec),
    ModificationActivationCostFixedGenericV1(ModificationActivationCostFixedGenericV1Spec),
    PlaceCountersE3f0a2a6(PlaceCountersE3f0a2a6Spec),
}

pub fn dispatch_w8_bulk_2_9_30(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2930Spec>> {
    if schema_version < MIN_W8_BULK_2_9_30_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_30::{key}: requires schema_version >= {MIN_W8_BULK_2_9_30_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "fixed-typed-effect-spell-cast-trigger-v1" => W8Bulk2930Spec::FixedTypedEffectSpellCastTriggerV1(parse_fixed_typed_effect_spell_cast_trigger_v1_spec(schema_version, value)?),
        "delayed_trigger__e2d21635" => W8Bulk2930Spec::DelayedTriggerE2d21635(parse_delayed_trigger_e2d21635_spec(schema_version, value)?),
        "p2_b6_39_fertilids_favor" => W8Bulk2930Spec::P2B639FertilidsFavor(parse_p2_b6_39_fertilids_favor_spec(schema_version, value)?),
        "mill" => W8Bulk2930Spec::Mill(parse_mill_spec(schema_version, value)?),
        "continuous.characteristics.chosen-designation.v1" => W8Bulk2930Spec::ContinuousCharacteristicsChosenDesignationV1(parse_continuous_characteristics_chosen_designation_v1_spec(schema_version, value)?),
        "choose_damage_source__e2f73743" => W8Bulk2930Spec::ChooseDamageSourceE2f73743(parse_choose_damage_source_e2f73743_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3__e2f98813" => W8Bulk2930Spec::AbilityActivatedManaSelectedCostV3E2f98813(parse_ability_activated_mana_selected_cost_v3_e2f98813_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn" => W8Bulk2930Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2930Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "create_token" => W8Bulk2930Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "delayed_trigger__e31235f0" => W8Bulk2930Spec::DelayedTriggerE31235f0(parse_delayed_trigger_e31235f0_spec(schema_version, value)?),
        "regenerate" => W8Bulk2930Spec::Regenerate(parse_regenerate_spec(schema_version, value)?),
        "ability.activated.mana.public-quantity.v1__e3174070" => W8Bulk2930Spec::AbilityActivatedManaPublicQuantityV1E3174070(parse_ability_activated_mana_public_quantity_v1_e3174070_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3__e31808bb" => W8Bulk2930Spec::AbilityActivatedManaSelectedCostV3E31808bb(parse_ability_activated_mana_selected_cost_v3_e31808bb_spec(schema_version, value)?),
        "place_counters__e3191093" => W8Bulk2930Spec::PlaceCountersE3191093(parse_place_counters_e3191093_spec(schema_version, value)?),
        "prevention.damage.all.v1" => W8Bulk2930Spec::PreventionDamageAllV1(parse_prevention_damage_all_v1_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2930Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "modification.cast-cost.self-public.v1" => W8Bulk2930Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, value)?),
        "exile_all" => W8Bulk2930Spec::ExileAll(parse_exile_all_spec(schema_version, value)?),
        "casting.lifecycle.fixed-public.v1" => W8Bulk2930Spec::CastingLifecycleFixedPublicV1(parse_casting_lifecycle_fixed_public_v1_spec(schema_version, value)?),
        "adjust_each_counter_kind_on_target" => W8Bulk2930Spec::AdjustEachCounterKindOnTarget(parse_adjust_each_counter_kind_on_target_spec(schema_version, value)?),
        "choose_cards_apnap" => W8Bulk2930Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?),
        "place_counters__e349be42" => W8Bulk2930Spec::PlaceCountersE349be42(parse_place_counters_e349be42_spec(schema_version, value)?),
        "opponent_choose_lone_blocker" => W8Bulk2930Spec::OpponentChooseLoneBlocker(parse_opponent_choose_lone_blocker_spec(schema_version, value)?),
        "opponent_total_mana_exile_only_scan" => W8Bulk2930Spec::OpponentTotalManaExileOnlyScan(parse_opponent_total_mana_exile_only_scan_spec(schema_version, value)?),
        "damage" => W8Bulk2930Spec::Damage(parse_damage_spec(schema_version, value)?),
        "fixed_self_counter_keyword_action__e36a92be" => W8Bulk2930Spec::FixedSelfCounterKeywordActionE36a92be(parse_fixed_self_counter_keyword_action_e36a92be_spec(schema_version, value)?),
        "fixed-permanent-additional-cost-v1" => W8Bulk2930Spec::FixedPermanentAdditionalCostV1(parse_fixed_permanent_additional_cost_v1_spec(schema_version, value)?),
        "counter_stack_target" => W8Bulk2930Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, value)?),
        "offer_optional_effect__e3955573" => W8Bulk2930Spec::OfferOptionalEffectE3955573(parse_offer_optional_effect_e3955573_spec(schema_version, value)?),
        "ability.static.flash.v1" => W8Bulk2930Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, value)?),
        "place_counters__e3aa16cf" => W8Bulk2930Spec::PlaceCountersE3aa16cf(parse_place_counters_e3aa16cf_spec(schema_version, value)?),
        "choose_damage_source__e3b22777" => W8Bulk2930Spec::ChooseDamageSourceE3b22777(parse_choose_damage_source_e3b22777_spec(schema_version, value)?),
        "continuous.characteristics.fixed-query-grant.v1" => W8Bulk2930Spec::ContinuousCharacteristicsFixedQueryGrantV1(parse_continuous_characteristics_fixed_query_grant_v1_spec(schema_version, value)?),
        "draw__e3b70a85" => W8Bulk2930Spec::DrawE3b70a85(parse_draw_e3b70a85_spec(schema_version, value)?),
        "offer_optional_effect__e3b9c9e3" => W8Bulk2930Spec::OfferOptionalEffectE3b9c9e3(parse_offer_optional_effect_e3b9c9e3_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2930Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "fixed_self_counter_keyword_action__e3c8cdf7" => W8Bulk2930Spec::FixedSelfCounterKeywordActionE3c8cdf7(parse_fixed_self_counter_keyword_action_e3c8cdf7_spec(schema_version, value)?),
        "ability.trigger.ward.fixed-blight.v1" => W8Bulk2930Spec::AbilityTriggerWardFixedBlightV1(parse_ability_trigger_ward_fixed_blight_v1_spec(schema_version, value)?),
        "lose_life" => W8Bulk2930Spec::LoseLife(parse_lose_life_spec(schema_version, value)?),
        "draw__e3d7cea4" => W8Bulk2930Spec::DrawE3d7cea4(parse_draw_e3d7cea4_spec(schema_version, value)?),
        "suspect_permanent" => W8Bulk2930Spec::SuspectPermanent(parse_suspect_permanent_spec(schema_version, value)?),
        "ability.activated.mana.public-quantity.v1__e3e255e0" => W8Bulk2930Spec::AbilityActivatedManaPublicQuantityV1E3e255e0(parse_ability_activated_mana_public_quantity_v1_e3e255e0_spec(schema_version, value)?),
        "modification.activation-cost.fixed-generic.v1" => W8Bulk2930Spec::ModificationActivationCostFixedGenericV1(parse_modification_activation_cost_fixed_generic_v1_spec(schema_version, value)?),
        "place_counters__e3f0a2a6" => W8Bulk2930Spec::PlaceCountersE3f0a2a6(parse_place_counters_e3f0a2a6_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded corpus JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n1 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Cosmogrand Zenith \u{2014} Whenever you cast your second spell each turn, choose one \u{2014}\\n\u{2022} Create two 1/1 white Human Soldier creature tokens.\\n\u{2022} Put a +1/+1 counter on each creature you control.\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 2}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-122-counters\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-spell-cast\", \"trigger-event-spell-cast-fixed-characteristics\", \"fixed-nonrepeating-modal\", \"cr-111-tokens\", \"cr-122-counters\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"caster_spell_number\", \"op\": \"eq\", \"value\": 2}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"478fd4108cb2e866143c60e6c0884bfa89cbb55c57b37ab894e4f86f48d626e2\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3ab834b5bbca0ad01a843f3ed998662be16abac17820d7836b734c491dd0ebe9\", \"source_oracle_hash\": \"d86845812c08956e40c3ee60e4b27d65aacf7cfbf1e9d39d37ab81f8e832dbae\", \"source_rulings_hash\": \"b0d433a2c90fc0335076c59843ad7aca244cd795646d5bc6db2dfc546c33d1b5\", \"source_span\": {\"end\": 165, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-spell-cast-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-spell-cast-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e2cd65f6-7cbc-497c-bdc9-698ff17da31e:trigger:front:n1\", \"source_span\": {\"end\": 165, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 2}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_2\": {\"effects\": [{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-122-counters\"]}}}, \"timing_permissions\": {\"event\": \"spell.cast\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"caster_spell_number\", \"op\": \"eq\", \"value\": 2}]}, \"effect_nodes\": [], \"event\": \"spell.cast\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"478fd4108cb2e866143c60e6c0884bfa89cbb55c57b37ab894e4f86f48d626e2\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_nonrepeating\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s1 = parse_fixed_typed_effect_spell_cast_trigger_v1_spec(6, &n1).expect("fixed-typed-effect-spell-cast-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "fixed-typed-effect-spell-cast-trigger-v1", &n1).expect("dispatch"), Some(W8Bulk2930Spec::FixedTypedEffectSpellCastTriggerV1(ref d)) if d == &s1));
        let n2 = sample_payload("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": null, \"schema_version\": 1, \"scope\": \"any\"}, \"op\": \"delayed_trigger\"}");
        let s2 = parse_delayed_trigger_e2d21635_spec(6, &n2).expect("delayed_trigger__e2d21635");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "delayed_trigger__e2d21635", &n2).expect("dispatch"), Some(W8Bulk2930Spec::DelayedTriggerE2d21635(ref d)) if d == &s2));
        let n3 = sample_payload("{\"op\": \"p2_b6_39_fertilids_favor\", \"p2_b6_39_version\": 1, \"player\": \"$controller\"}");
        let s3 = parse_p2_b6_39_fertilids_favor_spec(6, &n3).expect("p2_b6_39_fertilids_favor");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "p2_b6_39_fertilids_favor", &n3).expect("dispatch"), Some(W8Bulk2930Spec::P2B639FertilidsFavor(ref d)) if d == &s3));
        let n4 = sample_payload("{\"count\": {\"divisor\": 2, \"kind\": \"half_quantity\", \"rounding\": \"down\", \"schema_version\": 1}, \"op\": \"mill\", \"player\": \"$target.0\"}");
        let s4 = parse_mill_spec(6, &n4).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "mill", &n4).expect("dispatch"), Some(W8Bulk2930Spec::Mill(ref d)) if d == &s4));
        let n5 = sample_payload("{\"body\": {\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.anthem.fixed-query.v2\", \"modifier\": {\"power\": 2, \"toughness\": 2}, \"schema_version\": 2}, \"designation\": \"creature_type\", \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.chosen-designation.v1\", \"schema_version\": 1}");
        let s5 = parse_continuous_characteristics_chosen_designation_v1_spec(6, &n5).expect("continuous.characteristics.chosen-designation.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "continuous.characteristics.chosen-designation.v1", &n5).expect("dispatch"), Some(W8Bulk2930Spec::ContinuousCharacteristicsChosenDesignationV1(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"next_instance\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"*\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [\"B\"], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}");
        let s6 = parse_choose_damage_source_e2f73743_spec(6, &n6).expect("choose_damage_source__e2f73743");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "choose_damage_source__e2f73743", &n6).expect("dispatch"), Some(W8Bulk2930Spec::ChooseDamageSourceE2f73743(ref d)) if d == &s6));
        let n7 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"choices\": [{\"another\": true, \"card_type\": null, \"count\": 1, \"kind\": \"tap\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": \"$source\", \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": false, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"cost_text\": \"{T}, Tap an untapped creature you control\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Tap an untapped creature you control: Add one mana of any color.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}");
        let s7 = parse_ability_activated_mana_selected_cost_v3_e2f98813_spec(6, &n7).expect("ability.activated.mana.selected-cost.v3__e2f98813");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.activated.mana.selected-cost.v3__e2f98813", &n7).expect("dispatch"), Some(W8Bulk2930Spec::AbilityActivatedManaSelectedCostV3E2f98813(ref d)) if d == &s7));
        let n8 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -4, \"toughness\": -4}");
        let s8 = parse_modify_stats_until_end_of_turn_spec(6, &n8).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "modify_stats_until_end_of_turn", &n8).expect("dispatch"), Some(W8Bulk2930Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s8));
        let n9 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 1, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 1}");
        let s9 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n9).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "apply_source_characteristics_until_end_of_turn", &n9).expect("dispatch"), Some(W8Bulk2930Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s9));
        let n10 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"query_power_toughness_definition\", \"value\": {\"define_power\": true, \"define_toughness\": true, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"spirit\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}], \"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"*\", \"toughness\": \"*\", \"type_line\": \"Token Creature \u{2014} Spirit Cleric\"}, \"controller\": \"$controller\", \"name\": \"Spirit Cleric Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s10 = parse_create_token_spec(6, &n10).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "create_token", &n10).expect("dispatch"), Some(W8Bulk2930Spec::CreateToken(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"fixed_combats_after_main\": 3, \"op\": \"delayed_trigger\"}");
        let s11 = parse_delayed_trigger_e31235f0_spec(6, &n11).expect("delayed_trigger__e31235f0");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "delayed_trigger__e31235f0", &n11).expect("dispatch"), Some(W8Bulk2930Spec::DelayedTriggerE31235f0(ref d)) if d == &s11));
        let n12 = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        let s12 = parse_regenerate_spec(6, &n12).expect("regenerate");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "regenerate", &n12).expect("dispatch"), Some(W8Bulk2930Spec::Regenerate(ref d)) if d == &s12));
        let n13 = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 1, \"kind\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"predicate_union\": {\"predicates\": [{\"colors_all\": [\"B\"], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\", \"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}], \"schema_version\": 2}, \"zone\": \"battlefield\"}], \"cost_text\": \"{T}, Sacrifice a black or artifact creature\", \"effect_text\": \"Add an amount of {B} equal to the sacrificed creature's mana value.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Sacrifice a black or artifact creature: Add an amount of {B} equal to the sacrificed creature's mana value.\", \"sacrifice_source\": false, \"tap_source\": true}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"mana_value\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_sacrifice_mana_value\", \"schema_version\": 12}, \"colors\": [\"B\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 3, \"selection\": \"fixed\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        let s13 = parse_ability_activated_mana_public_quantity_v1_e3174070_spec(6, &n13).expect("ability.activated.mana.public-quantity.v1__e3174070");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.activated.mana.public-quantity.v1__e3174070", &n13).expect("dispatch"), Some(W8Bulk2930Spec::AbilityActivatedManaPublicQuantityV1E3174070(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability\": {\"ability_id\": \"ab3\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 2, \"kind\": \"tap\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [\"food\"], \"supertypes_all\": [], \"tapped\": false, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"cost_text\": \"Tap two untapped Foods you control\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 2, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Tap two untapped Foods you control: Add one mana of any color.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}");
        let s14 = parse_ability_activated_mana_selected_cost_v3_e31808bb_spec(6, &n14).expect("ability.activated.mana.selected-cost.v3__e31808bb");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.activated.mana.selected-cost.v3__e31808bb", &n14).expect("dispatch"), Some(W8Bulk2930Spec::AbilityActivatedManaSelectedCostV3E31808bb(ref d)) if d == &s14));
        let n15 = sample_payload("{\"amount\": 2, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s15 = parse_place_counters_e3191093_spec(6, &n15).expect("place_counters__e3191093");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "place_counters__e3191093", &n15).expect("dispatch"), Some(W8Bulk2930Spec::PlaceCountersE3191093(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"condition\": {\"scopes\": [{\"damage_kind\": \"any\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [\"creature\", \"enchanted\"], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": \"$source\"}, \"source_controller_turn_only\": false}]}, \"event\": \"damage\", \"handler_id\": \"prevention.damage.all.v1\", \"modification\": {\"amount\": \"all\"}, \"schema_version\": 1}");
        let s16 = parse_prevention_damage_all_v1_spec(6, &n16).expect("prevention.damage.all.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "prevention.damage.all.v1", &n16).expect("dispatch"), Some(W8Bulk2930Spec::PreventionDamageAllV1(ref d)) if d == &s16));
        let n17 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": false, \"condition\": {\"compare_player\": null, \"exclude_source\": false, \"kind\": \"battlefield_count\", \"maximum\": null, \"minimum\": 3, \"player\": \"source_controller\", \"predicates_any\": [{\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [\"Creature\"], \"types_none\": []}]}, \"count\": 0, \"declarations\": [\"attack\", \"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-controller-battlefield-attack-block-unless-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s17 = parse_ability_static_declaration_restriction_v1_spec(6, &n17).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.static.declaration-restriction.v1", &n17).expect("dispatch"), Some(W8Bulk2930Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"fixed_public_state_condition\", \"maximum\": null, \"minimum\": null, \"public_state\": {\"amount\": 1, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": null, \"reduction\": \"object_count\", \"schema_version\": 4, \"scope\": \"players_at_or_below_half_starting_life\"}, \"schema_version\": 2}, \"queries\": [], \"require_all\": false, \"schema_version\": 5, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 2}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s18 = parse_modification_cast_cost_self_public_v1_spec(6, &n18).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "modification.cast-cost.self-public.v1", &n18).expect("dispatch"), Some(W8Bulk2930Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s18));
        let n19 = sample_payload("{\"airbend_other_creatures\": 1, \"op\": \"exile_all\"}");
        let s19 = parse_exile_all_spec(6, &n19).expect("exile_all");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "exile_all", &n19).expect("dispatch"), Some(W8Bulk2930Spec::ExileAll(ref d)) if d == &s19));
        let n20 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.lifecycle.fixed-public.v1\", \"lifecycle\": {\"ability_id\": \"ab2\", \"cost_text\": null, \"kind\": \"retrace\", \"line_index\": 1, \"mana_cost\": null, \"oracle_line\": \"Retrace (You may cast this card from your graveyard by discarding a land card in addition to paying its other costs.)\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s20 = parse_casting_lifecycle_fixed_public_v1_spec(6, &n20).expect("casting.lifecycle.fixed-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "casting.lifecycle.fixed-public.v1", &n20).expect("dispatch"), Some(W8Bulk2930Spec::CastingLifecycleFixedPublicV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"op\": \"adjust_each_counter_kind_on_target\", \"schema_version\": 1, \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s21 = parse_adjust_each_counter_kind_on_target_spec(6, &n21).expect("adjust_each_counter_kind_on_target");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "adjust_each_counter_kind_on_target", &n21).expect("dispatch"), Some(W8Bulk2930Spec::AdjustEachCounterKindOnTarget(ref d)) if d == &s21));
        let n22 = sample_payload("{\"actor\": \"$controller\", \"count\": 3, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$target.0\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose cards from your hand to put on top of your library, top card first.\", \"target\": \"$target.0\", \"then\": \"library_top\", \"zone\": \"hand\"}");
        let s22 = parse_choose_cards_apnap_spec(6, &n22).expect("choose_cards_apnap");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "choose_cards_apnap", &n22).expect("dispatch"), Some(W8Bulk2930Spec::ChooseCardsApnap(ref d)) if d == &s22));
        let n23 = sample_payload("{\"amount\": \"$event.controller_discard_count\", \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s23 = parse_place_counters_e349be42_spec(6, &n23).expect("place_counters__e349be42");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "place_counters__e349be42", &n23).expect("dispatch"), Some(W8Bulk2930Spec::PlaceCountersE349be42(ref d)) if d == &s23));
        let n24 = sample_payload("{\"op\": \"opponent_choose_lone_blocker\", \"opponent_choose_lone_blocker_version\": 1, \"player\": \"$target.0\", \"restriction\": \"cant_block\"}");
        let s24 = parse_opponent_choose_lone_blocker_spec(6, &n24).expect("opponent_choose_lone_blocker");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "opponent_choose_lone_blocker", &n24).expect("dispatch"), Some(W8Bulk2930Spec::OpponentChooseLoneBlocker(ref d)) if d == &s24));
        let n25 = sample_payload("{\"minimum_total\": 20, \"op\": \"opponent_total_mana_exile_only_scan\", \"player\": \"$controller\", \"schema_version\": 20, \"scope\": \"opponents_total_mana_exile_only\"}");
        let s25 = parse_opponent_total_mana_exile_only_scan_spec(6, &n25).expect("opponent_total_mana_exile_only_scan");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "opponent_total_mana_exile_only_scan", &n25).expect("dispatch"), Some(W8Bulk2930Spec::OpponentTotalManaExileOnlyScan(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s26 = parse_damage_spec(6, &n26).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "damage", &n26).expect("dispatch"), Some(W8Bulk2930Spec::Damage(ref d)) if d == &s26));
        let n27 = sample_payload("{\"action\": \"fading\", \"amount\": 1, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}");
        let s27 = parse_fixed_self_counter_keyword_action_e36a92be_spec(6, &n27).expect("fixed_self_counter_keyword_action__e36a92be");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "fixed_self_counter_keyword_action__e36a92be", &n27).expect("dispatch"), Some(W8Bulk2930Spec::FixedSelfCounterKeywordActionE36a92be(ref d)) if d == &s27));
        let n28 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.zone_change.fixed_discard\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"additional_costs\": [{\"kind\": \"alternative_additional_cost\", \"options\": [{\"choice_field\": \"discard_cards\", \"count\": 1, \"kind\": \"zone_change\", \"operation\": \"discard_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$actor\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"schema_version\": 1}, {\"kind\": \"fixed_mana_payment\", \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 1}], \"schema_version\": 1}]}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Titania, Rugged Rumbler\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-permanent-additional-cost-declaration\", \"cr-601-casting-spells\"], \"destination\": \"battlefield\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f28a5c097650872a16c39f762deafbb6bf36debf725654b9d27c89b0a77a5dec\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_program_admission\": {\"material_residual_count\": 0, \"oracle_ir_status\": \"exact\", \"schema_version\": 1}, \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"df41bf6f97534f6777c9d5c28b1e1fe723108a99464a553a5c03492638b92c34\", \"source_oracle_hash\": \"263abf96a279b7c04817d0e56129b8966755398b47821f47995007e2dba06f4d\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 68, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-permanent-additional-cost-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-permanent-additional-cost-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e380e37d-926b-4a4b-a275-7844bf4956d5:spell:front\", \"source_span\": {\"end\": 68, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f28a5c097650872a16c39f762deafbb6bf36debf725654b9d27c89b0a77a5dec\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.zone_change.fixed_discard\", \"trigger.event.normalized_zone_change\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.fixed_alternative\", \"casting.additional_cost.zone_change.fixed_discard\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s28 = parse_fixed_permanent_additional_cost_v1_spec(6, &n28).expect("fixed-permanent-additional-cost-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "fixed-permanent-additional-cost-v1", &n28).expect("dispatch"), Some(W8Bulk2930Spec::FixedPermanentAdditionalCostV1(ref d)) if d == &s28));
        let n29 = sample_payload("{\"op\": \"counter_stack_target\", \"stack\": \"$target.0\"}");
        let s29 = parse_counter_stack_target_spec(6, &n29).expect("counter_stack_target");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "counter_stack_target", &n29).expect("dispatch"), Some(W8Bulk2930Spec::CounterStackTarget(ref d)) if d == &s29));
        let n30 = sample_payload("{\"effects\": [{\"attachment_kind\": \"equipment\", \"entry_attachment_version\": 2, \"op\": \"attach\", \"source\": \"$event.entry_object\", \"target\": \"$target.0\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s30 = parse_offer_optional_effect_e3955573_spec(6, &n30).expect("offer_optional_effect__e3955573");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "offer_optional_effect__e3955573", &n30).expect("dispatch"), Some(W8Bulk2930Spec::OfferOptionalEffectE3955573(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s31 = parse_ability_static_flash_v1_spec(6, &n31).expect("ability.static.flash.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.static.flash.v1", &n31).expect("dispatch"), Some(W8Bulk2930Spec::AbilityStaticFlashV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"amount\": 1, \"card\": \"$source\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s32 = parse_place_counters_e3aa16cf_spec(6, &n32).expect("place_counters__e3aa16cf");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "place_counters__e3aa16cf", &n32).expect("dispatch"), Some(W8Bulk2930Spec::PlaceCountersE3aa16cf(ref d)) if d == &s32));
        let n33 = sample_payload("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"amount\": 3, \"duration\": \"until_end_of_turn\", \"mode\": \"amount\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}");
        let s33 = parse_choose_damage_source_e3b22777_spec(6, &n33).expect("choose_damage_source__e3b22777");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "choose_damage_source__e3b22777", &n33).expect("dispatch"), Some(W8Bulk2930Spec::ChooseDamageSourceE3b22777(ref d)) if d == &s33));
        let n34 = sample_payload("{\"condition\": {\"exclude_source\": true, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"dinosaur\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-query-grant.v1\", \"modifier\": {\"add_abilities\": [\"Vigilance\", \"Trample\"], \"power\": 1, \"toughness\": 1}, \"schema_version\": 1}");
        let s34 = parse_continuous_characteristics_fixed_query_grant_v1_spec(6, &n34).expect("continuous.characteristics.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "continuous.characteristics.fixed-query-grant.v1", &n34).expect("dispatch"), Some(W8Bulk2930Spec::ContinuousCharacteristicsFixedQueryGrantV1(ref d)) if d == &s34));
        let n35 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s35 = parse_draw_e3b70a85_spec(6, &n35).expect("draw__e3b70a85");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "draw__e3b70a85", &n35).expect("dispatch"), Some(W8Bulk2930Spec::DrawE3b70a85(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}, {\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s36 = parse_offer_optional_effect_e3b9c9e3_spec(6, &n36).expect("offer_optional_effect__e3b9c9e3");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "offer_optional_effect__e3b9c9e3", &n36).expect("dispatch"), Some(W8Bulk2930Spec::OfferOptionalEffectE3b9c9e3(ref d)) if d == &s36));
        let n37 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 4, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"declined_effects\": [{\"amount\": 8, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$controller\"}], \"effects\": [], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 4, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s37 = parse_offer_optional_mana_payment_spec(6, &n37).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "offer_optional_mana_payment", &n37).expect("dispatch"), Some(W8Bulk2930Spec::OfferOptionalManaPayment(ref d)) if d == &s37));
        let n38 = sample_payload("{\"action\": \"monstrosity\", \"amount\": 1, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}");
        let s38 = parse_fixed_self_counter_keyword_action_e3c8cdf7_spec(6, &n38).expect("fixed_self_counter_keyword_action__e3c8cdf7");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "fixed_self_counter_keyword_action__e3c8cdf7", &n38).expect("dispatch"), Some(W8Bulk2930Spec::FixedSelfCounterKeywordActionE3c8cdf7(ref d)) if d == &s38));
        let n39 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"ward\", \"value\": {\"blight_amount\": 2, \"schema_version\": 4}}, \"handler_id\": \"ability.trigger.ward.fixed-blight.v1\", \"schema_version\": 1}");
        let s39 = parse_ability_trigger_ward_fixed_blight_v1_spec(6, &n39).expect("ability.trigger.ward.fixed-blight.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.trigger.ward.fixed-blight.v1", &n39).expect("dispatch"), Some(W8Bulk2930Spec::AbilityTriggerWardFixedBlightV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"amount\": 1, \"op\": \"lose_life\", \"player\": \"$context.controller\"}");
        let s40 = parse_lose_life_spec(6, &n40).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "lose_life", &n40).expect("dispatch"), Some(W8Bulk2930Spec::LoseLife(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s41 = parse_draw_e3d7cea4_spec(6, &n41).expect("draw__e3d7cea4");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "draw__e3d7cea4", &n41).expect("dispatch"), Some(W8Bulk2930Spec::DrawE3d7cea4(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"suspect_permanent\"}");
        let s42 = parse_suspect_permanent_spec(6, &n42).expect("suspect_permanent");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "suspect_permanent", &n42).expect("dispatch"), Some(W8Bulk2930Spec::SuspectPermanent(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab3\", \"cost_text\": \"{T}\", \"effect_text\": \"Add X mana of any one color, where X is this creature's power.\", \"life_payment\": 0, \"line_index\": 2, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add X mana of any one color, where X is this creature's power.\", \"sacrifice_source\": false, \"tap_source\": true}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"colors\": [\"B\", \"G\", \"R\", \"U\", \"W\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 1, \"selection\": \"choose_one\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        let s43 = parse_ability_activated_mana_public_quantity_v1_e3e255e0_spec(6, &n43).expect("ability.activated.mana.public-quantity.v1__e3e255e0");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "ability.activated.mana.public-quantity.v1__e3e255e0", &n43).expect("dispatch"), Some(W8Bulk2930Spec::AbilityActivatedManaPublicQuantityV1E3e255e0(ref d)) if d == &s43));
        let n44 = sample_payload("{\"event\": \"activation.mana_cost.modify\", \"handler_id\": \"modification.activation-cost.fixed-generic.v1\", \"modifier\": {\"ability_scope\": \"equip\", \"controller_relation\": \"source_controller\", \"generic_adjustment\": -1, \"minimum_mana\": 0, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": []}, \"schema_version\": 1, \"subject_relation\": \"any\"}, \"schema_version\": 1}");
        let s44 = parse_modification_activation_cost_fixed_generic_v1_spec(6, &n44).expect("modification.activation-cost.fixed-generic.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "modification.activation-cost.fixed-generic.v1", &n44).expect("dispatch"), Some(W8Bulk2930Spec::ModificationActivationCostFixedGenericV1(ref d)) if d == &s44));
        let n45 = sample_payload("{\"amount\": 2, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s45 = parse_place_counters_e3f0a2a6_spec(6, &n45).expect("place_counters__e3f0a2a6");
        assert!(matches!(dispatch_w8_bulk_2_9_30(6, "place_counters__e3f0a2a6", &n45).expect("dispatch"), Some(W8Bulk2930Spec::PlaceCountersE3f0a2a6(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_invalid_schema_keys_tags_and_unknown_dispatch() {
        let valid = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Cosmogrand Zenith \u{2014} Whenever you cast your second spell each turn, choose one \u{2014}\\n\u{2022} Create two 1/1 white Human Soldier creature tokens.\\n\u{2022} Put a +1/+1 counter on each creature you control.\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 2}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-122-counters\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-spell-cast\", \"trigger-event-spell-cast-fixed-characteristics\", \"fixed-nonrepeating-modal\", \"cr-111-tokens\", \"cr-122-counters\"], \"destination\": null, \"event_condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"caster_spell_number\", \"op\": \"eq\", \"value\": 2}]}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"478fd4108cb2e866143c60e6c0884bfa89cbb55c57b37ab894e4f86f48d626e2\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"3ab834b5bbca0ad01a843f3ed998662be16abac17820d7836b734c491dd0ebe9\", \"source_oracle_hash\": \"d86845812c08956e40c3ee60e4b27d65aacf7cfbf1e9d39d37ab81f8e832dbae\", \"source_rulings_hash\": \"b0d433a2c90fc0335076c59843ad7aca244cd795646d5bc6db2dfc546c33d1b5\", \"source_span\": {\"end\": 165, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-spell-cast-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-spell-cast-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e2cd65f6-7cbc-497c-bdc9-698ff17da31e:trigger:front:n1\", \"source_span\": {\"end\": 165, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 2}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_2\": {\"effects\": [{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-122-counters\"]}}}, \"timing_permissions\": {\"event\": \"spell.cast\"}, \"triggers\": [{\"condition\": {\"all\": [{\"field\": \"controller\", \"op\": \"eq\", \"value\": \"$source.controller\"}, {\"field\": \"caster_spell_number\", \"op\": \"eq\", \"value\": 2}]}, \"effect_nodes\": [], \"event\": \"spell.cast\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"478fd4108cb2e866143c60e6c0884bfa89cbb55c57b37ab894e4f86f48d626e2\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_nonrepeating\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"counter.producer.fixed_permanent_set_effect\", \"token.creation.fixed_definition\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_spell_cast\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        assert!(parse_fixed_typed_effect_spell_cast_trigger_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_30(5, "fixed-typed-effect-spell-cast-trigger-v1", &valid).is_err());
        assert!(parse_fixed_typed_effect_spell_cast_trigger_v1_spec(6, &Value::Null).is_err());
        let mut with_extra = valid.clone();
        with_extra.as_object_mut().expect("object").insert("__extra".to_string(), Value::Bool(true));
        assert!(parse_fixed_typed_effect_spell_cast_trigger_v1_spec(6, &with_extra).is_err());
        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("ability_id".to_string(), Value::String("__wrong".to_string()));
        assert!(parse_fixed_typed_effect_spell_cast_trigger_v1_spec(6, &wrong_tag).is_err());
        assert!(dispatch_w8_bulk_2_9_30(6, "__unknown_family_key", &valid).expect("ok").is_none());
    }
}
