//! W8_HOOKLIST:
//! Additive Wave 8Y-13 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 32)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `2` or `3`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8y_13_bulk_2_9_32.json`).
//!
//! Covered families (45 total):
//!  1. `choose_cards_apnap` (`ChooseCardsApnapSpec`) — Zhang Liao, Hero of Hefei (244541f6-cbfc-4e89-9156-64e412f745a7)
//!  2. `ability.static.declaration-requirement.v1` (`AbilityStaticDeclarationRequirementV1Spec`) — Nath's Elite (2445fb97-a9c9-4078-8a8e-64b8c3951c4a)
//!  3. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Wild Cantor (24472823-d33c-4d96-add1-233116f6f4f7)
//!  4. `ability.activated.mana.fixed-output.v1__24542d66` (`AbilityActivatedManaFixedOutputV124542d66Spec`) — Chronatog Totem (24542d66-e67a-4403-91a8-bb4231ea1f50)
//!  5. `casting.morph.fixed-mana.v1` (`CastingMorphFixedManaV1Spec`) — Tribal Forcemage (245934d9-c7b7-4a97-9c56-7760d934ef27)
//!  6. `destroy` (`DestroySpec`) — Phyrexian Reaper (245c3681-fc47-47fe-b6e5-34c96315c135)
//!  7. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) — Delney, Streetwise Lookout (245d0ccf-87b6-460a-8b99-9e2079f2d375)
//!  8. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Primal Empathy (24645d9e-5e6d-411d-be41-c2bd1659937f)
//!  9. `ability.static.bound-declaration-rules.v1` (`AbilityStaticBoundDeclarationRulesV1Spec`) — Goblin Rabblemaster (24661b81-6bee-4ad8-b3ab-53cb65005c51)
//!  10. `ability.static.flash.v1` (`AbilityStaticFlashV1Spec`) — Errant and Giada (24697554-02fa-48ba-b51d-6bba3f85c293)
//!  11. `choose_mana` (`ChooseManaSpec`) — Cosmic Crucible (2469c0b7-a045-4733-bf53-28f3fdbe3797)
//!  12. `damage` (`DamageSpec`) — Narset's Rebuke (247075c5-62f8-41a1-91b3-562ff0aabb30)
//!  13. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Briar Patch (247793af-be9e-47c7-8887-e99e49478b0b)
//!  14. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) — Time Beetle (247a0c13-c611-4c00-bedf-ecf7ea6bb956)
//!  15. `damage_fixed_set` (`DamageFixedSetSpec`) — Burning Sun's Avatar (248d7759-aa73-4430-aa86-d45dc607944b)
//!  16. `printed-keyword-list-v1__24919141` (`PrintedKeywordListV124919141Spec`) — Sigarda, Champion of Light (24919141-82d2-42ad-963c-e53511a868b3)
//!  17. `life` (`LifeSpec`) — Life Chisel (2493fe65-2ecb-418f-8e4e-797f83475c73)
//!  18. `continuous.ability.fixed-query-grant.v1` (`ContinuousAbilityFixedQueryGrantV1Spec`) — Extraction Integrant (24964ce8-1eec-49b3-9db1-b895bc686ec5)
//!  19. `ability.activated.mana.fixed-output.v1__249fdd3e` (`AbilityActivatedManaFixedOutputV1249fdd3eSpec`) — The Seedcore (249fdd3e-376c-4ec2-a612-4353e0e61ee2)
//!  20. `replacement.zone.dynamic-self-entry-counter.v1` (`ReplacementZoneDynamicSelfEntryCounterV1Spec`) — Cruel Administrator (24a691f3-88dc-47a5-b5cd-e02bb8026470)
//!  21. `apply_source_characteristics_until_end_of_turn__24adb147` (`ApplySourceCharacteristicsUntilEndOfTurn24adb147Spec`) — Loxodon Lifechanter (24adb147-95b2-4854-86a5-17d43f904601)
//!  22. `set_life_total` (`SetLifeTotalSpec`) — Repay in Kind (24b8177f-5697-4465-9305-cb84307972ae)
//!  23. `p2_b7_03_consuming_tide` (`P2B703ConsumingTideSpec`) — Consuming Tide (24cd8f54-c1d4-4040-93bf-a7b9b719ac30)
//!  24. `create_token` (`CreateTokenSpec`) — Proven Combatant (24ce3dbe-2b61-43a6-ab16-32b37e385127)
//!  25. `printed-keyword-list-v1__24d194d3` (`PrintedKeywordListV124d194d3Spec`) — Chancellor Gorkon (24d194d3-f83a-496b-921a-77c09c68b0e1)
//!  26. `add_types_until_end_of_turn` (`AddTypesUntilEndOfTurnSpec`) — Parhelion II (24d22bcb-8a77-4c47-a508-6f4bc093c1d0)
//!  27. `printed-keyword-list-v1__24d2e266` (`PrintedKeywordListV124d2e266Spec`) — Basilica Guards (24d2e266-2dcb-40f1-a465-cfc63e9aa6ae)
//!  28. `continuous.ability.fixed-query-grant.v1__24e39d26` (`ContinuousAbilityFixedQueryGrantV124e39d26Spec`) — Legion Loyalty (24e39d26-6a2b-461e-b194-bda575bcf898)
//!  29. `action.draw.miracle-reveal.v1` (`ActionDrawMiracleRevealV1Spec`) — Sister Repentia (24e9a1cb-b58b-491f-9d08-3f039a86851e)
//!  30. `ability.activated.mana.fixed-output.v1__24ee57b5` (`AbilityActivatedManaFixedOutputV124ee57b5Spec`) — Mardu Devotee (24ee57b5-a505-4264-97ca-8b8dfb12298e)
//!  31. `untap_targets` (`UntapTargetsSpec`) — Ley Weaver (24f1f0e9-8c9b-4f32-95ec-7af883bbeef4)
//!  32. `creature_power_damage` (`CreaturePowerDamageSpec`) — Wave of Reckoning (24f7143c-d43a-4120-baa0-0235b15d8186)
//!  33. `draw` (`DrawSpec`) — Dismantling Wave (25012c1f-c069-43d7-b930-a3a5a7eb1389)
//!  34. `ability.activated.mana.fixed-output.v1__250cb58b` (`AbilityActivatedManaFixedOutputV1250cb58bSpec`) — Creeping Tar Pit (250cb58b-2924-4dff-92fe-ac0ebbbeb218)
//!  35. `permission.action.hand-visibility.v1` (`PermissionActionHandVisibilityV1Spec`) — Revelation (251ff4e4-3be4-424e-8dd7-eb4ede7b415c)
//!  36. `create_token__253bec96` (`CreateToken253bec96Spec`) — Heart-Piercer Manticore (253bec96-108c-4880-9c04-8bc99ceafa64)
//!  37. `search` (`SearchSpec`) — Apex Witchstalker (253d0cf7-65d3-4f13-aaf2-aae5bb60ac46)
//!  38. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Port Inspector (25450b06-3065-4b4f-975e-586d045e5815)
//!  39. `ability.activated.mana.fixed-output.v1__2549bc57` (`AbilityActivatedManaFixedOutputV12549bc57Spec`) — Myriad Landscape (2549bc57-9ffb-4053-9f10-f2a5f792b845)
//!  40. `printed-keyword-list-v1__254f87cc` (`PrintedKeywordListV1254f87ccSpec`) — Worldspine Wurm (254f87cc-e0c2-484d-b5e8-1ea8c366990c)
//!  41. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) — This Town Ain't Big Enough (2550c2ae-834d-46e7-9ab4-d7bf7bfa6a78)
//!  42. `place_counters` (`PlaceCountersSpec`) — Ratchet Bomb (255d752a-8251-4e4c-99d6-4a1648de1474)
//!  43. `ability.activated.mana.fixed-output.v1__256a7f54` (`AbilityActivatedManaFixedOutputV1256a7f54Spec`) — Spawnbed Protector (256a7f54-0e8e-4d22-a0f7-ff2830e8884e)
//!  44. `ability.static.flash.v1__256e094a` (`AbilityStaticFlashV1256e094aSpec`) — Thought Sponge (256e094a-a9e8-42d9-90e2-7a24ed85e426)
//!  45. `ability.activated.mana.fixed-output.v1__25712827` (`AbilityActivatedManaFixedOutputV125712827Spec`) — Crowded Crypt (25712827-626a-484d-bc52-f3bd6087857f)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_32;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_32_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_32::dispatch_w8_bulk_2_9_32`
//!      (or directly to `super::w8_bulk_2_9_32::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_32_SCHEMA_VERSION: u16 = 6;

