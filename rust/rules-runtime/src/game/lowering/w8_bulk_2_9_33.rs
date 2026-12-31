//! W8_HOOKLIST:
//! Additive Wave 8Y-14 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 33)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `4` or `5`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_14_bulk_2_9_33.json`).
//!
//! Covered families (45 total):
//!  1. `regenerate` (`RegenerateSpec`) — Trolls of Tel-Jilad (4478e843-fd25-4ad1-93f8-2dee605386fc)
//!  2. `set_life_total` (`SetLifeTotalSpec`) — Biorhythm (447de961-106c-4189-83ce-ca63d487e1cd)
//!  3. `continuous.ability.fixed-query-grant.v1` (`ContinuousAbilityFixedQueryGrantV1Spec`) — Vampiric Sliver (448037c0-20b5-4ca4-9d8f-2702b4697127)
//!  4. `ability.activated.mana.public-quantity.v1` (`AbilityActivatedManaPublicQuantityV1Spec`) — Queen's Diamond (44837c9b-971a-44b6-8e55-301cebc3a361)
//!  5. `mill` (`MillSpec`) — Enigma Eidolon (4489a526-0e07-4d37-9e83-628f7eb256c6)
//!  6. `draw__448b27a5` (`Draw448b27a5Spec`) — Forced Fruition (448b27a5-7c0c-4ab6-bddf-bd62b920aacc)
//!  7. `replacement.zone.dynamic-self-entry-counter.v1` (`ReplacementZoneDynamicSelfEntryCounterV1Spec`) — War-Name Aspirant (448c84f9-712b-4970-8719-2ab9c2a59d20)
//!  8. `damage__448e0cf2` (`Damage448e0cf2Spec`) — Ion Storm (448e0cf2-c97c-4dc0-96ef-91f1eb75d97c)
//!  9. `printed-keyword-list-v1__44906d21` (`PrintedKeywordListV144906d21Spec`) — Motivated Pony (44906d21-83cc-49ec-8505-4f7b020ac05f)
//! 10. `choose_option` (`ChooseOptionSpec`) — Ranger's Hawk (44924f1e-edc4-481b-93f3-78606d4fd691)
//! 11. `continuous.ability.fixed-query-keyword-grant.v1__449db6bf` (`ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpec`) — Bone-Cairn Butcher (449db6bf-d766-4d09-a7bd-9c45b3d4c4c3)
//! 12. `draw__44add927` (`Draw44add927Spec`) — Flourishing Fox (44add927-4e6b-408e-907f-6a665add8b16)
//! 13. `proliferate` (`ProliferateSpec`) — Filigree Vector (44b90948-e85a-4f69-a9e2-aba63775ba40)
//! 14. `printed-keyword-list-v1__44bffa3e` (`PrintedKeywordListV144bffa3eSpec`) — Honored Dreyleader (44bffa3e-4d31-4f9b-829c-e2066ab2f641)
//! 15. `printed-keyword-list-v1__44cb725a` (`PrintedKeywordListV144cb725aSpec`) — Ancient Gold Dragon (44cb725a-72fc-4e0d-b966-f0b6d33f6b79)
//! 16. `ability.trigger.ward.v1` (`AbilityTriggerWardV1Spec`) — Hraesvelgr of the First Brood (44cbf70c-61cf-473e-901d-039956ced642)
//! 17. `reveal_until_library_selection` (`RevealUntilLibrarySelectionSpec`) — Evolutionary Leap (44cf5ef4-2b0f-4d9d-bf87-8835424721d0)
//! 18. `printed-keyword-list-v1__44d1029f` (`PrintedKeywordListV144d1029fSpec`) — Sea Drake (44d1029f-604e-44d6-89f6-bd18344f5d79)
//! 19. `life` (`LifeSpec`) — Dazzling Reflection (44db1ff5-7082-4da4-8f4f-4a2d2e3d7666)
//! 20. `ability.activated.mana.hand-exile-source.v6` (`AbilityActivatedManaHandExileSourceV6Spec`) — Simian Spirit Guide (44e0ffa3-8915-4c1f-8f1a-4aeea1365f07)
//! 21. `prevention.damage.all.v1` (`PreventionDamageAllV1Spec`) — Uncle Istvan (44e855a4-95f9-4515-a868-a8ad7a2db751)
//! 22. `place_counters` (`PlaceCountersSpec`) — Halimar Wavewatch (44f01491-cce4-442e-a8d9-345a074805bd)
//! 23. `activation.catalog.pinned.v1__44f3241f` (`ActivationCatalogPinnedV144f3241fSpec`) — Umbral Mantle (44f3241f-af82-4f2e-b15d-7f279bf6e816)
//! 24. `draw__4514777d` (`Draw4514777dSpec`) — Vexing Bauble (4514777d-0589-4631-978b-ff244167c176)
//! 25. `move_public_zone_set` (`MovePublicZoneSetSpec`) — Ascend from Avernus (451e8ece-7389-4d52-8bc9-450cb5e53e6a)
//! 26. `apply_source_characteristics_until_end_of_turn__4520c630` (`ApplySourceCharacteristicsUntilEndOfTurn4520c630Spec`) — Zerapa Minotaur (4520c630-3650-462f-ab01-215eb2bdbbf5)
//! 27. `damage__45222123` (`Damage45222123Spec`) — Barbed Field (45222123-f5e0-48ff-b80c-858727d155d7)
//! 28. `ability.activated.mana.fixed-output.v1__452ef7d0` (`AbilityActivatedManaFixedOutputV1452ef7d0Spec`) — Kozilek's Predator (452ef7d0-1351-40e6-9379-59cd8bb31da5)
//! 29. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) — Shadow of Mortality (45378874-aa51-4bb6-a161-be336c164778)
//! 30. `choose_target_player_graveyard_exile` (`ChooseTargetPlayerGraveyardExileSpec`) — Scrabbling Claws (4538ec2c-867e-412b-b6e3-a57f8e29ba84)
//! 31. `draw__45393fba` (`Draw45393fbaSpec`) — Keeper of the Mind (45393fba-b1cc-4db7-b7e0-3851bf421a65)
//! 32. `counter_unless_pay` (`CounterUnlessPaySpec`) — Evasive Action (4543a99d-eefa-470d-976d-11250524ae28)
//! 33. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Proft, Consulting Detective (45473bdb-b96f-4213-a46d-b2dbdf6b5e56)
//! 34. `activation.catalog.pinned.v1__4548d471` (`ActivationCatalogPinnedV14548d471Spec`) — Strength-Testing Hammer (4548d471-e78a-473e-84d4-cd2af64c9d28)
//! 35. `apply_source_characteristics_until_end_of_turn__4548f379` (`ApplySourceCharacteristicsUntilEndOfTurn4548f379Spec`) — Ring of Evos Isle (4548f379-2647-4446-9e56-e7ef0662793a)
//! 36. `ability.trigger.battle_cry.v1` (`AbilityTriggerBattleCryV1Spec`) — Hero of Bladehold (454a8902-8120-4373-96ee-bbf352b04e8d)
//! 37. `creature_power_damage` (`CreaturePowerDamageSpec`) — Punishing Punch (454c4e8b-e417-4381-a931-6a11356ef64e)
//! 38. `printed-keyword-list-v1__4554ce06` (`PrintedKeywordListV14554ce06Spec`) — Sheltering Ancient (4554ce06-4992-4689-8a40-558a1545b968)
//! 39. `continuous.ability.fixed-query-keyword-grant.v1__45682055` (`ContinuousAbilityFixedQueryKeywordGrantV145682055Spec`) — Kolodin, Triumph Caster (45682055-d02a-450c-a41d-aa67162ff015)
//! 40. `place_player_counters` (`PlacePlayerCountersSpec`) — Crypt Cobra (456bbc0e-a648-481f-b37e-9996029556bd)
//! 41. `ability.activated.mana.spend-rule.v4` (`AbilityActivatedManaSpendRuleV4Spec`) — Interdimensional Web Watch (456dbec4-1b0e-48c4-abae-5c8205651872)
//! 42. `modify_pt_per_blocker_beyond_first_eot` (`ModifyPtPerBlockerBeyondFirstEotSpec`) — Jungle Wurm (457705c9-5b0c-4c3a-89dd-80286fac6a6c)
//! 43. `ability.activated.mana.fixed-output.v1__457cf958` (`AbilityActivatedManaFixedOutputV1457cf958Spec`) — Q Continuum (457cf958-8129-4bf6-b4d5-211eb8c58763)
//! 44. `destroy_all` (`DestroyAllSpec`) — Forced March (457dc141-bc72-42ad-b482-c78183462e34)
//! 45. `become_saddled` (`BecomeSaddledSpec`) — Dracosaur Auxiliary (457e3218-b2ef-4280-931a-5320987b9657)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_33;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_33_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_33::dispatch_w8_bulk_2_9_33`
//!      (or directly to `super::w8_bulk_2_9_33::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_33_SCHEMA_VERSION: u16 = 6;

const K01_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K02_SET_LIFE_TOTAL_EXACT_KEYS: &[&str] = &["op", "schema_version", "scope", "value"];
const K03_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K04_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K05_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K06_DRAW_448B27A5_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K07_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K08_DAMAGE_448E0CF2_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K09_PRINTED_KEYWORD_LIST_V1_44906D21_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K10_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "player", "venture"];
const K11_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_449DB6BF_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K12_DRAW_44ADD927_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K13_PROLIFERATE_EXACT_KEYS: &[&str] = &["op", "proliferate_order_version"];
const K14_PRINTED_KEYWORD_LIST_V1_44BFFA3E_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K15_PRINTED_KEYWORD_LIST_V1_44CB725A_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K16_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K17_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["entry_tapped", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];
const K18_PRINTED_KEYWORD_LIST_V1_44D1029F_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K19_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K20_ABILITY_ACTIVATED_MANA_HAND_EXILE_SOURCE_V6_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K21_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K22_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K23_ACTIVATION_CATALOG_PINNED_V1_44F3241F_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K24_DRAW_4514777D_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K25_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4520C630_EXACT_KEYS: &[&str] = &["card", "keywords", "op", "power", "remove_keywords", "schema_version", "toughness"];
const K27_DAMAGE_45222123_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K28_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_452EF7D0_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K29_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K30_CHOOSE_TARGET_PLAYER_GRAVEYARD_EXILE_EXACT_KEYS: &[&str] = &["op", "player", "selection"];
const K31_DRAW_45393FBA_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K32_COUNTER_UNLESS_PAY_EXACT_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "effects", "op", "payment", "player", "schema_version"];
const K34_ACTIVATION_CATALOG_PINNED_V1_4548D471_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K35_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4548F379_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K36_ABILITY_TRIGGER_BATTLE_CRY_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K37_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "power_multiplier", "schema_version", "source", "source_lki", "target", "target_must_be_creature"];
const K38_PRINTED_KEYWORD_LIST_V1_4554CE06_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K39_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_45682055_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K40_PLACE_PLAYER_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "source", "subjects", "target"];
const K41_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K42_MODIFY_PT_PER_BLOCKER_BEYOND_FIRST_EOT_EXACT_KEYS: &[&str] = &["blocked_shrink_beyond_first", "blocked_shrink_beyond_first_version", "op"];
const K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_457CF958_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K44_DESTROY_ALL_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K45_BECOME_SADDLED_EXACT_KEYS: &[&str] = &["card", "op"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalSpecValue {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalSpec {
    pub op: String,
    pub schema_version: i64,
    pub scope: String,
    pub value: SetLifeTotalSpecValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecConditionPredicate {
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
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryGrantV1SpecConditionPredicate,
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCosts {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount {
    pub counter_name: String,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: String,
    pub schema_version: i64,
    pub selection: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbility {
    pub costs: AbilityActivatedManaPublicQuantityV1SpecAbilityCosts,
    pub output: AbilityActivatedManaPublicQuantityV1SpecAbilityOutput,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: AbilityActivatedManaPublicQuantityV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw448b27a5Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1SpecAmountSpec {
    pub calculation: String,
    pub coefficient: i64,
    pub minimum: i64,
    pub offset: i64,
    pub quantity: Option<Value>,
    pub value_source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: ReplacementZoneDynamicSelfEntryCounterV1SpecAmountSpec,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage448e0cf2Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV144906d21SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV144906d21SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144906d21SpecTrustClosure {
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
pub struct PrintedKeywordListV144906d21Spec {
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
    pub runtime: PrintedKeywordListV144906d21SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV144906d21SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV144906d21SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV144906d21SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecVenture {
    pub mode: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub player: String,
    pub venture: ChooseOptionSpecVenture,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecConditionPredicateStatePredicate {
    pub attacking: bool,
    pub blocking: Option<Value>,
    pub counter_name: Option<Value>,
    pub enchanted: Option<Value>,
    pub entered_this_turn: bool,
    pub equipped: Option<Value>,
    pub minimum_counter_count: Option<Value>,
    pub modified: Option<Value>,
    pub monstrous: Option<Value>,
    pub tapped: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecConditionPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecConditionPredicateStatePredicate,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecModifier {
    pub add_abilities: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpec {
    pub condition: ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw44add927Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferateSpec {
    pub op: String,
    pub proliferate_order_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV144bffa3eSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV144bffa3eSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144bffa3eSpecTrustClosure {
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
pub struct PrintedKeywordListV144bffa3eSpec {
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
    pub runtime: PrintedKeywordListV144bffa3eSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV144bffa3eSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV144bffa3eSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV144bffa3eSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV144cb725aSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV144cb725aSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144cb725aSpecTrustClosure {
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
pub struct PrintedKeywordListV144cb725aSpec {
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
    pub runtime: PrintedKeywordListV144cb725aSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV144cb725aSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV144cb725aSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV144cb725aSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1SpecFragmentValue {
    pub generic_cost: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerWardV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerWardV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV144d1029fSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV144d1029fSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV144d1029fSpecTrustClosure {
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
pub struct PrintedKeywordListV144d1029fSpec {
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
    pub runtime: PrintedKeywordListV144d1029fSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV144d1029fSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV144d1029fSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV144d1029fSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDelta {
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
pub struct LifeSpec {
    pub delta: LifeSpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaHandExileSourceV6SpecAbilityManaCost {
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
pub struct AbilityActivatedManaHandExileSourceV6SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub exile_source_from_hand: bool,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaHandExileSourceV6SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaHandExileSourceV6Spec {
    pub ability: AbilityActivatedManaHandExileSourceV6SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecCondition {
    pub scopes: Vec<Value>,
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
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV144f3241fSpecAbilityMana {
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
pub struct ActivationCatalogPinnedV144f3241fSpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller: String,
    pub count: i64,
    pub creature: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV144f3241fSpecAbility {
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
    pub mana: ActivationCatalogPinnedV144f3241fSpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV144f3241fSpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV144f3241fSpec {
    pub ability: ActivationCatalogPinnedV144f3241fSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw4514777dSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetAnnouncedManaValueMax {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub colors_none: Vec<Value>,
    pub commander: Option<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_supertypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub numeric_characteristic: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSet {
    pub announced_mana_value_max: MovePublicZoneSetSpecSetAnnouncedManaValueMax,
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MovePublicZoneSetSpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub op: String,
    pub set: MovePublicZoneSetSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn4520c630Spec {
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub remove_keywords: Vec<String>,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Damage45222123Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1452ef7d0SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1452ef7d0SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1452ef7d0SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1452ef7d0Spec {
    pub ability: AbilityActivatedManaFixedOutputV1452ef7d0SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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
pub struct ChooseTargetPlayerGraveyardExileSpecSelection {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseTargetPlayerGraveyardExileSpec {
    pub op: String,
    pub player: String,
    pub selection: ChooseTargetPlayerGraveyardExileSpecSelection,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw45393fbaSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCostGENERICQuantityQuery {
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
pub struct CounterUnlessPaySpecCostGENERICQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: CounterUnlessPaySpecCostGENERICQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCostGENERIC {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: CounterUnlessPaySpecCostGENERICQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpecCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: CounterUnlessPaySpecCostGENERIC,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: CounterUnlessPaySpecCost,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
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
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14548d471SpecAbilityMana {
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
pub struct ActivationCatalogPinnedV14548d471SpecAbilityTargetSchema {
    pub categories: Vec<String>,
    pub controller: String,
    pub count: i64,
    pub creature: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14548d471SpecAbility {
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
    pub mana: ActivationCatalogPinnedV14548d471SpecAbilityMana,
    pub mana_ability: bool,
    pub mana_spend_restriction: Option<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub schema_version: i64,
    pub sorcery_speed: bool,
    pub tap_source: bool,
    pub target_schema: ActivationCatalogPinnedV14548d471SpecAbilityTargetSchema,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14548d471Spec {
    pub ability: ActivationCatalogPinnedV14548d471SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn4548f379SpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn4548f379Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: ApplySourceCharacteristicsUntilEndOfTurn4548f379SpecCard,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1SpecFragmentValue {
    pub amount: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerBattleCryV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerBattleCryV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerBattleCryV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub power_multiplier: i64,
    pub schema_version: i64,
    pub source: String,
    pub source_lki: Option<Value>,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV14554ce06SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV14554ce06SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV14554ce06SpecTrustClosure {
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
pub struct PrintedKeywordListV14554ce06Spec {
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
    pub runtime: PrintedKeywordListV14554ce06SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV14554ce06SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV14554ce06SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV14554ce06SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV145682055SpecConditionPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV145682055SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryKeywordGrantV145682055SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV145682055SpecModifier {
    pub add_abilities: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV145682055Spec {
    pub condition: ContinuousAbilityFixedQueryKeywordGrantV145682055SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryKeywordGrantV145682055SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSpendRuleV4SpecAbilityManaCost {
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
pub struct ModifyPtPerBlockerBeyondFirstEotSpecBlockedShrinkBeyondFirst {
    pub duration: String,
    pub power_delta: i64,
    pub toughness_delta: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyPtPerBlockerBeyondFirstEotSpec {
    pub blocked_shrink_beyond_first: ModifyPtPerBlockerBeyondFirstEotSpecBlockedShrinkBeyondFirst,
    pub blocked_shrink_beyond_first_version: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1457cf958SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1457cf958SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1457cf958SpecAbilityManaCost,
    pub modes: Vec<Value>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1457cf958Spec {
    pub ability: AbilityActivatedManaFixedOutputV1457cf958SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetManaValueFilterValue {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetManaValueFilter {
    pub comparison: String,
    pub schema_version: i64,
    pub value: DestroyAllSpecSetManaValueFilterValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecSetQuery {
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
pub struct DestroyAllSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub mana_value_filter: DestroyAllSpecSetManaValueFilter,
    pub query: DestroyAllSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub op: String,
    pub set: DestroyAllSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeSaddledSpec {
    pub card: String,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_regenerate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RegenerateSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::regenerate: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::regenerate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::regenerate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_REGENERATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::regenerate: missing string op"))?;
    if tag_value != "regenerate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::regenerate: expected op regenerate, got {tag_value}"
        )));
    }
    serde_json::from_value::<RegenerateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::regenerate: invalid spec: {err}"))
    })
}

pub fn parse_set_life_total_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SetLifeTotalSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::set_life_total: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::set_life_total: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_SET_LIFE_TOTAL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::set_life_total: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_SET_LIFE_TOTAL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::set_life_total: missing string op"))?;
    if tag_value != "set_life_total" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::set_life_total: expected op set_life_total, got {tag_value}"
        )));
    }
    serde_json::from_value::<SetLifeTotalSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::set_life_total: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: expected handler_id continuous.ability.fixed-query-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::continuous.ability.fixed-query-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_public_quantity_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: expected handler_id ability.activated.mana.public-quantity.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaPublicQuantityV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.activated.mana.public-quantity.v1: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::mill: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::mill: invalid spec: {err}"))
    })
}

pub fn parse_draw_448b27a5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw448b27a5Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__448b27a5: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::draw__448b27a5: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_DRAW_448B27A5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__448b27a5: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_DRAW_448B27A5_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::draw__448b27a5: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__448b27a5: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw448b27a5Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::draw__448b27a5: invalid spec: {err}"))
    })
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: missing string handler_id"))?;
    if tag_value != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: expected handler_id replacement.zone.dynamic-self-entry-counter.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReplacementZoneDynamicSelfEntryCounterV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::replacement.zone.dynamic-self-entry-counter.v1: invalid spec: {err}"))
    })
}

pub fn parse_damage_448e0cf2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage448e0cf2Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__448e0cf2: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::damage__448e0cf2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_DAMAGE_448E0CF2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__448e0cf2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_DAMAGE_448E0CF2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::damage__448e0cf2: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__448e0cf2: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<Damage448e0cf2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::damage__448e0cf2: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_44906d21_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV144906d21Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_PRINTED_KEYWORD_LIST_V1_44906D21_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_PRINTED_KEYWORD_LIST_V1_44906D21_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV144906d21Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::printed-keyword-list-v1__44906d21: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_449db6bf_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_449DB6BF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_449DB6BF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: expected handler_id continuous.ability.fixed-query-keyword-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__449db6bf: invalid spec: {err}"))
    })
}

pub fn parse_draw_44add927_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw44add927Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__44add927: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::draw__44add927: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_DRAW_44ADD927_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__44add927: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_DRAW_44ADD927_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::draw__44add927: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__44add927: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw44add927Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::draw__44add927: invalid spec: {err}"))
    })
}

pub fn parse_proliferate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProliferateSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::proliferate: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::proliferate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_PROLIFERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::proliferate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_PROLIFERATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::proliferate: missing string op"))?;
    if tag_value != "proliferate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::proliferate: expected op proliferate, got {tag_value}"
        )));
    }
    serde_json::from_value::<ProliferateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::proliferate: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_44bffa3e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV144bffa3eSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_PRINTED_KEYWORD_LIST_V1_44BFFA3E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_PRINTED_KEYWORD_LIST_V1_44BFFA3E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV144bffa3eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::printed-keyword-list-v1__44bffa3e: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_44cb725a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV144cb725aSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_PRINTED_KEYWORD_LIST_V1_44CB725A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_PRINTED_KEYWORD_LIST_V1_44CB725A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV144cb725aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::printed-keyword-list-v1__44cb725a: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_ward_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerWardV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.ward.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.trigger.ward.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.ward.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.trigger.ward.v1: missing string handler_id"))?;
    if tag_value != "ability.trigger.ward.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.ward.v1: expected handler_id ability.trigger.ward.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityTriggerWardV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.trigger.ward.v1: invalid spec: {err}"))
    })
}

pub fn parse_reveal_until_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::reveal_until_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::reveal_until_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::reveal_until_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_REVEAL_UNTIL_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::reveal_until_library_selection: missing string op"))?;
    if tag_value != "reveal_until_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::reveal_until_library_selection: expected op reveal_until_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<RevealUntilLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::reveal_until_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_44d1029f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV144d1029fSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_PRINTED_KEYWORD_LIST_V1_44D1029F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_PRINTED_KEYWORD_LIST_V1_44D1029F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV144d1029fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::printed-keyword-list-v1__44d1029f: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::life: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::life: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_hand_exile_source_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaHandExileSourceV6Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_ABILITY_ACTIVATED_MANA_HAND_EXILE_SOURCE_V6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_ABILITY_ACTIVATED_MANA_HAND_EXILE_SOURCE_V6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.hand-exile-source.v6" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: expected handler_id ability.activated.mana.hand-exile-source.v6, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaHandExileSourceV6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.activated.mana.hand-exile-source.v6: invalid spec: {err}"))
    })
}

pub fn parse_prevention_damage_all_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PreventionDamageAllV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::prevention.damage.all.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::prevention.damage.all.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::prevention.damage.all.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::prevention.damage.all.v1: missing string handler_id"))?;
    if tag_value != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::prevention.damage.all.v1: expected handler_id prevention.damage.all.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PreventionDamageAllV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::prevention.damage.all.v1: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_44f3241f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV144f3241fSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_ACTIVATION_CATALOG_PINNED_V1_44F3241F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_ACTIVATION_CATALOG_PINNED_V1_44F3241F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV144f3241fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::activation.catalog.pinned.v1__44f3241f: invalid spec: {err}"))
    })
}

pub fn parse_draw_4514777d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw4514777dSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__4514777d: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::draw__4514777d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_DRAW_4514777D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__4514777d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_DRAW_4514777D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::draw__4514777d: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__4514777d: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw4514777dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::draw__4514777d: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::move_public_zone_set: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::move_public_zone_set: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_4520c630_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn4520c630Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4520C630_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4520C630_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn4520c630Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4520c630: invalid spec: {err}"))
    })
}

pub fn parse_damage_45222123_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Damage45222123Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__45222123: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::damage__45222123: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_DAMAGE_45222123_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__45222123: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_DAMAGE_45222123_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::damage__45222123: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::damage__45222123: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<Damage45222123Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::damage__45222123: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_452ef7d0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1452ef7d0Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_452EF7D0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_452EF7D0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1452ef7d0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__452ef7d0: invalid spec: {err}"))
    })
}

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modification.cast-cost.self-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::modification.cast-cost.self-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modification.cast-cost.self-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::modification.cast-cost.self-public.v1: missing string handler_id"))?;
    if tag_value != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modification.cast-cost.self-public.v1: expected handler_id modification.cast-cost.self-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationCastCostSelfPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::modification.cast-cost.self-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_target_player_graveyard_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseTargetPlayerGraveyardExileSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_target_player_graveyard_exile: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::choose_target_player_graveyard_exile: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_CHOOSE_TARGET_PLAYER_GRAVEYARD_EXILE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_target_player_graveyard_exile: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_CHOOSE_TARGET_PLAYER_GRAVEYARD_EXILE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::choose_target_player_graveyard_exile: missing string op"))?;
    if tag_value != "choose_target_player_graveyard_exile" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::choose_target_player_graveyard_exile: expected op choose_target_player_graveyard_exile, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseTargetPlayerGraveyardExileSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::choose_target_player_graveyard_exile: invalid spec: {err}"))
    })
}

pub fn parse_draw_45393fba_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw45393fbaSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__45393fba: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::draw__45393fba: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_DRAW_45393FBA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__45393fba: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_DRAW_45393FBA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::draw__45393fba: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::draw__45393fba: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw45393fbaSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::draw__45393fba: invalid spec: {err}"))
    })
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::counter_unless_pay: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::counter_unless_pay: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_COUNTER_UNLESS_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::counter_unless_pay: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_COUNTER_UNLESS_PAY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::counter_unless_pay: missing string op"))?;
    if tag_value != "counter_unless_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::counter_unless_pay: expected op counter_unless_pay, got {tag_value}"
        )));
    }
    serde_json::from_value::<CounterUnlessPaySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::counter_unless_pay: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_activation_catalog_pinned_v1_4548d471_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivationCatalogPinnedV14548d471Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_ACTIVATION_CATALOG_PINNED_V1_4548D471_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_ACTIVATION_CATALOG_PINNED_V1_4548D471_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: missing string handler_id"))?;
    if tag_value != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: expected handler_id activation.catalog.pinned.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ActivationCatalogPinnedV14548d471Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::activation.catalog.pinned.v1__4548d471: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_4548f379_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn4548f379Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4548F379_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_4548F379_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn4548f379Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::apply_source_characteristics_until_end_of_turn__4548f379: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_battle_cry_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerBattleCryV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.battle_cry.v1: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.trigger.battle_cry.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_ABILITY_TRIGGER_BATTLE_CRY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.battle_cry.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_ABILITY_TRIGGER_BATTLE_CRY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.trigger.battle_cry.v1: missing string handler_id"))?;
    if tag_value != "ability.trigger.battle_cry.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.trigger.battle_cry.v1: expected handler_id ability.trigger.battle_cry.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityTriggerBattleCryV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.trigger.battle_cry.v1: invalid spec: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::creature_power_damage: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::creature_power_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::creature_power_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_CREATURE_POWER_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::creature_power_damage: missing string op"))?;
    if tag_value != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::creature_power_damage: expected op creature_power_damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreaturePowerDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::creature_power_damage: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_4554ce06_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV14554ce06Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_PRINTED_KEYWORD_LIST_V1_4554CE06_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_PRINTED_KEYWORD_LIST_V1_4554CE06_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV14554ce06Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::printed-keyword-list-v1__4554ce06: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_45682055_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV145682055Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_45682055_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_45682055_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: expected handler_id continuous.ability.fixed-query-keyword-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryKeywordGrantV145682055Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::continuous.ability.fixed-query-keyword-grant.v1__45682055: invalid spec: {err}"))
    })
}