const K01_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K02_ABILITY_STATIC_DECLARATION_REQUIREMENT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K03_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K04_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_24542D66_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K05_CASTING_MORPH_FIXED_MANA_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "morph", "requires_complete_card_program", "schema_version"];
const K06_DESTROY_EXACT_KEYS: &[&str] = &["card", "op", "regeneration_prohibited"];
const K07_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K08_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K09_ABILITY_STATIC_BOUND_DECLARATION_RULES_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K10_ABILITY_STATIC_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K11_CHOOSE_MANA_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version", "selection", "source"];
const K12_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "death_exile_scope", "op", "source", "target"];
const K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K14_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K15_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K16_PRINTED_KEYWORD_LIST_V1_24919141_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K17_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K18_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K19_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_249FDD3E_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K20_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_24ADB147_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K22_SET_LIFE_TOTAL_EXACT_KEYS: &[&str] = &["op", "schema_version", "scope", "value"];
const K23_P2_B7_03_CONSUMING_TIDE_EXACT_KEYS: &[&str] = &["op", "p2_b7_03_version", "player"];
const K24_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K25_PRINTED_KEYWORD_LIST_V1_24D194D3_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K26_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "types"];
const K27_PRINTED_KEYWORD_LIST_V1_24D2E266_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K28_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_24E39D26_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K29_ACTION_DRAW_MIRACLE_REVEAL_V1_EXACT_KEYS: &[&str] = &["cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K30_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_24EE57B5_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K31_UNTAP_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K32_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "schema_version"];
const K33_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K34_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_250CB58B_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K35_PERMISSION_ACTION_HAND_VISIBILITY_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "scope"];
const K36_CREATE_TOKEN_253BEC96_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K37_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K38_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K39_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_2549BC57_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K40_PRINTED_KEYWORD_LIST_V1_254F87CC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K41_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K42_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_256A7F54_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K44_ABILITY_STATIC_FLASH_V1_256E094A_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_25712827_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementV1SpecFragmentValue {
    pub declaration: String,
    pub kind: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticDeclarationRequirementV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRequirementV1Spec {
    pub event: String,
    pub fragment: AbilityStaticDeclarationRequirementV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItem {
    pub bundle: Value,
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
    pub modes: Vec<AbilityActivatedManaFixedOutputV1SpecAbilityModesItem>,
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
pub struct AbilityActivatedManaFixedOutputV124542d66SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV124542d66SpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124542d66SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV124542d66SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124542d66SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV124542d66SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV124542d66SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124542d66Spec {
    pub ability: AbilityActivatedManaFixedOutputV124542d66SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingMorphFixedManaV1SpecMorphRequirements {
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
pub struct CastingMorphFixedManaV1SpecMorph {
    pub requirements: CastingMorphFixedManaV1SpecMorphRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingMorphFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub morph: CastingMorphFixedManaV1SpecMorph,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
    pub regeneration_prohibited: bool,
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
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposingStat {
    pub operand: String,
    pub operator: String,
    pub stat: String,
    pub value: i64,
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
    pub stat: AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposingStat,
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
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubjectStat {
    pub operand: String,
    pub operator: String,
    pub stat: String,
    pub value: i64,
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
    pub stat: AbilityStaticDeclarationRestrictionV1SpecFragmentValueSubjectStat,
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
    pub condition: Option<Value>,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching,
    pub mode: String,
    pub opposing: AbilityStaticDeclarationRestrictionV1SpecFragmentValueOpposing,
    pub option_relation: String,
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
pub struct ApplyIfPublicConditionSpecCondition {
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
pub struct ApplyIfPublicConditionSpecEffectsItem {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItemSelector {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub types_all: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItemThenItem {
    pub amount: i64,
    pub counter: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub controlled_creature_counter_choice: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub prompt: String,
    pub selector: ApplyIfPublicConditionSpecOtherwiseEffectsItemSelector,
    pub then: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItemThenItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBoundDeclarationRulesV1SpecFragmentValueQuery {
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
pub struct AbilityStaticBoundDeclarationRulesV1SpecFragmentValueRulesItemValue {
    pub declaration: String,
    pub kind: String,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBoundDeclarationRulesV1SpecFragmentValueRulesItem {
    pub kind: String,
    pub value: AbilityStaticBoundDeclarationRulesV1SpecFragmentValueRulesItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBoundDeclarationRulesV1SpecFragmentValue {
    pub controller: String,
    pub exclude_source: bool,
    pub query: AbilityStaticBoundDeclarationRulesV1SpecFragmentValueQuery,
    pub rules: Vec<AbilityStaticBoundDeclarationRulesV1SpecFragmentValueRulesItem>,
    pub schema_version: i64,
    pub scope: String,
    pub source_condition: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBoundDeclarationRulesV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticBoundDeclarationRulesV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticBoundDeclarationRulesV1Spec {
    pub event: String,
    pub fragment: AbilityStaticBoundDeclarationRulesV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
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
pub struct ChooseManaSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub selection: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub death_exile_scope: String,
    pub op: String,
    pub source: String,
    pub target: String,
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
pub struct DamageFixedSetSpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: DamageFixedSetSpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV124919141SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV124919141SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124919141SpecTrustClosure {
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
pub struct PrintedKeywordListV124919141Spec {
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
    pub runtime: PrintedKeywordListV124919141SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV124919141SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV124919141SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV124919141SpecTrustClosure,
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
pub struct ContinuousAbilityFixedQueryGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub add_ability_fragments: Vec<ContinuousAbilityFixedQueryGrantV1SpecModifierAddAbilityFragmentsItem>,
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
pub struct AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1249fdd3eSpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV1249fdd3eSpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1249fdd3eSpec {
    pub ability: AbilityActivatedManaFixedOutputV1249fdd3eSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurn24adb147SpecPower {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn24adb147SpecToughness {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn24adb147Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurn24adb147SpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurn24adb147SpecToughness,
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
pub struct P2B703ConsumingTideSpec {
    pub op: String,
    pub p2_b7_03_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<String>,
    pub colors: Vec<String>,
    pub creature_subtypes: Option<Value>,
    pub power: i64,
    pub remove_legendary: bool,
    pub remove_mana_cost: bool,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCopySpec {
    pub cleanup: String,
    pub exception: CreateTokenSpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub controller: String,
    pub copy_spec: CreateTokenSpecCopySpec,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV124d194d3SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV124d194d3SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d194d3SpecTrustClosure {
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
pub struct PrintedKeywordListV124d194d3Spec {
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
    pub runtime: PrintedKeywordListV124d194d3SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV124d194d3SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV124d194d3SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV124d194d3SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AddTypesUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV124d2e266SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV124d2e266SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV124d2e266SpecTrustClosure {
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
pub struct PrintedKeywordListV124d2e266Spec {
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
    pub runtime: PrintedKeywordListV124d2e266SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV124d2e266SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV124d2e266SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV124d2e266SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV124e39d26SpecConditionPredicate {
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
pub struct ContinuousAbilityFixedQueryGrantV124e39d26SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryGrantV124e39d26SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV124e39d26SpecModifierAddAbilityFragmentsItemValue {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV124e39d26SpecModifierAddAbilityFragmentsItem {
    pub kind: String,
    pub value: ContinuousAbilityFixedQueryGrantV124e39d26SpecModifierAddAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV124e39d26SpecModifier {
    pub add_ability_fragments: Vec<ContinuousAbilityFixedQueryGrantV124e39d26SpecModifierAddAbilityFragmentsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV124e39d26Spec {
    pub condition: ContinuousAbilityFixedQueryGrantV124e39d26SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryGrantV124e39d26SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActionDrawMiracleRevealV1SpecCostManaCost {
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
pub struct ActionDrawMiracleRevealV1SpecCost {
    pub cost_text: String,
    pub mana_cost: ActionDrawMiracleRevealV1SpecCostManaCost,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActionDrawMiracleRevealV1Spec {
    pub cost: ActionDrawMiracleRevealV1SpecCost,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124ee57b5SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV124ee57b5SpecAbilityModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124ee57b5SpecAbility {
    pub ability_id: String,
    pub activation_limit: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV124ee57b5SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV124ee57b5SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV124ee57b5Spec {
    pub ability: AbilityActivatedManaFixedOutputV124ee57b5SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub schema_version: i64,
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
pub struct AbilityActivatedManaFixedOutputV1250cb58bSpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1250cb58bSpecAbilityModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1250cb58bSpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1250cb58bSpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV1250cb58bSpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1250cb58bSpec {
    pub ability: AbilityActivatedManaFixedOutputV1250cb58bSpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionHandVisibilityV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken253bec96SpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<String>,
    pub colors: Vec<String>,
    pub creature_subtypes: Option<Value>,
    pub power: Option<Value>,
    pub remove_legendary: bool,
    pub remove_mana_cost: bool,
    pub schema_version: i64,
    pub toughness: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken253bec96SpecCopySpec {
    pub cleanup: String,
    pub creation_origin: String,
    pub exception: CreateToken253bec96SpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken253bec96Spec {
    pub controller: String,
    pub copy_spec: CreateToken253bec96SpecCopySpec,
    pub op: String,
    pub quantity: i64,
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
pub struct OfferOptionalEffectSpecEffectsItem {
    pub action: String,
    pub defending_hand_observation_version: i64,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: Option<Value>,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<OfferOptionalEffectSpecEffectsItem>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV12549bc57SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV12549bc57SpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV12549bc57SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV12549bc57SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV12549bc57SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV12549bc57SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV12549bc57SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV12549bc57Spec {
    pub ability: AbilityActivatedManaFixedOutputV12549bc57SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecRuntimeProvenance {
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
    pub source_span: PrintedKeywordListV1254f87ccSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1254f87ccSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1254f87ccSpecTrustClosure {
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
pub struct PrintedKeywordListV1254f87ccSpec {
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
    pub runtime: PrintedKeywordListV1254f87ccSpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1254f87ccSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1254f87ccSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1254f87ccSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1256a7f54SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV1256a7f54SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1256a7f54Spec {
    pub ability: AbilityActivatedManaFixedOutputV1256a7f54SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1256e094aSpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1256e094aSpec {
    pub event: String,
    pub handler_id: String,
    pub permission: AbilityStaticFlashV1256e094aSpecPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV125712827SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedOutputV125712827SpecAbilityModesItemBundle {
    pub B: i64,
    pub C: i64,
    pub G: i64,
    pub R: i64,
    pub U: i64,
    pub W: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV125712827SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV125712827SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV125712827SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedOutputV125712827SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedOutputV125712827SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV125712827Spec {
    pub ability: AbilityActivatedManaFixedOutputV125712827SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (45 families, schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_cards_apnap: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_cards_apnap: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K01_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_cards_apnap: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("choose_cards_apnap") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_cards_apnap: expected op == choose_cards_apnap, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_cards_apnap: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_static_declaration_requirement_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRequirementV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-requirement.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-requirement.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K02_ABILITY_STATIC_DECLARATION_REQUIREMENT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-requirement.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.static.declaration-requirement.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-requirement.v1: expected handler_id == ability.static.declaration-requirement.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRequirementV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-requirement.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K03_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_24542d66_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV124542d66Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24542d66: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24542d66: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K04_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_24542D66_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24542d66: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24542d66: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV124542d66Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24542d66: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_casting_morph_fixed_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingMorphFixedManaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::casting.morph.fixed-mana.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::casting.morph.fixed-mana.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K05_CASTING_MORPH_FIXED_MANA_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::casting.morph.fixed-mana.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("casting.morph.fixed-mana.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::casting.morph.fixed-mana.v1: expected handler_id == casting.morph.fixed-mana.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<CastingMorphFixedManaV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::casting.morph.fixed-mana.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::destroy: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::destroy: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K06_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::destroy: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("destroy") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::destroy: expected op == destroy, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<DestroySpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::destroy: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-restriction.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-restriction.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K07_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-restriction.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.static.declaration-restriction.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-restriction.v1: expected handler_id == ability.static.declaration-restriction.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.declaration-restriction.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_if_public_condition: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K08_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_if_public_condition: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("apply_if_public_condition") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_if_public_condition: expected op == apply_if_public_condition, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_if_public_condition: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_static_bound_declaration_rules_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticBoundDeclarationRulesV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.bound-declaration-rules.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.bound-declaration-rules.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K09_ABILITY_STATIC_BOUND_DECLARATION_RULES_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.bound-declaration-rules.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.static.bound-declaration-rules.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.bound-declaration-rules.v1: expected handler_id == ability.static.bound-declaration-rules.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityStaticBoundDeclarationRulesV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.bound-declaration-rules.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_static_flash_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticFlashV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K10_ABILITY_STATIC_FLASH_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.static.flash.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1: expected handler_id == ability.static.flash.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_choose_mana_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseManaSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_mana: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_mana: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K11_CHOOSE_MANA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_mana: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("choose_mana") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_mana: expected op == choose_mana, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ChooseManaSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::choose_mana: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::damage: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K12_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("damage") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage: expected op == damage, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<DamageSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::damage: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn: expected op == apply_source_characteristics_until_end_of_turn, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K14_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("ability_id").and_then(Value::as_str);
    if actual_tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1: expected ability_id == static:front:n1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage_fixed_set: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::damage_fixed_set: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K15_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage_fixed_set: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("damage_fixed_set") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::damage_fixed_set: expected op == damage_fixed_set, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<DamageFixedSetSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::damage_fixed_set: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_printed_keyword_list_v1_24919141_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV124919141Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24919141: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24919141: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K16_PRINTED_KEYWORD_LIST_V1_24919141_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24919141: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("ability_id").and_then(Value::as_str);
    if actual_tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24919141: expected ability_id == static:front:n1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV124919141Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24919141: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::life: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::life: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K17_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::life: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("life") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::life: expected op == life, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<LifeSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::life: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K18_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("continuous.ability.fixed-query-grant.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1: expected handler_id == continuous.ability.fixed-query-grant.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryGrantV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_249fdd3e_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1249fdd3eSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__249fdd3e: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__249fdd3e: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K19_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_249FDD3E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__249fdd3e: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__249fdd3e: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1249fdd3eSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__249fdd3e: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::replacement.zone.dynamic-self-entry-counter.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::replacement.zone.dynamic-self-entry-counter.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K20_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::replacement.zone.dynamic-self-entry-counter.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("replacement.zone.dynamic-self-entry-counter.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::replacement.zone.dynamic-self-entry-counter.v1: expected handler_id == replacement.zone.dynamic-self-entry-counter.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ReplacementZoneDynamicSelfEntryCounterV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::replacement.zone.dynamic-self-entry-counter.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_24adb147_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn24adb147Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn__24adb147: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn__24adb147: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_24ADB147_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn__24adb147: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("apply_source_characteristics_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn__24adb147: expected op == apply_source_characteristics_until_end_of_turn, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn24adb147Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::apply_source_characteristics_until_end_of_turn__24adb147: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_set_life_total_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SetLifeTotalSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::set_life_total: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::set_life_total: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K22_SET_LIFE_TOTAL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::set_life_total: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("set_life_total") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::set_life_total: expected op == set_life_total, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<SetLifeTotalSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::set_life_total: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_p2_b7_03_consuming_tide_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B703ConsumingTideSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::p2_b7_03_consuming_tide: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::p2_b7_03_consuming_tide: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K23_P2_B7_03_CONSUMING_TIDE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::p2_b7_03_consuming_tide: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("p2_b7_03_consuming_tide") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::p2_b7_03_consuming_tide: expected op == p2_b7_03_consuming_tide, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<P2B703ConsumingTideSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::p2_b7_03_consuming_tide: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K24_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("create_token") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token: expected op == create_token, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_printed_keyword_list_v1_24d194d3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV124d194d3Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d194d3: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d194d3: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K25_PRINTED_KEYWORD_LIST_V1_24D194D3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d194d3: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("ability_id").and_then(Value::as_str);
    if actual_tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d194d3: expected ability_id == static:front:n1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV124d194d3Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d194d3: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_add_types_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::add_types_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::add_types_until_end_of_turn: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K26_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::add_types_until_end_of_turn: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("add_types_until_end_of_turn") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::add_types_until_end_of_turn: expected op == add_types_until_end_of_turn, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AddTypesUntilEndOfTurnSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::add_types_until_end_of_turn: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_printed_keyword_list_v1_24d2e266_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV124d2e266Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d2e266: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d2e266: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K27_PRINTED_KEYWORD_LIST_V1_24D2E266_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d2e266: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("ability_id").and_then(Value::as_str);
    if actual_tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d2e266: expected ability_id == static:front:n1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV124d2e266Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__24d2e266: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_continuous_ability_fixed_query_grant_v1_24e39d26_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV124e39d26Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1__24e39d26: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1__24e39d26: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K28_CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_24E39D26_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1__24e39d26: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("continuous.ability.fixed-query-grant.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1__24e39d26: expected handler_id == continuous.ability.fixed-query-grant.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryGrantV124e39d26Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::continuous.ability.fixed-query-grant.v1__24e39d26: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_action_draw_miracle_reveal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActionDrawMiracleRevealV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::action.draw.miracle-reveal.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::action.draw.miracle-reveal.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K29_ACTION_DRAW_MIRACLE_REVEAL_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::action.draw.miracle-reveal.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("action.draw.miracle-reveal.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::action.draw.miracle-reveal.v1: expected handler_id == action.draw.miracle-reveal.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ActionDrawMiracleRevealV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::action.draw.miracle-reveal.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_24ee57b5_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV124ee57b5Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24ee57b5: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24ee57b5: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K30_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_24EE57B5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24ee57b5: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24ee57b5: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV124ee57b5Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__24ee57b5: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_untap_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UntapTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::untap_targets: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::untap_targets: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K31_UNTAP_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::untap_targets: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("untap_targets") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::untap_targets: expected op == untap_targets, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<UntapTargetsSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::untap_targets: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::creature_power_damage: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::creature_power_damage: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K32_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::creature_power_damage: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("creature_power_damage") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::creature_power_damage: expected op == creature_power_damage, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<CreaturePowerDamageSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::creature_power_damage: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::draw: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::draw: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K33_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::draw: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("draw") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::draw: expected op == draw, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<DrawSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::draw: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_250cb58b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1250cb58bSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__250cb58b: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__250cb58b: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K34_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_250CB58B_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__250cb58b: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__250cb58b: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1250cb58bSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__250cb58b: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_permission_action_hand_visibility_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionActionHandVisibilityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::permission.action.hand-visibility.v1: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::permission.action.hand-visibility.v1: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K35_PERMISSION_ACTION_HAND_VISIBILITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::permission.action.hand-visibility.v1: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("permission.action.hand-visibility.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::permission.action.hand-visibility.v1: expected handler_id == permission.action.hand-visibility.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PermissionActionHandVisibilityV1Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::permission.action.hand-visibility.v1: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_create_token_253bec96_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateToken253bec96Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token__253bec96: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token__253bec96: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K36_CREATE_TOKEN_253BEC96_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token__253bec96: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("create_token") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token__253bec96: expected op == create_token, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<CreateToken253bec96Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::create_token__253bec96: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_search_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::search: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::search: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K37_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::search: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("search") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::search: expected op == search, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<SearchSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::search: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::offer_optional_effect: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K38_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::offer_optional_effect: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("offer_optional_effect") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::offer_optional_effect: expected op == offer_optional_effect, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::offer_optional_effect: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_2549bc57_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV12549bc57Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__2549bc57: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__2549bc57: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K39_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_2549BC57_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__2549bc57: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__2549bc57: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV12549bc57Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__2549bc57: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_printed_keyword_list_v1_254f87cc_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PrintedKeywordListV1254f87ccSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__254f87cc: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__254f87cc: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K40_PRINTED_KEYWORD_LIST_V1_254F87CC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__254f87cc: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("ability_id").and_then(Value::as_str);
    if actual_tag != Some("static:front:n1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__254f87cc: expected ability_id == static:front:n1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1254f87ccSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::printed-keyword-list-v1__254f87cc: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::return_permanent_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::return_permanent_targets_to_owner_hand: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K41_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::return_permanent_targets_to_owner_hand: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("return_permanent_targets_to_owner_hand") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::return_permanent_targets_to_owner_hand: expected op == return_permanent_targets_to_owner_hand, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::return_permanent_targets_to_owner_hand: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::place_counters: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K42_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::place_counters: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("op").and_then(Value::as_str);
    if actual_tag != Some("place_counters") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::place_counters: expected op == place_counters, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::place_counters: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_256a7f54_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1256a7f54Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__256a7f54: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__256a7f54: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K43_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_256A7F54_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__256a7f54: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__256a7f54: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1256a7f54Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__256a7f54: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_static_flash_v1_256e094a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticFlashV1256e094aSpec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1__256e094a: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1__256e094a: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K44_ABILITY_STATIC_FLASH_V1_256E094A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1__256e094a: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.static.flash.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1__256e094a: expected handler_id == ability.static.flash.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV1256e094aSpec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.static.flash.v1__256e094a: invalid spec payload: {err}"
        ))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_25712827_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV125712827Spec> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__25712827: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__25712827: expected JSON object payload"
        ))
    })?;
    if !has_exact_keys(obj, K45_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_25712827_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__25712827: unexpected or missing keys in payload"
        )));
    }
    let actual_tag = obj.get("handler_id").and_then(Value::as_str);
    if actual_tag != Some("ability.activated.mana.fixed-output.v1") {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__25712827: expected handler_id == ability.activated.mana.fixed-output.v1, got {actual_tag:?}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV125712827Spec>(value.clone()).map_err(|err| {
        LoweringError::native(format!(
            "w8_bulk_2_9_32::ability.activated.mana.fixed-output.v1__25712827: invalid spec payload: {err}"
        ))
    })
}

// ---------------------------------------------------------------------------
// Dispatch Enum & Entry Point
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2932Spec {
    ChooseCardsApnap(ChooseCardsApnapSpec),
    AbilityStaticDeclarationRequirementV1(AbilityStaticDeclarationRequirementV1Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    AbilityActivatedManaFixedOutputV124542d66(AbilityActivatedManaFixedOutputV124542d66Spec),
    CastingMorphFixedManaV1(CastingMorphFixedManaV1Spec),
    Destroy(DestroySpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    AbilityStaticBoundDeclarationRulesV1(AbilityStaticBoundDeclarationRulesV1Spec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    ChooseMana(ChooseManaSpec),
    Damage(DamageSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    DamageFixedSet(DamageFixedSetSpec),
    PrintedKeywordListV124919141(PrintedKeywordListV124919141Spec),
    Life(LifeSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    AbilityActivatedManaFixedOutputV1249fdd3e(AbilityActivatedManaFixedOutputV1249fdd3eSpec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn24adb147(ApplySourceCharacteristicsUntilEndOfTurn24adb147Spec),
    SetLifeTotal(SetLifeTotalSpec),
    P2B703ConsumingTide(P2B703ConsumingTideSpec),
    CreateToken(CreateTokenSpec),
    PrintedKeywordListV124d194d3(PrintedKeywordListV124d194d3Spec),
    AddTypesUntilEndOfTurn(AddTypesUntilEndOfTurnSpec),
    PrintedKeywordListV124d2e266(PrintedKeywordListV124d2e266Spec),
    ContinuousAbilityFixedQueryGrantV124e39d26(ContinuousAbilityFixedQueryGrantV124e39d26Spec),
    ActionDrawMiracleRevealV1(ActionDrawMiracleRevealV1Spec),
    AbilityActivatedManaFixedOutputV124ee57b5(AbilityActivatedManaFixedOutputV124ee57b5Spec),
    UntapTargets(UntapTargetsSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    Draw(DrawSpec),
    AbilityActivatedManaFixedOutputV1250cb58b(AbilityActivatedManaFixedOutputV1250cb58bSpec),
    PermissionActionHandVisibilityV1(PermissionActionHandVisibilityV1Spec),
    CreateToken253bec96(CreateToken253bec96Spec),
    Search(SearchSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    AbilityActivatedManaFixedOutputV12549bc57(AbilityActivatedManaFixedOutputV12549bc57Spec),
    PrintedKeywordListV1254f87cc(PrintedKeywordListV1254f87ccSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    PlaceCounters(PlaceCountersSpec),
    AbilityActivatedManaFixedOutputV1256a7f54(AbilityActivatedManaFixedOutputV1256a7f54Spec),
    AbilityStaticFlashV1256e094a(AbilityStaticFlashV1256e094aSpec),
    AbilityActivatedManaFixedOutputV125712827(AbilityActivatedManaFixedOutputV125712827Spec),
}

pub fn dispatch_w8_bulk_2_9_32(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2932Spec>> {
    if schema_version < MIN_W8_BULK_2_9_32_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_32::{key}: requires schema_version >= {MIN_W8_BULK_2_9_32_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match key {
        "choose_cards_apnap" => W8Bulk2932Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?),
        "ability.static.declaration-requirement.v1" => W8Bulk2932Spec::AbilityStaticDeclarationRequirementV1(parse_ability_static_declaration_requirement_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__24542d66" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV124542d66(parse_ability_activated_mana_fixed_output_v1_24542d66_spec(schema_version, value)?),
        "casting.morph.fixed-mana.v1" => W8Bulk2932Spec::CastingMorphFixedManaV1(parse_casting_morph_fixed_mana_v1_spec(schema_version, value)?),
        "destroy" => W8Bulk2932Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2932Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "apply_if_public_condition" => W8Bulk2932Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?),
        "ability.static.bound-declaration-rules.v1" => W8Bulk2932Spec::AbilityStaticBoundDeclarationRulesV1(parse_ability_static_bound_declaration_rules_v1_spec(schema_version, value)?),
        "ability.static.flash.v1" => W8Bulk2932Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, value)?),
        "choose_mana" => W8Bulk2932Spec::ChooseMana(parse_choose_mana_spec(schema_version, value)?),
        "damage" => W8Bulk2932Spec::Damage(parse_damage_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2932Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "printed-keyword-list-v1" => W8Bulk2932Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, value)?),
        "damage_fixed_set" => W8Bulk2932Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?),
        "printed-keyword-list-v1__24919141" => W8Bulk2932Spec::PrintedKeywordListV124919141(parse_printed_keyword_list_v1_24919141_spec(schema_version, value)?),
        "life" => W8Bulk2932Spec::Life(parse_life_spec(schema_version, value)?),
        "continuous.ability.fixed-query-grant.v1" => W8Bulk2932Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__249fdd3e" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1249fdd3e(parse_ability_activated_mana_fixed_output_v1_249fdd3e_spec(schema_version, value)?),
        "replacement.zone.dynamic-self-entry-counter.v1" => W8Bulk2932Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn__24adb147" => W8Bulk2932Spec::ApplySourceCharacteristicsUntilEndOfTurn24adb147(parse_apply_source_characteristics_until_end_of_turn_24adb147_spec(schema_version, value)?),
        "set_life_total" => W8Bulk2932Spec::SetLifeTotal(parse_set_life_total_spec(schema_version, value)?),
        "p2_b7_03_consuming_tide" => W8Bulk2932Spec::P2B703ConsumingTide(parse_p2_b7_03_consuming_tide_spec(schema_version, value)?),
        "create_token" => W8Bulk2932Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "printed-keyword-list-v1__24d194d3" => W8Bulk2932Spec::PrintedKeywordListV124d194d3(parse_printed_keyword_list_v1_24d194d3_spec(schema_version, value)?),
        "add_types_until_end_of_turn" => W8Bulk2932Spec::AddTypesUntilEndOfTurn(parse_add_types_until_end_of_turn_spec(schema_version, value)?),
        "printed-keyword-list-v1__24d2e266" => W8Bulk2932Spec::PrintedKeywordListV124d2e266(parse_printed_keyword_list_v1_24d2e266_spec(schema_version, value)?),
        "continuous.ability.fixed-query-grant.v1__24e39d26" => W8Bulk2932Spec::ContinuousAbilityFixedQueryGrantV124e39d26(parse_continuous_ability_fixed_query_grant_v1_24e39d26_spec(schema_version, value)?),
        "action.draw.miracle-reveal.v1" => W8Bulk2932Spec::ActionDrawMiracleRevealV1(parse_action_draw_miracle_reveal_v1_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__24ee57b5" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV124ee57b5(parse_ability_activated_mana_fixed_output_v1_24ee57b5_spec(schema_version, value)?),
        "untap_targets" => W8Bulk2932Spec::UntapTargets(parse_untap_targets_spec(schema_version, value)?),
        "creature_power_damage" => W8Bulk2932Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?),
        "draw" => W8Bulk2932Spec::Draw(parse_draw_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__250cb58b" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1250cb58b(parse_ability_activated_mana_fixed_output_v1_250cb58b_spec(schema_version, value)?),
        "permission.action.hand-visibility.v1" => W8Bulk2932Spec::PermissionActionHandVisibilityV1(parse_permission_action_hand_visibility_v1_spec(schema_version, value)?),
        "create_token__253bec96" => W8Bulk2932Spec::CreateToken253bec96(parse_create_token_253bec96_spec(schema_version, value)?),
        "search" => W8Bulk2932Spec::Search(parse_search_spec(schema_version, value)?),
        "offer_optional_effect" => W8Bulk2932Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__2549bc57" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV12549bc57(parse_ability_activated_mana_fixed_output_v1_2549bc57_spec(schema_version, value)?),
        "printed-keyword-list-v1__254f87cc" => W8Bulk2932Spec::PrintedKeywordListV1254f87cc(parse_printed_keyword_list_v1_254f87cc_spec(schema_version, value)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2932Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, value)?),
        "place_counters" => W8Bulk2932Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__256a7f54" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1256a7f54(parse_ability_activated_mana_fixed_output_v1_256a7f54_spec(schema_version, value)?),
        "ability.static.flash.v1__256e094a" => W8Bulk2932Spec::AbilityStaticFlashV1256e094a(parse_ability_static_flash_v1_256e094a_spec(schema_version, value)?),
        "ability.activated.mana.fixed-output.v1__25712827" => W8Bulk2932Spec::AbilityActivatedManaFixedOutputV125712827(parse_ability_activated_mana_fixed_output_v1_25712827_spec(schema_version, value)?),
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
        let n1 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.target\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        let s1 = parse_choose_cards_apnap_spec(6, &n1).expect("choose_cards_apnap");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "choose_cards_apnap", &n1).expect("dispatch"), Some(W8Bulk2932Spec::ChooseCardsApnap(ref d)) if d == &s1));
        let n2 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_requirement\", \"value\": {\"declaration\": \"block\", \"kind\": \"all_able_blockers\", \"template_id\": \"intrinsic-all-able-blockers-v1\"}}, \"handler_id\": \"ability.static.declaration-requirement.v1\", \"schema_version\": 1}");
        let s2 = parse_ability_static_declaration_requirement_v1_spec(6, &n2).expect("ability.static.declaration-requirement.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.static.declaration-requirement.v1", &n2).expect("dispatch"), Some(W8Bulk2932Spec::AbilityStaticDeclarationRequirementV1(ref d)) if d == &s2));
        let n3 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"Sacrifice this creature\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Sacrifice this creature: Add one mana of any color.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s3 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n3).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1", &n3).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s3));
        let n4 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {U}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}], \"oracle_line\": \"{T}: Add {U}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s4 = parse_ability_activated_mana_fixed_output_v1_24542d66_spec(6, &n4).expect("ability.activated.mana.fixed-output.v1__24542d66");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__24542d66", &n4).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV124542d66(ref d)) if d == &s4));
        let n5 = sample_payload("{\"event\": \"morph.action\", \"handler_id\": \"casting.morph.fixed-mana.v1\", \"morph\": {\"requirements\": {\"B\": 0, \"C\": 0, \"G\": 1, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s5 = parse_casting_morph_fixed_mana_v1_spec(6, &n5).expect("casting.morph.fixed-mana.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "casting.morph.fixed-mana.v1", &n5).expect("dispatch"), Some(W8Bulk2932Spec::CastingMorphFixedManaV1(ref d)) if d == &s5));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6 = sample_payload("{\"card\": \"$event.block_counterpart\", \"op\": \"destroy\", \"regeneration_prohibited\": true}");
        let s6 = parse_destroy_spec(6, &n6).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "destroy", &n6).expect("dispatch"), Some(W8Bulk2932Spec::Destroy(ref d)) if d == &s6));
        let n7 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": null, \"count\": 0, \"declarations\": [\"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": {\"operand\": \"fixed\", \"operator\": \"le\", \"stat\": \"power\", \"value\": 2}, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": \"source_controller\", \"scope\": \"global\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": {\"operand\": \"fixed\", \"operator\": \"ge\", \"stat\": \"power\", \"value\": 3}, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"controller-stat-vs-blocker-stat-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s7 = parse_ability_static_declaration_restriction_v1_spec(6, &n7).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.static.declaration-restriction.v1", &n7).expect("dispatch"), Some(W8Bulk2932Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s7));
        let n8 = sample_payload("{\"condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"controls_a_greatest_power_creature\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"controlled_creature_counter_choice\": 1, \"maximum\": 1, \"minimum\": 1, \"op\": \"choose_objects\", \"prompt\": \"Choose a creature you control for a +1/+1 counter.\", \"selector\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"types_all\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"then\": [{\"amount\": 1, \"counter\": \"+1/+1\", \"op\": \"add_counter_selected\"}]}], \"otherwise_mechanic_ids\": [\"cr-122-counters\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 13}");
        let s8 = parse_apply_if_public_condition_spec(6, &n8).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "apply_if_public_condition", &n8).expect("dispatch"), Some(W8Bulk2932Spec::ApplyIfPublicCondition(ref d)) if d == &s8));
        let n9 = sample_payload("{\"event\": \"characteristics.evaluate\", \"fragment\": {\"kind\": \"bound_static_declaration_rules\", \"value\": {\"controller\": \"source_controller\", \"exclude_source\": true, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"goblin\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"rules\": [{\"kind\": \"declaration_requirement\", \"value\": {\"declaration\": \"attack\", \"kind\": \"attack_each_combat\", \"template_id\": \"intrinsic-attack-each-combat-if-able-v1\"}}], \"schema_version\": 1, \"scope\": \"fixed_query\", \"source_condition\": null}}, \"handler_id\": \"ability.static.bound-declaration-rules.v1\", \"schema_version\": 1}");
        let s9 = parse_ability_static_bound_declaration_rules_v1_spec(6, &n9).expect("ability.static.bound-declaration-rules.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.static.bound-declaration-rules.v1", &n9).expect("dispatch"), Some(W8Bulk2932Spec::AbilityStaticBoundDeclarationRulesV1(ref d)) if d == &s9));
        let n10 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s10 = parse_ability_static_flash_v1_spec(6, &n10).expect("ability.static.flash.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.static.flash.v1", &n10).expect("dispatch"), Some(W8Bulk2932Spec::AbilityStaticFlashV1(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"amount\": 4, \"op\": \"choose_mana\", \"player\": \"$controller\", \"schema_version\": 2, \"selection\": \"combination\", \"source\": \"$source\"}");
        let s11 = parse_choose_mana_spec(6, &n11).expect("choose_mana");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "choose_mana", &n11).expect("dispatch"), Some(W8Bulk2932Spec::ChooseMana(ref d)) if d == &s11));
        let n12 = sample_payload("{\"amount\": 5, \"death_exile_scope\": \"target_incarnation\", \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s12 = parse_damage_spec(6, &n12).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "damage", &n12).expect("dispatch"), Some(W8Bulk2932Spec::Damage(ref d)) if d == &s12));
        let n13 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$event.permanent_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": -1, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s13 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n13).expect("apply_source_characteristics_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "apply_source_characteristics_until_end_of_turn", &n13).expect("dispatch"), Some(W8Bulk2932Spec::ApplySourceCharacteristicsUntilEndOfTurn(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.skulk\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Time Beetle \u{2014} Skulk (This creature can't be blocked by creatures with greater power.)\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"skulk\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"d1282b2b8fa27f6efba14ada2988894aa930dabd36b1f4adaede897adf6b9853\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"618c08b5eaa04ac563bc13b09e47c5b8b5ee5ea77b3f543f1a9dca381b3c60c6\", \"source_oracle_hash\": \"418868630408ed71129cace0deae45ed3c6de70d62818268d1aedf8f5c415d9a\", \"source_rulings_hash\": \"f8fffd5af0f93849cf1d2015137e34c56e5eb9ca1212d27531ec2e1dedc086c4\", \"source_span\": {\"end\": 71, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"247a0c13-c611-4c00-bedf-ecf7ea6bb956:static:front:n1\", \"source_span\": {\"end\": 71, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"d1282b2b8fa27f6efba14ada2988894aa930dabd36b1f4adaede897adf6b9853\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.skulk\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.skulk\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s14 = parse_printed_keyword_list_v1_spec(6, &n14).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "printed-keyword-list-v1", &n14).expect("dispatch"), Some(W8Bulk2932Spec::PrintedKeywordListV1(ref d)) if d == &s14));
        let n15 = sample_payload("{\"amount\": 6, \"fixed_target_role_damage\": {\"amounts\": [3, 3], \"maximums\": [1, 1], \"minimums\": [1, 0], \"schema_version\": 1}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s15 = parse_damage_fixed_set_spec(6, &n15).expect("damage_fixed_set");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "damage_fixed_set", &n15).expect("dispatch"), Some(W8Bulk2932Spec::DamageFixedSet(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\", \"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sigarda, Champion of Light \u{2014} Flying, trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"9aa83767a4c7919e60d0426370f81b59bd8b73db58f20f84a7ba0aa143db498d\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"9962775b2c73bd490fd3638f7fe2030d4a083c7922ea515ae79e8f9051094a8c\", \"source_oracle_hash\": \"129bc0f18162a90e017cef67f6d8452ad1052bddcb4844fd367d2ad76c954c8f\", \"source_rulings_hash\": \"8ea33c7b7cea9b7529800baa290b96a82f3aefe8de953c110b382707e542ce58\", \"source_span\": {\"end\": 15, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"24919141-82d2-42ad-963c-e53511a868b3:static:front:n1\", \"source_span\": {\"end\": 15, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"9aa83767a4c7919e60d0426370f81b59bd8b73db58f20f84a7ba0aa143db498d\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\", \"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\", \"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s16 = parse_printed_keyword_list_v1_24919141_spec(6, &n16).expect("printed-keyword-list-v1__24919141");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "printed-keyword-list-v1__24919141", &n16).expect("dispatch"), Some(W8Bulk2932Spec::PrintedKeywordListV124919141(ref d)) if d == &s16));
        let n17 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_activation_creature_stat\", \"schema_version\": 13}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s17 = parse_life_spec(6, &n17).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "life", &n17).expect("dispatch"), Some(W8Bulk2932Spec::Life(ref d)) if d == &s17));
        let n18 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\", \"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-grant.v1\", \"modifier\": {\"add_abilities\": [\"Menace\"], \"add_ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"creature.becomes_blocked_by\", \"label\": \"Whenever a creature blocks this creature, that creature gets -1/-1 until end of turn.\", \"schema_version\": 1, \"semantic_key\": \"24964ce8-1eec-49b3-9db1-b895bc686ec5:trigger:front:n1:granted\"}}]}, \"schema_version\": 1}");
        let s18 = parse_continuous_ability_fixed_query_grant_v1_spec(6, &n18).expect("continuous.ability.fixed-query-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "continuous.ability.fixed-query-grant.v1", &n18).expect("dispatch"), Some(W8Bulk2932Spec::ContinuousAbilityFixedQueryGrantV1(ref d)) if d == &s18));
        let n19 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s19 = parse_ability_activated_mana_fixed_output_v1_249fdd3e_spec(6, &n19).expect("ability.activated.mana.fixed-output.v1__249fdd3e");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__249fdd3e", &n19).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1249fdd3e(ref d)) if d == &s19));
        let n20 = sample_payload("{\"amount_spec\": {\"calculation\": \"fixed_if_at_least\", \"coefficient\": 1, \"minimum\": 1, \"offset\": 0, \"quantity\": null, \"value_source\": \"controller_attacked\"}, \"counter_name\": \"+1/+1\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.dynamic-self-entry-counter.v1\", \"rule_id\": \"614.1c\", \"schema_version\": 1}");
        let s20 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n20).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "replacement.zone.dynamic-self-entry-counter.v1", &n20).expect("dispatch"), Some(W8Bulk2932Spec::ReplacementZoneDynamicSelfEntryCounterV1(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"binding_id\": \"life:f86b234756a700ffdd4b2735\", \"coefficient\": 1, \"kind\": \"current_controller_life_effect_amount\", \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"binding_id\": \"life:f86b234756a700ffdd4b2735\", \"coefficient\": 1, \"kind\": \"current_controller_life_effect_amount\", \"schema_version\": 1}}");
        let s21 = parse_apply_source_characteristics_until_end_of_turn_24adb147_spec(6, &n21).expect("apply_source_characteristics_until_end_of_turn__24adb147");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "apply_source_characteristics_until_end_of_turn__24adb147", &n21).expect("dispatch"), Some(W8Bulk2932Spec::ApplySourceCharacteristicsUntilEndOfTurn24adb147(ref d)) if d == &s21));
        let n22 = sample_payload("{\"op\": \"set_life_total\", \"schema_version\": 1, \"scope\": \"all_active_players\", \"value\": {\"kind\": \"lowest\", \"schema_version\": 1}}");
        let s22 = parse_set_life_total_spec(6, &n22).expect("set_life_total");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "set_life_total", &n22).expect("dispatch"), Some(W8Bulk2932Spec::SetLifeTotal(ref d)) if d == &s22));
        let n23 = sample_payload("{\"op\": \"p2_b7_03_consuming_tide\", \"p2_b7_03_version\": 1, \"player\": \"$controller\"}");
        let s23 = parse_p2_b7_03_consuming_tide_spec(6, &n23).expect("p2_b7_03_consuming_tide");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "p2_b7_03_consuming_tide", &n23).expect("dispatch"), Some(W8Bulk2932Spec::P2B703ConsumingTide(ref d)) if d == &s23));
        let n24 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [\"zombie\"], \"colors\": [\"B\"], \"creature_subtypes\": null, \"power\": 4, \"remove_legendary\": false, \"remove_mana_cost\": true, \"schema_version\": 2, \"toughness\": 4}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}");
        let s24 = parse_create_token_spec(6, &n24).expect("create_token");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "create_token", &n24).expect("dispatch"), Some(W8Bulk2932Spec::CreateToken(ref d)) if d == &s24));
        let n25 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.attack.vigilance\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Chancellor Gorkon \u{2014} Vigilance\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"vigilance\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"730451237c7676b81ba9cab0083c2b9429417abeee5ec0aea238f04b08ff664e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"e55ed525d337ddddc0400aab1ca68655898c0cbfc2bd6c1f5af15d7942591624\", \"source_oracle_hash\": \"cac50133418089105aad508f367d244601eade44fca32aafbff0f379be1dea53\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 9, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"24d194d3-f83a-496b-921a-77c09c68b0e1:static:front:n1\", \"source_span\": {\"end\": 9, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"730451237c7676b81ba9cab0083c2b9429417abeee5ec0aea238f04b08ff664e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.attack.vigilance\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.attack.vigilance\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s25 = parse_printed_keyword_list_v1_24d194d3_spec(6, &n25).expect("printed-keyword-list-v1__24d194d3");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "printed-keyword-list-v1__24d194d3", &n25).expect("dispatch"), Some(W8Bulk2932Spec::PrintedKeywordListV124d194d3(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"add_types_until_end_of_turn\", \"types\": [\"Artifact\", \"Creature\"]}");
        let s26 = parse_add_types_until_end_of_turn_spec(6, &n26).expect("add_types_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "add_types_until_end_of_turn", &n26).expect("dispatch"), Some(W8Bulk2932Spec::AddTypesUntilEndOfTurn(ref d)) if d == &s26));
        let n27 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.attack.defender\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Basilica Guards \u{2014} Defender\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"defender\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"89c0480bd996eb11fbe2336ce121a0c3679e3a40233954efeb36690581e52945\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"d0b06718bbaf6bd5c21f6f41e931a9e5d6a4f17948332283138e967ed75538c9\", \"source_oracle_hash\": \"8ae93d86962ea8dbc65d4b6cc515e1fe900b0ca729a6b9d78b52cb2ad936cb12\", \"source_rulings_hash\": \"648b2f8652075126b8580750dc254f141a218da44ab7e03652b2a2459b01c658\", \"source_span\": {\"end\": 8, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"24d2e266-2dcb-40f1-a465-cfc63e9aa6ae:static:front:n1\", \"source_span\": {\"end\": 8, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"89c0480bd996eb11fbe2336ce121a0c3679e3a40233954efeb36690581e52945\", \"profile\": \"commander_review\", \"reachable\": [\"combat.attack.defender\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.attack.defender\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s27 = parse_printed_keyword_list_v1_24d2e266_spec(6, &n27).expect("printed-keyword-list-v1__24d2e266");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "printed-keyword-list-v1__24d2e266", &n27).expect("dispatch"), Some(W8Bulk2932Spec::PrintedKeywordListV124d2e266(ref d)) if d == &s27));
        let n28 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-grant.v1\", \"modifier\": {\"add_ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted\", \"event\": \"creature.attacks.self\", \"label\": \"Myriad\", \"schema_version\": 1, \"semantic_key\": \"24e39d26-6a2b-461e-b194-bda575bcf898:trigger:front:n1:granted\"}}]}, \"schema_version\": 1}");
        let s28 = parse_continuous_ability_fixed_query_grant_v1_24e39d26_spec(6, &n28).expect("continuous.ability.fixed-query-grant.v1__24e39d26");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "continuous.ability.fixed-query-grant.v1__24e39d26", &n28).expect("dispatch"), Some(W8Bulk2932Spec::ContinuousAbilityFixedQueryGrantV124e39d26(ref d)) if d == &s28));
        let n29 = sample_payload("{\"cost\": {\"cost_text\": \"{W}{B}\", \"mana_cost\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 1}, \"schema_version\": 1}, \"event\": \"draw.miracle_reveal\", \"handler_id\": \"action.draw.miracle-reveal.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s29 = parse_action_draw_miracle_reveal_v1_spec(6, &n29).expect("action.draw.miracle-reveal.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "action.draw.miracle-reveal.v1", &n29).expect("dispatch"), Some(W8Bulk2932Spec::ActionDrawMiracleRevealV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_limit\": \"once_per_turn\", \"cost_text\": \"{1}\", \"effect_text\": \"Add {R}, {W}, or {B}. Activate only once each turn.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{1}: Add {R}, {W}, or {B}. Activate only once each turn.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s30 = parse_ability_activated_mana_fixed_output_v1_24ee57b5_spec(6, &n30).expect("ability.activated.mana.fixed-output.v1__24ee57b5");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__24ee57b5", &n30).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV124ee57b5(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"untap_targets\"}");
        let s31 = parse_untap_targets_spec(6, &n31).expect("untap_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "untap_targets", &n31).expect("dispatch"), Some(W8Bulk2932Spec::UntapTargets(ref d)) if d == &s31));
        let n32 = sample_payload("{\"kind\": \"self_set\", \"op\": \"creature_power_damage\", \"schema_version\": 5}");
        let s32 = parse_creature_power_damage_spec(6, &n32).expect("creature_power_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "creature_power_damage", &n32).expect("dispatch"), Some(W8Bulk2932Spec::CreaturePowerDamage(ref d)) if d == &s32));
        let n33 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s33 = parse_draw_spec(6, &n33).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "draw", &n33).expect("dispatch"), Some(W8Bulk2932Spec::Draw(ref d)) if d == &s33));
        let n34 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {U} or {B}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {U} or {B}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s34 = parse_ability_activated_mana_fixed_output_v1_250cb58b_spec(6, &n34).expect("ability.activated.mana.fixed-output.v1__250cb58b");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__250cb58b", &n34).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1250cb58b(ref d)) if d == &s34));
        let n35 = sample_payload("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.hand-visibility.v1\", \"schema_version\": 1, \"scope\": \"all_players\"}");
        let s35 = parse_permission_action_hand_visibility_v1_spec(6, &n35).expect("permission.action.hand-visibility.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "permission.action.hand-visibility.v1", &n35).expect("dispatch"), Some(W8Bulk2932Spec::PermissionActionHandVisibilityV1(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"creation_origin\": \"embalm\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [\"zombie\"], \"colors\": [\"W\"], \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"remove_mana_cost\": true, \"schema_version\": 2, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 2, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}");
        let s36 = parse_create_token_253bec96_spec(6, &n36).expect("create_token__253bec96");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "create_token__253bec96", &n36).expect("dispatch"), Some(W8Bulk2932Spec::CreateToken253bec96(ref d)) if d == &s36));
        let n37 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": true, \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s37 = parse_search_spec(6, &n37).expect("search");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "search", &n37).expect("dispatch"), Some(W8Bulk2932Spec::Search(ref d)) if d == &s37));
        let n38 = sample_payload("{\"effects\": [{\"action\": \"observe\", \"defending_hand_observation_version\": 1, \"inspection\": \"look\", \"op\": \"fixed_hand_inspection\", \"player\": \"$controller\", \"predicate\": null, \"target\": \"$context.defending_player\"}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s38 = parse_offer_optional_effect_spec(6, &n38).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "offer_optional_effect", &n38).expect("dispatch"), Some(W8Bulk2932Spec::OfferOptionalEffect(ref d)) if d == &s38));
        let n39 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s39 = parse_ability_activated_mana_fixed_output_v1_2549bc57_spec(6, &n39).expect("ability.activated.mana.fixed-output.v1__2549bc57");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__2549bc57", &n39).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV12549bc57(ref d)) if d == &s39));
        let n40 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Worldspine Wurm \u{2014} Trample\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"d00bb7e5f6ff312870c26e2fc8f29d43fff583b2abe8dada175f03c8a7deba29\", \"source_oracle_hash\": \"9c8abe67bff13847d41b2784a6732e6b0c9a243105e67af9c0bee14dfb83978b\", \"source_rulings_hash\": \"d1999316bbe1cc92e6125504fd537b9b65f082297b0d084e2966d3564a93a05f\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"254f87cc-e0c2-484d-b5e8-1ea8c366990c:static:front:n1\", \"source_span\": {\"end\": 7, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s40 = parse_printed_keyword_list_v1_254f87cc_spec(6, &n40).expect("printed-keyword-list-v1__254f87cc");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "printed-keyword-list-v1__254f87cc", &n40).expect("dispatch"), Some(W8Bulk2932Spec::PrintedKeywordListV1254f87cc(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"return_permanent_targets_to_owner_hand\"}");
        let s41 = parse_return_permanent_targets_to_owner_hand_spec(6, &n41).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "return_permanent_targets_to_owner_hand", &n41).expect("dispatch"), Some(W8Bulk2932Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s41));
        let n42 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"charge\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s42 = parse_place_counters_spec(6, &n42).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "place_counters", &n42).expect("dispatch"), Some(W8Bulk2932Spec::PlaceCounters(ref d)) if d == &s42));
        let n43 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"Sacrifice this creature\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Sacrifice this creature: Add {C}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s43 = parse_ability_activated_mana_fixed_output_v1_256a7f54_spec(6, &n43).expect("ability.activated.mana.fixed-output.v1__256a7f54");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__256a7f54", &n43).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV1256a7f54(ref d)) if d == &s43));
        let n44 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s44 = parse_ability_static_flash_v1_256e094a_spec(6, &n44).expect("ability.static.flash.v1__256e094a");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.static.flash.v1__256e094a", &n44).expect("dispatch"), Some(W8Bulk2932Spec::AbilityStaticFlashV1256e094a(ref d)) if d == &s44));
        let n45 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {B}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {B}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s45 = parse_ability_activated_mana_fixed_output_v1_25712827_spec(6, &n45).expect("ability.activated.mana.fixed-output.v1__25712827");
        assert!(matches!(dispatch_w8_bulk_2_9_32(6, "ability.activated.mana.fixed-output.v1__25712827", &n45).expect("dispatch"), Some(W8Bulk2932Spec::AbilityActivatedManaFixedOutputV125712827(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_low_schema_unknown_key_and_extra_field() {
        let n = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.target\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"then\": \"discard\", \"zone\": \"hand\"}");
        assert!(parse_choose_cards_apnap_spec(5, &n).is_err());
        assert!(dispatch_w8_bulk_2_9_32(5, "choose_cards_apnap", &n).is_err());
        assert!(dispatch_w8_bulk_2_9_32(6, "__nonexistent_family__", &n).expect("ok none").is_none());
        let mut bad = n.clone();
        bad.as_object_mut().expect("obj").insert("__unexpected__".to_string(), Value::Bool(true));
        assert!(parse_choose_cards_apnap_spec(6, &bad).is_err());
    }
}