pub fn parse_place_player_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlacePlayerCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_player_counters: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::place_player_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_PLACE_PLAYER_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_player_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_PLACE_PLAYER_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::place_player_counters: missing string op"))?;
    if tag_value != "place_player_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::place_player_counters: expected op place_player_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlacePlayerCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::place_player_counters: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_spend_rule_v4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSpendRuleV4Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_ABILITY_ACTIVATED_MANA_SPEND_RULE_V4_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.spend-rule.v4" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: expected handler_id ability.activated.mana.spend-rule.v4, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSpendRuleV4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.activated.mana.spend-rule.v4: invalid spec: {err}"))
    })
}

pub fn parse_modify_pt_per_blocker_beyond_first_eot_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyPtPerBlockerBeyondFirstEotSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_MODIFY_PT_PER_BLOCKER_BEYOND_FIRST_EOT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_MODIFY_PT_PER_BLOCKER_BEYOND_FIRST_EOT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: missing string op"))?;
    if tag_value != "modify_pt_per_blocker_beyond_first_eot" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: expected op modify_pt_per_blocker_beyond_first_eot, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyPtPerBlockerBeyondFirstEotSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::modify_pt_per_blocker_beyond_first_eot: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_457cf958_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1457cf958Spec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_457CF958_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_457CF958_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1457cf958Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::ability.activated.mana.fixed-output.v1__457cf958: invalid spec: {err}"))
    })
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::destroy_all: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::destroy_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::destroy_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_DESTROY_ALL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::destroy_all: missing string op"))?;
    if tag_value != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::destroy_all: expected op destroy_all, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::destroy_all: invalid spec: {err}"))
    })
}

pub fn parse_become_saddled_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BecomeSaddledSpec> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::become_saddled: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_33::become_saddled: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_BECOME_SADDLED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::become_saddled: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_BECOME_SADDLED_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_33::become_saddled: missing string op"))?;
    if tag_value != "become_saddled" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::become_saddled: expected op become_saddled, got {tag_value}"
        )));
    }
    serde_json::from_value::<BecomeSaddledSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_33::become_saddled: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
pub enum W8Bulk2933Spec {
    Regenerate(RegenerateSpec),
    SetLifeTotal(SetLifeTotalSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    AbilityActivatedManaPublicQuantityV1(AbilityActivatedManaPublicQuantityV1Spec),
    Mill(MillSpec),
    Draw448b27a5(Draw448b27a5Spec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    Damage448e0cf2(Damage448e0cf2Spec),
    PrintedKeywordListV144906d21(PrintedKeywordListV144906d21Spec),
    ChooseOption(ChooseOptionSpec),
    ContinuousAbilityFixedQueryKeywordGrantV1449db6bf(ContinuousAbilityFixedQueryKeywordGrantV1449db6bfSpec),
    Draw44add927(Draw44add927Spec),
    Proliferate(ProliferateSpec),
    PrintedKeywordListV144bffa3e(PrintedKeywordListV144bffa3eSpec),
    PrintedKeywordListV144cb725a(PrintedKeywordListV144cb725aSpec),
    AbilityTriggerWardV1(AbilityTriggerWardV1Spec),
    RevealUntilLibrarySelection(RevealUntilLibrarySelectionSpec),
    PrintedKeywordListV144d1029f(PrintedKeywordListV144d1029fSpec),
    Life(LifeSpec),
    AbilityActivatedManaHandExileSourceV6(AbilityActivatedManaHandExileSourceV6Spec),
    PreventionDamageAllV1(PreventionDamageAllV1Spec),
    PlaceCounters(PlaceCountersSpec),
    ActivationCatalogPinnedV144f3241f(ActivationCatalogPinnedV144f3241fSpec),
    Draw4514777d(Draw4514777dSpec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    ApplySourceCharacteristicsUntilEndOfTurn4520c630(ApplySourceCharacteristicsUntilEndOfTurn4520c630Spec),
    Damage45222123(Damage45222123Spec),
    AbilityActivatedManaFixedOutputV1452ef7d0(AbilityActivatedManaFixedOutputV1452ef7d0Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    ChooseTargetPlayerGraveyardExile(ChooseTargetPlayerGraveyardExileSpec),
    Draw45393fba(Draw45393fbaSpec),
    CounterUnlessPay(CounterUnlessPaySpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ActivationCatalogPinnedV14548d471(ActivationCatalogPinnedV14548d471Spec),
    ApplySourceCharacteristicsUntilEndOfTurn4548f379(ApplySourceCharacteristicsUntilEndOfTurn4548f379Spec),
    AbilityTriggerBattleCryV1(AbilityTriggerBattleCryV1Spec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    PrintedKeywordListV14554ce06(PrintedKeywordListV14554ce06Spec),
    ContinuousAbilityFixedQueryKeywordGrantV145682055(ContinuousAbilityFixedQueryKeywordGrantV145682055Spec),
    PlacePlayerCounters(PlacePlayerCountersSpec),
    AbilityActivatedManaSpendRuleV4(AbilityActivatedManaSpendRuleV4Spec),
    ModifyPtPerBlockerBeyondFirstEot(ModifyPtPerBlockerBeyondFirstEotSpec),
    AbilityActivatedManaFixedOutputV1457cf958(AbilityActivatedManaFixedOutputV1457cf958Spec),
    DestroyAll(DestroyAllSpec),
    BecomeSaddled(BecomeSaddledSpec),
}

pub fn dispatch_w8_bulk_2_9_33(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2933Spec>> {
    if schema_version < MIN_W8_BULK_2_9_33_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_33::{key}: requires schema_version >= {MIN_W8_BULK_2_9_33_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "regenerate" => W8Bulk2933Spec::Regenerate(parse_regenerate_spec(schema_version, value)?),
        "set_life_total" => W8Bulk2933Spec::SetLifeTotal(parse_set_life_total_spec(schema_version, value)?),
        "continuous.ability.fixed-query-grant.v1" => W8Bulk2933Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, value)?),
        "ability.activated.mana.public-quantity.v1" => W8Bulk2933Spec::AbilityActivatedManaPublicQuantityV1(parse_ability_activated_mana_public_quantity_v1_spec(schema_version, value)?),
        "mill" => W8Bulk2933Spec::Mill(parse_mill_spec(schema_version, value)?),
        "draw__448b27a5" => W8Bulk2933Spec::Draw448b27a5(parse_draw_448b27a5_spec(schema_version, value)?),
        "replacement.zone.dynamic-self-entry-counter.v1" => W8Bulk2933Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, value)?),
        "damage__448e0cf2" => W8Bulk2933Spec::Damage448e0cf2(parse_damage_448e0cf2_spec(schema_version, value)?),
        "printed-keyword-list-v1__44906d21" => W8Bulk2933Spec::PrintedKeywordListV144906d21(parse_printed_keyword_list_v1_44906d21_spec(schema_version, value)?),
        "choose_option" => W8Bulk2933Spec::ChooseOption(parse_choose_option_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1__449db6bf" => W8Bulk2933Spec::ContinuousAbilityFixedQueryKeywordGrantV1449db6bf(parse_continuous_ability_fixed_query_keyword_grant_v1_449db6bf_spec(schema_version, value)?),
        "draw__44add927" => W8Bulk2933Spec::Draw44add927(parse_draw_44add927_spec(schema_version, value)?),
        "proliferate" => W8Bulk2933Spec::Proliferate(parse_proliferate_spec(schema_version, value)?),
        "printed-keyword-list-v1__44bffa3e" => W8Bulk2933Spec::PrintedKeywordListV144bffa3e(parse_printed_keyword_list_v1_44bffa3e_spec(schema_version, value)?),
        "printed-keyword-list-v1__44cb725a" => W8Bulk2933Spec::PrintedKeywordListV144cb725a(parse_printed_keyword_list_v1_44cb725a_spec(schema_version, value)?),
        "ability.trigger.ward.v1" => W8Bulk2933Spec::AbilityTriggerWardV1(parse_ability_trigger_ward_v1_spec(schema_version, value)?),
        "reveal_until_library_selection" => W8Bulk2933Spec::RevealUntilLibrarySelection(parse_reveal_until_library_selection_spec(schema_version, value)?),
        "printed-keyword-list-v1__44d1029f" => W8Bulk2933Spec::PrintedKeywordListV144d1029f(parse_printed_keyword_list_v1_44d1029f_spec(schema_version, value)?),
        "life" => W8Bulk2933Spec::Life(parse_life_spec(schema_version, value)?),
        "ability.activated.mana.hand-exile-source.v6" => W8Bulk2933Spec::AbilityActivatedManaHandExileSourceV6(parse_ability_activated_mana_hand_exile_source_v6_spec(schema_version, value)?),
        "prevention.damage.all.v1" => W8Bulk2933Spec::PreventionDamageAllV1(parse_prevention_damage_all_v1_spec(schema_version, value)?),
        "place_counters" => W8Bulk2933Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__44f3241f" => W8Bulk2933Spec::ActivationCatalogPinnedV144f3241f(parse_activation_catalog_pinned_v1_44f3241f_spec(schema_version, value)?),
        "draw__4514777d" => W8Bulk2933Spec::Draw4514777d(parse_draw_4514777d_spec(schema_version, value)?),
        "move_public_zone_set" => W8Bulk2933Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__4520c630" => W8Bulk2933Spec::ApplySourceCharacteristicsUntilEndOfTurn4520c630(parse_apply_source_characteristics_until_end_of_turn_4520c630_spec(schema_version, value)?),
        "damage__45222123" => W8Bulk2933Spec::Damage45222123(parse_damage_45222123_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__452ef7d0" => W8Bulk2933Spec::AbilityActivatedManaFixedOutputV1452ef7d0(parse_ability_activated_mana_fixed_output_v1_452ef7d0_spec(schema_version, value)?),
        "modification.cast-cost.self-public.v1" => W8Bulk2933Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, value)?),
        "choose_target_player_graveyard_exile" => W8Bulk2933Spec::ChooseTargetPlayerGraveyardExile(parse_choose_target_player_graveyard_exile_spec(schema_version, value)?),
        "draw__45393fba" => W8Bulk2933Spec::Draw45393fba(parse_draw_45393fba_spec(schema_version, value)?),
        "counter_unless_pay" => W8Bulk2933Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2933Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "activation.catalog.pinned.v1__4548d471" => W8Bulk2933Spec::ActivationCatalogPinnedV14548d471(parse_activation_catalog_pinned_v1_4548d471_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__4548f379" => W8Bulk2933Spec::ApplySourceCharacteristicsUntilEndOfTurn4548f379(parse_apply_source_characteristics_until_end_of_turn_4548f379_spec(schema_version, value)?),
        "ability.trigger.battle_cry.v1" => W8Bulk2933Spec::AbilityTriggerBattleCryV1(parse_ability_trigger_battle_cry_v1_spec(schema_version, value)?),
        "creature_power_damage" => W8Bulk2933Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?),
        "printed-keyword-list-v1__4554ce06" => W8Bulk2933Spec::PrintedKeywordListV14554ce06(parse_printed_keyword_list_v1_4554ce06_spec(schema_version, value)?),
        "continuous.ability.fixed-query-keyword-grant.v1__45682055" => W8Bulk2933Spec::ContinuousAbilityFixedQueryKeywordGrantV145682055(parse_continuous_ability_fixed_query_keyword_grant_v1_45682055_spec(schema_version, value)?),
        "place_player_counters" => W8Bulk2933Spec::PlacePlayerCounters(parse_place_player_counters_spec(schema_version, value)?),
        "ability.activated.mana.spend-rule.v4" => W8Bulk2933Spec::AbilityActivatedManaSpendRuleV4(parse_ability_activated_mana_spend_rule_v4_spec(schema_version, value)?),
        "modify_pt_per_blocker_beyond_first_eot" => W8Bulk2933Spec::ModifyPtPerBlockerBeyondFirstEot(parse_modify_pt_per_blocker_beyond_first_eot_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__457cf958" => W8Bulk2933Spec::AbilityActivatedManaFixedOutputV1457cf958(parse_ability_activated_mana_fixed_output_v1_457cf958_spec(schema_version, value)?),
        "destroy_all" => W8Bulk2933Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?),
        "become_saddled" => W8Bulk2933Spec::BecomeSaddled(parse_become_saddled_spec(schema_version, value)?),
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
        let n01 = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        let s01 = parse_regenerate_spec(6, &n01).expect("regenerate");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "regenerate", &n01).expect("dispatch"), Some(W8Bulk2933Spec::Regenerate(ref d)) if d == &s01));
        let n02 = sample_payload("{\"op\": \"set_life_total\", \"schema_version\": 1, \"scope\": \"all_active_players\", \"value\": {\"kind\": \"creatures\", \"schema_version\": 1}}");
        let s02 = parse_set_life_total_spec(6, &n02).expect("set_life_total");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "set_life_total", &n02).expect("dispatch"), Some(W8Bulk2933Spec::SetLifeTotal(ref d)) if d == &s02));
        let n03 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"sliver\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"any\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-grant.v1\", \"modifier\": {\"add_ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"creature.dies\", \"label\": \"Whenever a creature dealt damage by this creature this turn dies, put a +1/+1 counter on this creature.\", \"schema_version\": 1, \"semantic_key\": \"448037c0-20b5-4ca4-9d8f-2702b4697127:trigger:front:n1:granted\"}}]}, \"schema_version\": 1}");
        let s03 = parse_continuous_ability_fixed_query_grant_v1_spec(6, &n03).expect("continuous.ability.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "continuous.ability.fixed-query-grant.v1", &n03).expect("dispatch"), Some(W8Bulk2933Spec::ContinuousAbilityFixedQueryGrantV1(ref d)) if d == &s03));
        let n04 = sample_payload("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Choose a color. Add one mana of that color for each charge counter on Queen's Diamond. Spend this mana only to cast your commander.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Choose a color. Add one mana of that color for each charge counter on Queen's Diamond. Spend this mana only to cast your commander.\", \"sacrifice_source\": false, \"tap_source\": true}, \"output\": {\"amount\": {\"counter_name\": \"charge\", \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": null, \"schema_version\": 1, \"scope\": \"source_counter\"}, \"colors\": [\"B\", \"G\", \"R\", \"U\", \"W\"], \"kind\": \"public_quantity_mana\", \"restriction\": \"commander_spell_only\", \"schema_version\": 1, \"selection\": \"choose_one\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}");
        let s04 = parse_ability_activated_mana_public_quantity_v1_spec(6, &n04).expect("ability.activated.mana.public-quantity.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.activated.mana.public-quantity.v1", &n04).expect("dispatch"), Some(W8Bulk2933Spec::AbilityActivatedManaPublicQuantityV1(ref d)) if d == &s04));
        let n05 = sample_payload("{\"count\": 3, \"op\": \"mill\", \"player\": \"$target.0\"}");
        let s05 = parse_mill_spec(6, &n05).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "mill", &n05).expect("dispatch"), Some(W8Bulk2933Spec::Mill(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"count\": 7, \"op\": \"draw\", \"player\": \"$context.player\", \"private\": true}");
        let s06 = parse_draw_448b27a5_spec(6, &n06).expect("draw__448b27a5");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "draw__448b27a5", &n06).expect("dispatch"), Some(W8Bulk2933Spec::Draw448b27a5(ref d)) if d == &s06));
        let n07 = sample_payload("{\"amount_spec\": {\"calculation\": \"fixed_if_at_least\", \"coefficient\": 1, \"minimum\": 1, \"offset\": 0, \"quantity\": null, \"value_source\": \"controller_attacked\"}, \"counter_name\": \"+1/+1\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.dynamic-self-entry-counter.v1\", \"rule_id\": \"614.1c\", \"schema_version\": 1}");
        let s07 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n07).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "replacement.zone.dynamic-self-entry-counter.v1", &n07).expect("dispatch"), Some(W8Bulk2933Spec::ReplacementZoneDynamicSelfEntryCounterV1(ref d)) if d == &s07));
        let n08 = sample_payload("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s08 = parse_damage_448e0cf2_spec(6, &n08).expect("damage__448e0cf2");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "damage__448e0cf2", &n08).expect("dispatch"), Some(W8Bulk2933Spec::Damage448e0cf2(ref d)) if d == &s08));
        let n09 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Motivated Pony \u{2014} Trample, haste\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\", \"haste\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"68ec3b8487301f0e9071ea0e99884abca67c6f12e748b7673073d29fab3042da\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"52ad10489a0f1dd6ad7fe5751059e9e19a6c12913f13ac35b32f65aeb6e1b123\", \"source_oracle_hash\": \"c6d2c11d0b49af707878949b58a41e787ec4f423dd4ff7aba5a99301ba50e6b9\", \"source_rulings_hash\": \"6d498b4e3cec0b0c7afdaa806a492f2637492f13d3814f932a6f93ed505ad41e\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"44906d21-83cc-49ec-8505-4f7b020ac05f:static:front:n1\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"68ec3b8487301f0e9071ea0e99884abca67c6f12e748b7673073d29fab3042da\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s09 = parse_printed_keyword_list_v1_44906d21_spec(6, &n09).expect("printed-keyword-list-v1__44906d21");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "printed-keyword-list-v1__44906d21", &n09).expect("dispatch"), Some(W8Bulk2933Spec::PrintedKeywordListV144906d21(ref d)) if d == &s09));
        let n10 = sample_payload("{\"op\": \"choose_option\", \"player\": \"$controller\", \"venture\": {\"mode\": \"ordinary\", \"schema_version\": 1}}");
        let s10 = parse_choose_option_spec(6, &n10).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "choose_option", &n10).expect("dispatch"), Some(W8Bulk2933Spec::ChooseOption(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": true, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Deathtouch\"]}, \"schema_version\": 1}");
        let s11 = parse_continuous_ability_fixed_query_keyword_grant_v1_449db6bf_spec(6, &n11).expect("continuous.ability.fixed-query-keyword-grant.v1__449db6bf");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "continuous.ability.fixed-query-keyword-grant.v1__449db6bf", &n11).expect("dispatch"), Some(W8Bulk2933Spec::ContinuousAbilityFixedQueryKeywordGrantV1449db6bf(ref d)) if d == &s11));
        let n12 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s12 = parse_draw_44add927_spec(6, &n12).expect("draw__44add927");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "draw__44add927", &n12).expect("dispatch"), Some(W8Bulk2933Spec::Draw44add927(ref d)) if d == &s12));
        let n13 = sample_payload("{\"op\": \"proliferate\", \"proliferate_order_version\": 1}");
        let s13 = parse_proliferate_spec(6, &n13).expect("proliferate");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "proliferate", &n13).expect("dispatch"), Some(W8Bulk2933Spec::Proliferate(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Honored Dreyleader \u{2014} Trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"8054719fd1295796d20eedec58931acd588aa703069859228dce6b08bb4f2eec\", \"source_oracle_hash\": \"7cc95d27a4d5c76ed079658ca917d5edfbee4e04a2305b8a460bf41d4afddc21\", \"source_rulings_hash\": \"adcc51e476d81b591b3725aee471f3103ad0175aeb919c882b507e586de72939\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"44bffa3e-4d31-4f9b-829c-e2066ab2f641:static:front:n1\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s14 = parse_printed_keyword_list_v1_44bffa3e_spec(6, &n14).expect("printed-keyword-list-v1__44bffa3e");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "printed-keyword-list-v1__44bffa3e", &n14).expect("dispatch"), Some(W8Bulk2933Spec::PrintedKeywordListV144bffa3e(ref d)) if d == &s14));
        let n15 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Ancient Gold Dragon \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"7739bd586bf49fb022c12a49abe25086aa5e62a16250e6da382b63b0abf46f25\", \"source_oracle_hash\": \"843fdbb2f34076a5ad0dd8d6ad981dbab7ca6ba80827772b0502c1a333ab85fc\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"44cb725a-72fc-4e0d-b966-f0b6d33f6b79:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s15 = parse_printed_keyword_list_v1_44cb725a_spec(6, &n15).expect("printed-keyword-list-v1__44cb725a");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "printed-keyword-list-v1__44cb725a", &n15).expect("dispatch"), Some(W8Bulk2933Spec::PrintedKeywordListV144cb725a(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"ward\", \"value\": {\"generic_cost\": 2, \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.ward.v1\", \"schema_version\": 1}");
        let s16 = parse_ability_trigger_ward_v1_spec(6, &n16).expect("ability.trigger.ward.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.trigger.ward.v1", &n16).expect("dispatch"), Some(W8Bulk2933Spec::AbilityTriggerWardV1(ref d)) if d == &s16));
        let n17 = sample_payload("{\"entry_tapped\": false, \"op\": \"reveal_until_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\"], \"zones\": [\"library\"]}]], \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"random\", \"schema_version\": 1, \"selected_destination\": \"hand\", \"selection\": \"matching\", \"stop_count\": 1}");
        let s17 = parse_reveal_until_library_selection_spec(6, &n17).expect("reveal_until_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "reveal_until_library_selection", &n17).expect("dispatch"), Some(W8Bulk2933Spec::RevealUntilLibrarySelection(ref d)) if d == &s17));
        let n18 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sea Drake \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"5634fd06731f6679f43001b9791a60bb2b047b505806f6faf07b71e4ac0a246e\", \"source_oracle_hash\": \"bbcf1cf8cef46de4d1b7f7c5e4bfbba777f5a1f36489f00908dcedc20a7b84ad\", \"source_rulings_hash\": \"ebd51ab6bf75810ddadb0bcb22bdb49d321f891c9aeb4fc22e1029fc59ccc2cf\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"44d1029f-604e-44d6-89f6-bd18344f5d79:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s18 = parse_printed_keyword_list_v1_44d1029f_spec(6, &n18).expect("printed-keyword-list-v1__44d1029f");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "printed-keyword-list-v1__44d1029f", &n18).expect("dispatch"), Some(W8Bulk2933Spec::PrintedKeywordListV144d1029f(ref d)) if d == &s18));
        let n19 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"target_characteristic\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s19 = parse_life_spec(6, &n19).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "life", &n19).expect("dispatch"), Some(W8Bulk2933Spec::Life(ref d)) if d == &s19));
        let n20 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"Exile this card from your hand\", \"effect_text\": \"Add {R}.\", \"exile_source_from_hand\": true, \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Exile this card from your hand: Add {R}.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.hand-exile-source.v6\", \"schema_version\": 6}");
        let s20 = parse_ability_activated_mana_hand_exile_source_v6_spec(6, &n20).expect("ability.activated.mana.hand-exile-source.v6");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.activated.mana.hand-exile-source.v6", &n20).expect("dispatch"), Some(W8Bulk2933Spec::AbilityActivatedManaHandExileSourceV6(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"condition\": {\"scopes\": [{\"damage_kind\": \"any\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [\"creature\"], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": \"$source\"}, \"source_controller_turn_only\": false}]}, \"event\": \"damage\", \"handler_id\": \"prevention.damage.all.v1\", \"modification\": {\"amount\": \"all\"}, \"schema_version\": 1}");
        let s21 = parse_prevention_damage_all_v1_spec(6, &n21).expect("prevention.damage.all.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "prevention.damage.all.v1", &n21).expect("dispatch"), Some(W8Bulk2933Spec::PreventionDamageAllV1(ref d)) if d == &s21));
        let n22 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"level\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s22 = parse_place_counters_spec(6, &n22).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "place_counters", &n22).expect("dispatch"), Some(W8Bulk2933Spec::PlaceCounters(ref d)) if d == &s22));
        let n23 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{0}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {0}\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s23 = parse_activation_catalog_pinned_v1_44f3241f_spec(6, &n23).expect("activation.catalog.pinned.v1__44f3241f");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "activation.catalog.pinned.v1__44f3241f", &n23).expect("dispatch"), Some(W8Bulk2933Spec::ActivationCatalogPinnedV144f3241f(ref d)) if d == &s23));
        let n24 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s24 = parse_draw_4514777d_spec(6, &n24).expect("draw__4514777d");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "draw__4514777d", &n24).expect("dispatch"), Some(W8Bulk2933Spec::Draw4514777d(ref d)) if d == &s24));
        let n25 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"announced_mana_value_max\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"battlefield_controller\": \"owner\", \"battlefield_tapped\": false, \"destination\": \"battlefield\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"colors_none\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_supertypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"minimum_color_count\": null, \"numeric_characteristic\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [\"creature\", \"planeswalker\"], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 5, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s25 = parse_move_public_zone_set_spec(6, &n25).expect("move_public_zone_set");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "move_public_zone_set", &n25).expect("dispatch"), Some(W8Bulk2933Spec::MovePublicZoneSet(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"remove_keywords\": [\"First Strike\"], \"schema_version\": 11, \"toughness\": 0}");
        let s26 = parse_apply_source_characteristics_until_end_of_turn_4520c630_spec(6, &n26).expect("apply_source_characteristics_until_end_of_turn__4520c630");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "apply_source_characteristics_until_end_of_turn__4520c630", &n26).expect("dispatch"), Some(W8Bulk2933Spec::ApplySourceCharacteristicsUntilEndOfTurn4520c630(ref d)) if d == &s26));
        let n27 = sample_payload("{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s27 = parse_damage_45222123_spec(6, &n27).expect("damage__45222123");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "damage__45222123", &n27).expect("dispatch"), Some(W8Bulk2933Spec::Damage45222123(ref d)) if d == &s27));
        let n28 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"Sacrifice this creature\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Sacrifice this creature: Add {C}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s28 = parse_ability_activated_mana_fixed_output_v1_452ef7d0_spec(6, &n28).expect("ability.activated.mana.fixed-output.v1__452ef7d0");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.activated.mana.fixed-output.v1__452ef7d0", &n28).expect("dispatch"), Some(W8Bulk2933Spec::AbilityActivatedManaFixedOutputV1452ef7d0(ref d)) if d == &s28));
        let n29 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"counter_name\": null, \"kind\": \"life_difference\", \"maximum\": null, \"minimum\": null, \"queries\": [], \"require_all\": false, \"schema_version\": 2, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 1}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s29 = parse_modification_cast_cost_self_public_v1_spec(6, &n29).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "modification.cast-cost.self-public.v1", &n29).expect("dispatch"), Some(W8Bulk2933Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"op\": \"choose_target_player_graveyard_exile\", \"player\": \"$target.0\", \"selection\": {\"kind\": \"one_owned_graveyard_card\", \"schema_version\": 1}}");
        let s30 = parse_choose_target_player_graveyard_exile_spec(6, &n30).expect("choose_target_player_graveyard_exile");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "choose_target_player_graveyard_exile", &n30).expect("dispatch"), Some(W8Bulk2933Spec::ChooseTargetPlayerGraveyardExile(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s31 = parse_draw_45393fba_spec(6, &n31).expect("draw__45393fba");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "draw__45393fba", &n31).expect("dispatch"), Some(W8Bulk2933Spec::Draw45393fba(ref d)) if d == &s31));
        let n32 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_basic_land_types\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"counter_unless_pay\", \"player\": \"$target.current_controller.0\", \"schema_version\": 3, \"stack\": \"$target.0\"}");
        let s32 = parse_counter_unless_pay_spec(6, &n32).expect("counter_unless_pay");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "counter_unless_pay", &n32).expect("dispatch"), Some(W8Bulk2933Spec::CounterUnlessPay(ref d)) if d == &s32));
        let n33 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"effects\": [{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s33 = parse_offer_optional_mana_payment_spec(6, &n33).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "offer_optional_mana_payment", &n33).expect("dispatch"), Some(W8Bulk2933Spec::OfferOptionalManaPayment(ref d)) if d == &s33));
        let n34 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_conditions\": [], \"activation_limit\": null, \"builtin_semantic_key\": \"builtin:equip\", \"choices\": [], \"color_set_mana_output\": null, \"complex_symbols\": [], \"cost_text\": \"{3}\", \"crew_threshold\": null, \"discard_source\": false, \"dynamic_mana_output\": null, \"effect_text\": \"Attach this Equipment to target creature you control. Activate only as a sorcery.\", \"energy_payment\": 0, \"exile_source\": false, \"fixed_mana_outputs\": [], \"generic_reduction_per_legendary_creature\": 0, \"library_search_types\": [], \"life_payment\": 0, \"line_index\": 1, \"loyalty_delta\": null, \"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 0, \"U\": 0, \"W\": 0}, \"mana_ability\": false, \"mana_spend_restriction\": null, \"oracle_line\": \"Equip {3}\", \"sacrifice_source\": false, \"schema_version\": 1, \"sorcery_speed\": true, \"tap_source\": false, \"target_schema\": {\"categories\": [\"permanent\"], \"controller\": \"you\", \"count\": 1, \"creature\": true, \"zones\": [\"battlefield\"]}, \"uncompiled_costs\": [], \"untap_source\": false, \"zones\": [\"battlefield\"]}, \"event\": \"activate\", \"handler_id\": \"activation.catalog.pinned.v1\", \"schema_version\": 1}");
        let s34 = parse_activation_catalog_pinned_v1_4548d471_spec(6, &n34).expect("activation.catalog.pinned.v1__4548d471");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "activation.catalog.pinned.v1__4548d471", &n34).expect("dispatch"), Some(W8Bulk2933Spec::ActivationCatalogPinnedV14548d471(ref d)) if d == &s34));
        let n35 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": {\"kind\": \"source_attachment\", \"relation\": \"equipped_object\", \"required_card_type\": \"permanent\", \"schema_version\": 2}, \"keywords\": [\"Hexproof\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s35 = parse_apply_source_characteristics_until_end_of_turn_4548f379_spec(6, &n35).expect("apply_source_characteristics_until_end_of_turn__4548f379");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "apply_source_characteristics_until_end_of_turn__4548f379", &n35).expect("dispatch"), Some(W8Bulk2933Spec::ApplySourceCharacteristicsUntilEndOfTurn4548f379(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"combat_keyword_trigger\", \"value\": {\"amount\": 1, \"kind\": \"battle_cry\", \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.battle_cry.v1\", \"schema_version\": 1}");
        let s36 = parse_ability_trigger_battle_cry_v1_spec(6, &n36).expect("ability.trigger.battle_cry.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.trigger.battle_cry.v1", &n36).expect("dispatch"), Some(W8Bulk2933Spec::AbilityTriggerBattleCryV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"kind\": \"bite\", \"op\": \"creature_power_damage\", \"power_multiplier\": 2, \"schema_version\": 2, \"source\": \"$target.0\", \"source_lki\": null, \"target\": \"$target.1\", \"target_must_be_creature\": true}");
        let s37 = parse_creature_power_damage_spec(6, &n37).expect("creature_power_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "creature_power_damage", &n37).expect("dispatch"), Some(W8Bulk2933Spec::CreaturePowerDamage(ref d)) if d == &s37));
        let n38 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sheltering Ancient \u{2014} Trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"a8a276d9f08b8c0d2fb3b3f1a4060ee5a45ac034e1aeff9386e6e7bbf04d6ee5\", \"source_oracle_hash\": \"6709457ea2d503877b0fa11d9499c263b06bcf6ea51e364ba9a4a45289d2c238\", \"source_rulings_hash\": \"76108f0dcfb4e52a7cc6a986681461e7bcb8942311686a10c4eeb960fa386147\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"4554ce06-4992-4689-8a40-558a1545b968:static:front:n1\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s38 = parse_printed_keyword_list_v1_4554ce06_spec(6, &n38).expect("printed-keyword-list-v1__4554ce06");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "printed-keyword-list-v1__4554ce06", &n38).expect("dispatch"), Some(W8Bulk2933Spec::PrintedKeywordListV14554ce06(ref d)) if d == &s38));
        let n39 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"mount\", \"vehicle\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Haste\"]}, \"schema_version\": 1}");
        let s39 = parse_continuous_ability_fixed_query_keyword_grant_v1_45682055_spec(6, &n39).expect("continuous.ability.fixed-query-keyword-grant.v1__45682055");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "continuous.ability.fixed-query-keyword-grant.v1__45682055", &n39).expect("dispatch"), Some(W8Bulk2933Spec::ContinuousAbilityFixedQueryKeywordGrantV145682055(ref d)) if d == &s39));
        let n40 = sample_payload("{\"amount\": 1, \"counter\": \"poison\", \"op\": \"place_player_counters\", \"source\": \"$source\", \"subjects\": \"target\", \"target\": \"$context.defending_player\"}");
        let s40 = parse_place_player_counters_spec(6, &n40).expect("place_player_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "place_player_counters", &n40).expect("dispatch"), Some(W8Bulk2933Spec::PlacePlayerCounters(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add two mana in any combination of colors. Spend this mana only to cast spells from exile.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 2}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 1}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 2, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 2, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 2, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 2, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add two mana in any combination of colors. Spend this mana only to cast spells from exile.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-spend-rule-v2|cast_from_exile\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.spend-rule.v4\", \"schema_version\": 4}");
        let s41 = parse_ability_activated_mana_spend_rule_v4_spec(6, &n41).expect("ability.activated.mana.spend-rule.v4");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.activated.mana.spend-rule.v4", &n41).expect("dispatch"), Some(W8Bulk2933Spec::AbilityActivatedManaSpendRuleV4(ref d)) if d == &s41));
        let n42 = sample_payload("{\"blocked_shrink_beyond_first\": {\"duration\": \"until_end_of_turn\", \"power_delta\": -1, \"toughness_delta\": -1}, \"blocked_shrink_beyond_first_version\": 1, \"op\": \"modify_pt_per_blocker_beyond_first_eot\"}");
        let s42 = parse_modify_pt_per_blocker_beyond_first_eot_spec(6, &n42).expect("modify_pt_per_blocker_beyond_first_eot");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "modify_pt_per_blocker_beyond_first_eot", &n42).expect("dispatch"), Some(W8Bulk2933Spec::ModifyPtPerBlockerBeyondFirstEot(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability\": {\"ability_id\": \"ab5\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {G}.\", \"life_payment\": 0, \"line_index\": 4, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {G}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s43 = parse_ability_activated_mana_fixed_output_v1_457cf958_spec(6, &n43).expect("ability.activated.mana.fixed-output.v1__457cf958");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "ability.activated.mana.fixed-output.v1__457cf958", &n43).expect("dispatch"), Some(W8Bulk2933Spec::AbilityActivatedManaFixedOutputV1457cf958(ref d)) if d == &s43));
        let n44 = sample_payload("{\"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"mana_value_filter\": {\"comparison\": \"at_most\", \"schema_version\": 1, \"value\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}}, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}");
        let s44 = parse_destroy_all_spec(6, &n44).expect("destroy_all");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "destroy_all", &n44).expect("dispatch"), Some(W8Bulk2933Spec::DestroyAll(ref d)) if d == &s44));
        let n45 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"become_saddled\"}");
        let s45 = parse_become_saddled_spec(6, &n45).expect("become_saddled");
        assert!(matches!(dispatch_w8_bulk_2_9_33(6, "become_saddled", &n45).expect("dispatch"), Some(W8Bulk2933Spec::BecomeSaddled(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        assert!(parse_regenerate_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_33(5, "regenerate", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_regenerate_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("card");
        assert!(parse_regenerate_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_regenerate_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_33(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
