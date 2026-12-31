//! W8_HOOKLIST:
//! Additive Wave 9A-12 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 46)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `e` or `f`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_12_bulk_2_9_46.json`).
//!
//! Covered families (45 total):
//!  1. `cast_targeted_graveyard_spell` (`CastTargetedGraveyardSpellSpec`) — Daring Waverider (e4d52559-7624-48b2-96ba-e52ada6c507a)
//!  2. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) — Jackal Familiar (e4d5d666-fd55-4c1a-89c8-2348288f6b30)
//!  3. `shuffle_controller_library` (`ShuffleControllerLibrarySpec`) — Lantern of Insight (e4d9c9c9-90e4-4397-9a88-9457fc6854fa)
//!  4. `ability.activated.mana.fixed-result.v2` (`AbilityActivatedManaFixedResultV2Spec`) — Saprazzan Skerry (e4e6e796-39ce-4a63-8c61-c7c956d75d78)
//!  5. `exile_until_nonland_then_cast` (`ExileUntilNonlandThenCastSpec`) — Q, Your Illustrious Host (e4e96682-1130-49cc-b1e5-04a774024f7a)
//!  6. `ability.static.colorless-characteristic-definition.v1` (`AbilityStaticColorlessCharacteristicDefinitionV1Spec`) — Mist Intruder (e4e9b48b-92f9-46ac-b55a-573bc328b11a)
//!  7. `apply_source_characteristics_until_end_of_turn__e4ecd56c` (`ApplySourceCharacteristicsUntilEndOfTurnE4ecd56cSpec`) — Niveous Wisps (e4ecd56c-216d-4c3a-9dfa-09ae1be03e4f)
//!  8. `create_token__e4ecfccd` (`CreateTokenE4ecfccdSpec`) — Detective's Satchel (e4ecfccd-b8b4-4b18-b989-30de79b4971e)
//!  9. `populate` (`PopulateSpec`) — Determined Iteration (e4ed7935-0263-4cde-8118-ac18fffce3ef)
//! 10. `ability.static.enchant.v1__e4f1acd6` (`AbilityStaticEnchantV1E4f1acd6Spec`) — Soul Bleed (e4f1acd6-b883-470b-88c2-3989011869d7)
//! 11. `p2_b2_53_sierra_combat_damage` (`P2B253SierraCombatDamageSpec`) — Sierra, Nuka's Biggest Fan (e4fb15b6-02bb-4923-953a-69784ca780b8)
//! 12. `fixed-permanent-additional-cost-v1` (`FixedPermanentAdditionalCostV1Spec`) — Grafted Identity (e4fb97b5-0d4a-4c9a-bd51-42ff723b5854)
//! 13. `p2_b2_25_wayta_fight` (`P2B225WaytaFightSpec`) — Wayta, Trainer Prodigy (e507df33-d150-4b21-8ddb-90799f412dd8)
//! 14. `p2_b5_34_too_evil_to_stay_dead` (`P2B534TooEvilToStayDeadSpec`) — Too Evil to Stay Dead (e50fecff-8872-42f5-8882-41ad13d9d1ae)
//! 15. `inspect_opponent_shuffled_library_top` (`InspectOpponentShuffledLibraryTopSpec`) — Psychic Surgery (e5128230-3535-4f77-8b97-20d0791e7b1d)
//! 16. `enshrouding_mist_pump_shield` (`EnshroudingMistPumpShieldSpec`) — Enshrouding Mist (e513c05c-14c0-4d2e-a5b3-e4f29cb4c1a2)
//! 17. `put_cards_from_hand` (`PutCardsFromHandSpec`) — Patron of the Moon (e514546a-ca03-48ba-90e1-7a0e145137f2)
//! 18. `search__e519cebf` (`SearchE519cebfSpec`) — Eagles of the North (e519cebf-0f09-4da9-abef-82928738514d)
//! 19. `printed-keyword-list-v1__e51f89c8` (`PrintedKeywordListV1E51f89c8Spec`) — Incisor Glider (e51f89c8-3d7f-4f1a-bc35-67b92db20e10)
//! 20. `move_public_zone_set` (`MovePublicZoneSetSpec`) — Rise of the Dark Realms (e5223a09-f732-4747-8914-e6546ab0ef4c)
//! 21. `apply_source_characteristics_until_end_of_turn__e53532db` (`ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpec`) — Timbermaw Larva (e53532db-5b14-429e-8437-a369c5b8632b)
//! 22. `return_permanent_targets_to_owner_hand` (`ReturnPermanentTargetsToOwnerHandSpec`) — Distorting Wake (e5387fc7-c3b3-4933-bffa-580ad793c7ab)
//! 23. `casting.kicker.fixed-mana.v1` (`CastingKickerFixedManaV1Spec`) — Gnarlid Colony (e5481431-c952-4ad9-94fe-355076ef632b)
//! 24. `continuous.ability.fixed-query-keyword-grant.v1` (`ContinuousAbilityFixedQueryKeywordGrantV1Spec`) — Duskshell Crawler (e54ad5a1-e79d-42db-a3e9-5caecae62c9f)
//! 25. `fixed-choose-one-modal-c6142cafa2aa7eda-v1` (`FixedChooseOneModalC6142cafa2aa7edaV1Spec`) — Gruul Charm (e552cab2-cee0-4420-9419-4bada4b2f241)
//! 26. `become_monarch` (`BecomeMonarchSpec`) — Court of Bounty (e55d9377-f89a-41e5-a094-730d6f24caf0)
//! 27. `damage_fixed_set__e56056dc` (`DamageFixedSetE56056dcSpec`) — Dual Shot (e56056dc-637e-4229-ae2c-dfd06d24086b)
//! 28. `p2_b5_46_rokus_mastery` (`P2B546RokusMasterySpec`) — Roku's Mastery (e5659c45-e064-4690-b90a-24ffe3793d4d)
//! 29. `apply_source_characteristics_until_end_of_turn__e56a9b7b` (`ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpec`) — Bramblefort Fink (e56a9b7b-ce3f-4f5c-87d0-6f1d50d98ac3)
//! 30. `untap` (`UntapSpec`) — Gauntlets of Light (e5741c85-cd09-4ccb-ab39-3f3a62f98939)
//! 31. `create_token__e579a72f` (`CreateTokenE579a72fSpec`) — Ghave, Guru of Spores (e579a72f-4933-40fe-9e57-96f8d65370bc)
//! 32. `damage_fixed_set__e57d90ad` (`DamageFixedSetE57d90adSpec`) — Char (e57d90ad-2f54-46ca-8237-aa383353a0de)
//! 33. `printed-keyword-list-v1__e5912d21` (`PrintedKeywordListV1E5912d21Spec`) — Mogis, God of Slaughter (e5912d21-e188-4b9e-8e92-a6e8196353c6)
//! 34. `mill` (`MillSpec`) — Extract from Darkness (e597d8a1-3bbc-4001-b642-f4421447970f)
//! 35. `add_types_until_end_of_turn` (`AddTypesUntilEndOfTurnSpec`) — Fell Flagship (e5afa88a-8bde-47fe-a890-3759f807360f)
//! 36. `search__e5b43523` (`SearchE5b43523Spec`) — Grave Upheaval (e5b43523-809a-4baf-b76d-9f59b82846b6)
//! 37. `life` (`LifeSpec`) — Proper Burial (e5bf77c2-a9b2-4366-8412-e263160403c1)
//! 38. `fixed-choose-one-modal-de31057ca1bc011b-v1` (`FixedChooseOneModalDe31057ca1bc011bV1Spec`) — Read the Tides (e5c4ed40-5069-4606-81f2-59dcfa1345bd)
//! 39. `lose_life` (`LoseLifeSpec`) — Gloom Sower (e5cc1492-c9cc-48f0-8c11-02ead883675c)
//! 40. `ability.static.enchant.v1__e5d896f0` (`AbilityStaticEnchantV1E5d896f0Spec`) — Fatal Attraction (e5d896f0-78ed-4374-bca0-9b1a70cab86c)
//! 41. `grant_cast_permission` (`GrantCastPermissionSpec`) — Summer Bloom (e5df4597-1647-4ac2-bdb3-a517598d1431)
//! 42. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Tragic Trajectory (e5e19326-3e90-439c-a3b2-749d43a1af0c)
//! 43. `p2_b2_18_master_gallifrey_make_them_pay` (`P2B218MasterGallifreyMakeThemPaySpec`) — The Master, Gallifrey's End (e5e2e4ef-1d78-41eb-b634-1a90d4cb7125)
//! 44. `reveal_each_library_top` (`RevealEachLibraryTopSpec`) — Rousing of Souls (e5e42293-ce01-4872-be2a-a79ff4312992)
//! 45. `fixed-nonrepeating-modal-53cca0898450f0a1-v1` (`FixedNonrepeatingModal53cca0898450f0a1V1Spec`) — Shambling Ghast (e5e6229a-3422-4afd-9a87-86daa2d31d3a)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_46;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_46_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_46::dispatch_w8_bulk_2_9_46`
//!      (or directly to `super::w8_bulk_2_9_46::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_46_SCHEMA_VERSION: u16 = 6;

const K01_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owned_trigger_cast_scope", "owner_relation", "player"];
const K02_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K03_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS: &[&str] = &["op", "player", "target_library_shuffle_version"];
const K04_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K05_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K06_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E4ECD56C_EXACT_KEYS: &[&str] = &["card", "color_mode", "colors", "duration", "op", "schema_version"];
const K08_CREATE_TOKEN_E4ECFCCD_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K09_POPULATE_EXACT_KEYS: &[&str] = &["op", "schema_version"];
const K10_ABILITY_STATIC_ENCHANT_V1_E4F1ACD6_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K11_P2_B2_53_SIERRA_COMBAT_DAMAGE_EXACT_KEYS: &[&str] = &["op", "p2_b2_53_version"];
const K12_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K13_P2_B2_25_WAYTA_FIGHT_EXACT_KEYS: &[&str] = &["op", "p2_b2_25_version", "player"];
const K14_P2_B5_34_TOO_EVIL_TO_STAY_DEAD_EXACT_KEYS: &[&str] = &["op", "p2_b5_34_version", "player", "threshold"];
const K15_INSPECT_OPPONENT_SHUFFLED_LIBRARY_TOP_EXACT_KEYS: &[&str] = &["library_owner", "op", "player", "schema_version", "shuffle_count"];
const K16_ENSHROUDING_MIST_PUMP_SHIELD_EXACT_KEYS: &[&str] = &["op", "player"];
const K17_PUT_CARDS_FROM_HAND_EXACT_KEYS: &[&str] = &["op", "player", "selection"];
const K18_SEARCH_E519CEBF_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K19_PRINTED_KEYWORD_LIST_V1_E51F89C8_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K20_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E53532DB_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K22_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "kicker", "requires_complete_card_program", "schema_version"];
const K24_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K25_FIXED_CHOOSE_ONE_MODAL_C6142CAFA2AA7EDA_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K26_BECOME_MONARCH_EXACT_KEYS: &[&str] = &["op", "player"];
const K27_DAMAGE_FIXED_SET_E56056DC_EXACT_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const K28_P2_B5_46_ROKUS_MASTERY_EXACT_KEYS: &[&str] = &["op", "p2_b5_46_version", "player", "scry_amount", "scry_threshold"];
const K29_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E56A9B7B_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K30_UNTAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K31_CREATE_TOKEN_E579A72F_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K32_DAMAGE_FIXED_SET_E57D90AD_EXACT_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K33_PRINTED_KEYWORD_LIST_V1_E5912D21_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K34_MILL_EXACT_KEYS: &[&str] = &["count", "op", "scope"];
const K35_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "types"];
const K36_SEARCH_E5B43523_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K37_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K38_FIXED_CHOOSE_ONE_MODAL_DE31057CA1BC011B_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K39_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K40_ABILITY_STATIC_ENCHANT_V1_E5D896F0_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K41_GRANT_CAST_PERMISSION_EXACT_KEYS: &[&str] = &["additional_land_plays", "op", "player", "schema_version"];
const K42_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const K43_P2_B2_18_MASTER_GALLIFREY_MAKE_THEM_PAY_EXACT_KEYS: &[&str] = &["life_loss", "op", "optional", "p2_b2_18_version"];
const K44_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS: &[&str] = &["followup", "op"];
const K45_FIXED_NONREPEATING_MODAL_53CCA0898450F0A1_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owned_trigger_cast_scope: String,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValue {
    pub applies_when_condition: bool,
    pub condition: Option<Value>,
    pub count: i64,
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub matching: Value,
    pub mode: String,
    pub opposing: Value,
    pub option_relation: Option<Value>,
    pub scope: String,
    pub subject: Value,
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
pub struct ShuffleControllerLibrarySpec {
    pub op: String,
    pub player: String,
    pub target_library_shuffle_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2SpecAbilityManaCost {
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
pub struct AbilityActivatedManaFixedResultV2SpecAbilityModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2SpecAbilityResult {
    pub amount: i64,
    pub counter_name: String,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2SpecAbilitySourceCounterRemovalCost {
    pub amount: i64,
    pub counter_name: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2SpecAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaFixedResultV2SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaFixedResultV2SpecAbilityModesItem>,
    pub oracle_line: String,
    pub result: AbilityActivatedManaFixedResultV2SpecAbilityResult,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: AbilityActivatedManaFixedResultV2SpecAbilitySourceCounterRemovalCost,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2Spec {
    pub ability: AbilityActivatedManaFixedResultV2SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileUntilNonlandThenCastSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticColorlessCharacteristicDefinitionV1SpecFragmentValue {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticColorlessCharacteristicDefinitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticColorlessCharacteristicDefinitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticColorlessCharacteristicDefinitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticColorlessCharacteristicDefinitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE4ecd56cSpec {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE4ecfccdSpecCharacteristics {
    pub colors: Vec<Value>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE4ecfccdSpec {
    pub characteristics: CreateTokenE4ecfccdSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PopulateSpec {
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E4f1acd6SpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E4f1acd6SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV1E4f1acd6SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E4f1acd6Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV1E4f1acd6SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B253SierraCombatDamageSpec {
    pub op: String,
    pub p2_b2_53_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem {
    pub choice_field: String,
    pub count: i64,
    pub kind: String,
    pub predicate: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecCosts {
    pub additional_costs: Vec<FixedPermanentAdditionalCostV1SpecCostsAdditionalCostsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedPermanentAdditionalCostV1SpecRuntimeProvenance {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: Value,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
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
pub struct P2B225WaytaFightSpec {
    pub op: String,
    pub p2_b2_25_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B534TooEvilToStayDeadSpec {
    pub op: String,
    pub p2_b5_34_version: i64,
    pub player: String,
    pub threshold: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InspectOpponentShuffledLibraryTopSpec {
    pub library_owner: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub shuffle_count: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnshroudingMistPumpShieldSpec {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardsFromHandSpecSelectionQuery {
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
pub struct PutCardsFromHandSpecSelection {
    pub maximum: i64,
    pub query: PutCardsFromHandSpecSelectionQuery,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardsFromHandSpec {
    pub op: String,
    pub player: String,
    pub selection: PutCardsFromHandSpecSelection,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchE519cebfSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchE519cebfSpecSelector {
    pub subtypes_any: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchE519cebfSpec {
    pub count: SearchE519cebfSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: SearchE519cebfSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E51f89c8SpecRuntimeProvenance {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E51f89c8SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1E51f89c8SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E51f89c8SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E51f89c8SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E51f89c8SpecTrustClosure {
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
pub struct PrintedKeywordListV1E51f89c8Spec {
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
    pub runtime: PrintedKeywordListV1E51f89c8SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1E51f89c8SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1E51f89c8SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1E51f89c8SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetQuery {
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
pub struct MovePublicZoneSetSpecSet {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Value,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Value,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: ReturnPermanentTargetsToOwnerHandSpecMaximumTargets,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1SpecKickerManaCost {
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
pub struct CastingKickerFixedManaV1SpecKicker {
    pub ability_id: String,
    pub cost_text: String,
    pub line_index: i64,
    pub mana_cost: CastingKickerFixedManaV1SpecKickerManaCost,
    pub oracle_line: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kicker: CastingKickerFixedManaV1SpecKicker,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate {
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
    pub state_predicate: Value,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousAbilityFixedQueryKeywordGrantV1SpecConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1SpecModifier {
    pub add_abilities: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1Spec {
    pub condition: ContinuousAbilityFixedQueryKeywordGrantV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousAbilityFixedQueryKeywordGrantV1SpecModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecModesItemDefinition {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecModesItem {
    pub definition: FixedChooseOneModalC6142cafa2aa7edaV1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecRuntimeProvenance {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedChooseOneModalC6142cafa2aa7edaV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecTargetsModes {
    pub mode_1: Value,
    pub mode_2: Value,
    pub mode_3: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecTargets {
    pub mode_count: i64,
    pub modes: FixedChooseOneModalC6142cafa2aa7edaV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalC6142cafa2aa7edaV1SpecTrustClosure {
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
pub struct FixedChooseOneModalC6142cafa2aa7edaV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<FixedChooseOneModalC6142cafa2aa7edaV1SpecContinuousEffectsItem>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<FixedChooseOneModalC6142cafa2aa7edaV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedChooseOneModalC6142cafa2aa7edaV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedChooseOneModalC6142cafa2aa7edaV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedChooseOneModalC6142cafa2aa7edaV1SpecTargets,
    pub timing_permissions: FixedChooseOneModalC6142cafa2aa7edaV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedChooseOneModalC6142cafa2aa7edaV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BecomeMonarchSpec {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetE56056dcSpecFixedTargetRoleDamage {
    pub amounts: Vec<i64>,
    pub maximums: Vec<i64>,
    pub minimums: Vec<i64>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetE56056dcSpec {
    pub amount: i64,
    pub fixed_target_role_damage: DamageFixedSetE56056dcSpecFixedTargetRoleDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B546RokusMasterySpec {
    pub op: String,
    pub p2_b5_46_version: i64,
    pub player: String,
    pub scry_amount: i64,
    pub scry_threshold: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpecCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Option<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub keywords: Vec<Value>,
    pub remove_all_abilities: bool,
    pub retain_creature_subtypes: bool,
    pub retain_types: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpec {
    pub card: String,
    pub characteristics: ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpecCharacteristics,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE579a72fSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE579a72fSpec {
    pub characteristics: CreateTokenE579a72fSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetE57d90adSpecFixedTargetControllerDamage {
    pub controller_amount: i64,
    pub schema_version: i64,
    pub target_amount: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetE57d90adSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: DamageFixedSetE57d90adSpecFixedTargetControllerDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E5912d21SpecRuntimeProvenance {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E5912d21SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: PrintedKeywordListV1E5912d21SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E5912d21SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E5912d21SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1E5912d21SpecTrustClosure {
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
pub struct PrintedKeywordListV1E5912d21Spec {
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
    pub runtime: PrintedKeywordListV1E5912d21SpecRuntime,
    pub semantic_key: String,
    pub source_span: PrintedKeywordListV1E5912d21SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: PrintedKeywordListV1E5912d21SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: PrintedKeywordListV1E5912d21SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: i64,
    pub op: String,
    pub scope: String,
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
pub struct SearchE5b43523SpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchE5b43523SpecSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchE5b43523Spec {
    pub count: SearchE5b43523SpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: SearchE5b43523SpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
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
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecModesItemDefinition {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub categories: Option<Vec<String>>,
    pub effects: Vec<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub groups: Option<Vec<Value>>,
    pub mechanics: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub types_any: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub up_to: Option<i64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub zones: Option<Vec<String>>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecModesItem {
    pub definition: FixedChooseOneModalDe31057ca1bc011bV1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecRuntimeProvenance {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: String,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedChooseOneModalDe31057ca1bc011bV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecTargetsModes {
    pub mode_1: Value,
    pub mode_2: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecTargets {
    pub mode_count: i64,
    pub modes: FixedChooseOneModalDe31057ca1bc011bV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalDe31057ca1bc011bV1SpecTrustClosure {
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
pub struct FixedChooseOneModalDe31057ca1bc011bV1Spec {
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
    pub modes: Vec<FixedChooseOneModalDe31057ca1bc011bV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedChooseOneModalDe31057ca1bc011bV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedChooseOneModalDe31057ca1bc011bV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedChooseOneModalDe31057ca1bc011bV1SpecTargets,
    pub timing_permissions: FixedChooseOneModalDe31057ca1bc011bV1SpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: FixedChooseOneModalDe31057ca1bc011bV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpecPlayer {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: LoseLifeSpecPlayer,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E5d896f0SpecFragmentValue {
    pub controller_relation: String,
    pub object_kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E5d896f0SpecFragment {
    pub kind: String,
    pub value: AbilityStaticEnchantV1E5d896f0SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1E5d896f0Spec {
    pub event: String,
    pub fragment: AbilityStaticEnchantV1E5d896f0SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantCastPermissionSpec {
    pub additional_land_plays: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionTermsItem {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub history_query: Value,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
    pub terms: Vec<ApplyIfPublicConditionSpecConditionTermsItem>,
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
pub struct P2B218MasterGallifreyMakeThemPaySpec {
    pub life_loss: i64,
    pub op: String,
    pub optional: bool,
    pub p2_b2_18_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealEachLibraryTopSpecFollowupInstructionsItem {
    pub effect: Value,
    pub kind: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealEachLibraryTopSpecFollowup {
    pub instructions: Vec<RevealEachLibraryTopSpecFollowupInstructionsItem>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealEachLibraryTopSpec {
    pub followup: RevealEachLibraryTopSpecFollowup,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecModesItemDefinition {
    pub effects: Vec<Value>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecModesItem {
    pub definition: FixedNonrepeatingModal53cca0898450f0a1V1SpecModesItemDefinition,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecRuntimeProvenance {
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

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedNonrepeatingModal53cca0898450f0a1V1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecTargetsModes {
    pub mode_1: Value,
    pub mode_2: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedNonrepeatingModal53cca0898450f0a1V1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecTriggersItem {
    pub condition: Option<Value>,
    pub effect_nodes: Vec<Value>,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal53cca0898450f0a1V1SpecTrustClosure {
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
pub struct FixedNonrepeatingModal53cca0898450f0a1V1Spec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<FixedNonrepeatingModal53cca0898450f0a1V1SpecContinuousEffectsItem>,
    pub copy_behavior: Vec<Value>,
    pub costs: Option<Value>,
    pub delayed_effects: Vec<Value>,
    pub durations: Vec<Value>,
    pub effect_nodes: Vec<Value>,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Vec<Value>,
    pub modes: Vec<FixedNonrepeatingModal53cca0898450f0a1V1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedNonrepeatingModal53cca0898450f0a1V1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedNonrepeatingModal53cca0898450f0a1V1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedNonrepeatingModal53cca0898450f0a1V1SpecTargets,
    pub timing_permissions: FixedNonrepeatingModal53cca0898450f0a1V1SpecTimingPermissions,
    pub triggers: Vec<FixedNonrepeatingModal53cca0898450f0a1V1SpecTriggersItem>,
    pub trust_closure: FixedNonrepeatingModal53cca0898450f0a1V1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers
// ---------------------------------------------------------------------------

pub fn parse_cast_targeted_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::cast_targeted_graveyard_spell: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::cast_targeted_graveyard_spell: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::cast_targeted_graveyard_spell: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::cast_targeted_graveyard_spell: missing string op"))?;
    if tag_value != "cast_targeted_graveyard_spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::cast_targeted_graveyard_spell: expected op cast_targeted_graveyard_spell, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastTargetedGraveyardSpellSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::cast_targeted_graveyard_spell: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.declaration-restriction.v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::ability.static.declaration-restriction.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.declaration-restriction.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::ability.static.declaration-restriction.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.declaration-restriction.v1: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::ability.static.declaration-restriction.v1: invalid spec: {err}"))
    })
}

pub fn parse_shuffle_controller_library_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ShuffleControllerLibrarySpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::shuffle_controller_library: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::shuffle_controller_library: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::shuffle_controller_library: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_SHUFFLE_CONTROLLER_LIBRARY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::shuffle_controller_library: missing string op"))?;
    if tag_value != "shuffle_controller_library" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::shuffle_controller_library: expected op shuffle_controller_library, got {tag_value}"
        )));
    }
    serde_json::from_value::<ShuffleControllerLibrarySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::shuffle_controller_library: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_result_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedResultV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-result.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: expected handler_id ability.activated.mana.fixed-result.v2, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedResultV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::ability.activated.mana.fixed-result.v2: invalid spec: {err}"))
    })
}

pub fn parse_exile_until_nonland_then_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileUntilNonlandThenCastSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::exile_until_nonland_then_cast: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::exile_until_nonland_then_cast: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::exile_until_nonland_then_cast: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_EXILE_UNTIL_NONLAND_THEN_CAST_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::exile_until_nonland_then_cast: missing string op"))?;
    if tag_value != "exile_until_nonland_then_cast" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::exile_until_nonland_then_cast: expected op exile_until_nonland_then_cast, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExileUntilNonlandThenCastSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::exile_until_nonland_then_cast: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_colorless_characteristic_definition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticColorlessCharacteristicDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_ABILITY_STATIC_COLORLESS_CHARACTERISTIC_DEFINITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: missing string handler_id"))?;
    if tag_value != "ability.static.colorless-characteristic-definition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: expected handler_id ability.static.colorless-characteristic-definition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticColorlessCharacteristicDefinitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::ability.static.colorless-characteristic-definition.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e4ecd56c_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE4ecd56cSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E4ECD56C_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E4ECD56C_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE4ecd56cSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e4ecd56c: invalid spec: {err}"))
    })
}

pub fn parse_create_token_e4ecfccd_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenE4ecfccdSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e4ecfccd: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::create_token__e4ecfccd: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_CREATE_TOKEN_E4ECFCCD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e4ecfccd: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_CREATE_TOKEN_E4ECFCCD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::create_token__e4ecfccd: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e4ecfccd: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenE4ecfccdSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::create_token__e4ecfccd: invalid spec: {err}"))
    })
}

pub fn parse_populate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PopulateSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::populate: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::populate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_POPULATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::populate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_POPULATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::populate: missing string op"))?;
    if tag_value != "populate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::populate: expected op populate, got {tag_value}"
        )));
    }
    serde_json::from_value::<PopulateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::populate: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_v1_e4f1acd6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV1E4f1acd6Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_ABILITY_STATIC_ENCHANT_V1_E4F1ACD6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_ABILITY_STATIC_ENCHANT_V1_E4F1ACD6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV1E4f1acd6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::ability.static.enchant.v1__e4f1acd6: invalid spec: {err}"))
    })
}

pub fn parse_p2_b2_53_sierra_combat_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B253SierraCombatDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_P2_B2_53_SIERRA_COMBAT_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_P2_B2_53_SIERRA_COMBAT_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: missing string op"))?;
    if tag_value != "p2_b2_53_sierra_combat_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: expected op p2_b2_53_sierra_combat_damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B253SierraCombatDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::p2_b2_53_sierra_combat_damage: invalid spec: {err}"))
    })
}

pub fn parse_fixed_permanent_additional_cost_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedPermanentAdditionalCostV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_FIXED_PERMANENT_ADDITIONAL_COST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: missing string kind"))?;
    if tag_value != "spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: expected kind spell, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedPermanentAdditionalCostV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::fixed-permanent-additional-cost-v1: invalid spec: {err}"))
    })
}

pub fn parse_p2_b2_25_wayta_fight_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B225WaytaFightSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_25_wayta_fight: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::p2_b2_25_wayta_fight: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_P2_B2_25_WAYTA_FIGHT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_25_wayta_fight: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_P2_B2_25_WAYTA_FIGHT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::p2_b2_25_wayta_fight: missing string op"))?;
    if tag_value != "p2_b2_25_wayta_fight" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_25_wayta_fight: expected op p2_b2_25_wayta_fight, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B225WaytaFightSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::p2_b2_25_wayta_fight: invalid spec: {err}"))
    })
}

pub fn parse_p2_b5_34_too_evil_to_stay_dead_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B534TooEvilToStayDeadSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_P2_B5_34_TOO_EVIL_TO_STAY_DEAD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_P2_B5_34_TOO_EVIL_TO_STAY_DEAD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: missing string op"))?;
    if tag_value != "p2_b5_34_too_evil_to_stay_dead" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: expected op p2_b5_34_too_evil_to_stay_dead, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B534TooEvilToStayDeadSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::p2_b5_34_too_evil_to_stay_dead: invalid spec: {err}"))
    })
}

pub fn parse_inspect_opponent_shuffled_library_top_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<InspectOpponentShuffledLibraryTopSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_INSPECT_OPPONENT_SHUFFLED_LIBRARY_TOP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_INSPECT_OPPONENT_SHUFFLED_LIBRARY_TOP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: missing string op"))?;
    if tag_value != "inspect_opponent_shuffled_library_top" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: expected op inspect_opponent_shuffled_library_top, got {tag_value}"
        )));
    }
    serde_json::from_value::<InspectOpponentShuffledLibraryTopSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::inspect_opponent_shuffled_library_top: invalid spec: {err}"))
    })
}

pub fn parse_enshrouding_mist_pump_shield_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EnshroudingMistPumpShieldSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::enshrouding_mist_pump_shield: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::enshrouding_mist_pump_shield: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_ENSHROUDING_MIST_PUMP_SHIELD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::enshrouding_mist_pump_shield: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_ENSHROUDING_MIST_PUMP_SHIELD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::enshrouding_mist_pump_shield: missing string op"))?;
    if tag_value != "enshrouding_mist_pump_shield" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::enshrouding_mist_pump_shield: expected op enshrouding_mist_pump_shield, got {tag_value}"
        )));
    }
    serde_json::from_value::<EnshroudingMistPumpShieldSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::enshrouding_mist_pump_shield: invalid spec: {err}"))
    })
}

pub fn parse_put_cards_from_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutCardsFromHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::put_cards_from_hand: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::put_cards_from_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_PUT_CARDS_FROM_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::put_cards_from_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_PUT_CARDS_FROM_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::put_cards_from_hand: missing string op"))?;
    if tag_value != "put_cards_from_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::put_cards_from_hand: expected op put_cards_from_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<PutCardsFromHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::put_cards_from_hand: invalid spec: {err}"))
    })
}

pub fn parse_search_e519cebf_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchE519cebfSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e519cebf: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::search__e519cebf: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_SEARCH_E519CEBF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e519cebf: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_SEARCH_E519CEBF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::search__e519cebf: missing string op"))?;
    if tag_value != "search" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e519cebf: expected op search, got {tag_value}"
        )));
    }
    serde_json::from_value::<SearchE519cebfSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::search__e519cebf: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_e51f89c8_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1E51f89c8Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_PRINTED_KEYWORD_LIST_V1_E51F89C8_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_PRINTED_KEYWORD_LIST_V1_E51F89C8_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: missing string kind"))?;
    if tag_value != "static" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: expected kind static, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1E51f89c8Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::printed-keyword-list-v1__e51f89c8: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::move_public_zone_set: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::move_public_zone_set: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e53532db_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E53532DB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E53532DB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e53532db: invalid spec: {err}"))
    })
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_RETURN_PERMANENT_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: expected op return_permanent_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnPermanentTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::return_permanent_targets_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_casting_kicker_fixed_mana_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingKickerFixedManaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_CASTING_KICKER_FIXED_MANA_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: missing string handler_id"))?;
    if tag_value != "casting.kicker.fixed-mana.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: expected handler_id casting.kicker.fixed-mana.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingKickerFixedManaV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::casting.kicker.fixed-mana.v1: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.fixed-query-keyword-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: expected handler_id continuous.ability.fixed-query-keyword-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityFixedQueryKeywordGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::continuous.ability.fixed-query-keyword-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_fixed_choose_one_modal_c6142cafa2aa7eda_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedChooseOneModalC6142cafa2aa7edaV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_FIXED_CHOOSE_ONE_MODAL_C6142CAFA2AA7EDA_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_FIXED_CHOOSE_ONE_MODAL_C6142CAFA2AA7EDA_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: missing string kind"))?;
    if tag_value != "spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: expected kind spell, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedChooseOneModalC6142cafa2aa7edaV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::fixed-choose-one-modal-c6142cafa2aa7eda-v1: invalid spec: {err}"))
    })
}

pub fn parse_become_monarch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<BecomeMonarchSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::become_monarch: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::become_monarch: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_BECOME_MONARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::become_monarch: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_BECOME_MONARCH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::become_monarch: missing string op"))?;
    if tag_value != "become_monarch" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::become_monarch: expected op become_monarch, got {tag_value}"
        )));
    }
    serde_json::from_value::<BecomeMonarchSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::become_monarch: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_e56056dc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSetE56056dcSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e56056dc: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::damage_fixed_set__e56056dc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_DAMAGE_FIXED_SET_E56056DC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e56056dc: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_DAMAGE_FIXED_SET_E56056DC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::damage_fixed_set__e56056dc: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e56056dc: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSetE56056dcSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::damage_fixed_set__e56056dc: invalid spec: {err}"))
    })
}

pub fn parse_p2_b5_46_rokus_mastery_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B546RokusMasterySpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_46_rokus_mastery: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::p2_b5_46_rokus_mastery: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_P2_B5_46_ROKUS_MASTERY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_46_rokus_mastery: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_P2_B5_46_ROKUS_MASTERY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::p2_b5_46_rokus_mastery: missing string op"))?;
    if tag_value != "p2_b5_46_rokus_mastery" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b5_46_rokus_mastery: expected op p2_b5_46_rokus_mastery, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B546RokusMasterySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::p2_b5_46_rokus_mastery: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e56a9b7b_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E56A9B7B_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E56A9B7B_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::apply_source_characteristics_until_end_of_turn__e56a9b7b: invalid spec: {err}"))
    })
}

pub fn parse_untap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::untap: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::untap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_UNTAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::untap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_UNTAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::untap: missing string op"))?;
    if tag_value != "untap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::untap: expected op untap, got {tag_value}"
        )));
    }
    serde_json::from_value::<UntapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::untap: invalid spec: {err}"))
    })
}

pub fn parse_create_token_e579a72f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenE579a72fSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e579a72f: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::create_token__e579a72f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_CREATE_TOKEN_E579A72F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e579a72f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_CREATE_TOKEN_E579A72F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::create_token__e579a72f: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::create_token__e579a72f: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenE579a72fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::create_token__e579a72f: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_e57d90ad_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSetE57d90adSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e57d90ad: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::damage_fixed_set__e57d90ad: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_DAMAGE_FIXED_SET_E57D90AD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e57d90ad: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_DAMAGE_FIXED_SET_E57D90AD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::damage_fixed_set__e57d90ad: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::damage_fixed_set__e57d90ad: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSetE57d90adSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::damage_fixed_set__e57d90ad: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_e5912d21_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1E5912d21Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_PRINTED_KEYWORD_LIST_V1_E5912D21_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_PRINTED_KEYWORD_LIST_V1_E5912D21_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: missing string kind"))?;
    if tag_value != "static" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: expected kind static, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1E5912d21Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::printed-keyword-list-v1__e5912d21: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::mill: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_MILL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::mill: missing string op"))?;
    if tag_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::mill: expected op mill, got {tag_value}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::mill: invalid spec: {err}"))
    })
}

pub fn parse_add_types_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::add_types_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::add_types_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::add_types_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::add_types_until_end_of_turn: missing string op"))?;
    if tag_value != "add_types_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::add_types_until_end_of_turn: expected op add_types_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<AddTypesUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::add_types_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_search_e5b43523_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchE5b43523Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e5b43523: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::search__e5b43523: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_SEARCH_E5B43523_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e5b43523: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_SEARCH_E5B43523_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::search__e5b43523: missing string op"))?;
    if tag_value != "search" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::search__e5b43523: expected op search, got {tag_value}"
        )));
    }
    serde_json::from_value::<SearchE5b43523Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::search__e5b43523: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::life: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::life: invalid spec: {err}"))
    })
}

pub fn parse_fixed_choose_one_modal_de31057ca1bc011b_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedChooseOneModalDe31057ca1bc011bV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_FIXED_CHOOSE_ONE_MODAL_DE31057CA1BC011B_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_FIXED_CHOOSE_ONE_MODAL_DE31057CA1BC011B_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: missing string kind"))?;
    if tag_value != "spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: expected kind spell, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedChooseOneModalDe31057ca1bc011bV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::fixed-choose-one-modal-de31057ca1bc011b-v1: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::lose_life: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::lose_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::lose_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_LOSE_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::lose_life: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::lose_life: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::lose_life: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_v1_e5d896f0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV1E5d896f0Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_ABILITY_STATIC_ENCHANT_V1_E5D896F0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_ABILITY_STATIC_ENCHANT_V1_E5D896F0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV1E5d896f0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::ability.static.enchant.v1__e5d896f0: invalid spec: {err}"))
    })
}

pub fn parse_grant_cast_permission_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantCastPermissionSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::grant_cast_permission: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::grant_cast_permission: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_GRANT_CAST_PERMISSION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::grant_cast_permission: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_GRANT_CAST_PERMISSION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::grant_cast_permission: missing string op"))?;
    if tag_value != "grant_cast_permission" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::grant_cast_permission: expected op grant_cast_permission, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantCastPermissionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::grant_cast_permission: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::apply_if_public_condition: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::apply_if_public_condition: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_p2_b2_18_master_gallifrey_make_them_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218MasterGallifreyMakeThemPaySpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_P2_B2_18_MASTER_GALLIFREY_MAKE_THEM_PAY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_P2_B2_18_MASTER_GALLIFREY_MAKE_THEM_PAY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: missing string op"))?;
    if tag_value != "p2_b2_18_master_gallifrey_make_them_pay" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: expected op p2_b2_18_master_gallifrey_make_them_pay, got {tag_value}"
        )));
    }
    serde_json::from_value::<P2B218MasterGallifreyMakeThemPaySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::p2_b2_18_master_gallifrey_make_them_pay: invalid spec: {err}"))
    })
}

pub fn parse_reveal_each_library_top_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RevealEachLibraryTopSpec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::reveal_each_library_top: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::reveal_each_library_top: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::reveal_each_library_top: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_REVEAL_EACH_LIBRARY_TOP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::reveal_each_library_top: missing string op"))?;
    if tag_value != "reveal_each_library_top" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::reveal_each_library_top: expected op reveal_each_library_top, got {tag_value}"
        )));
    }
    serde_json::from_value::<RevealEachLibraryTopSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::reveal_each_library_top: invalid spec: {err}"))
    })
}

pub fn parse_fixed_nonrepeating_modal_53cca0898450f0a1_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedNonrepeatingModal53cca0898450f0a1V1Spec> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_FIXED_NONREPEATING_MODAL_53CCA0898450F0A1_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_FIXED_NONREPEATING_MODAL_53CCA0898450F0A1_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: missing string kind"))?;
    if tag_value != "triggered" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: expected kind triggered, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedNonrepeatingModal53cca0898450f0a1V1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_46::fixed-nonrepeating-modal-53cca0898450f0a1-v1: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2946Spec {
    CastTargetedGraveyardSpell(CastTargetedGraveyardSpellSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ShuffleControllerLibrary(ShuffleControllerLibrarySpec),
    AbilityActivatedManaFixedResultV2(AbilityActivatedManaFixedResultV2Spec),
    ExileUntilNonlandThenCast(ExileUntilNonlandThenCastSpec),
    AbilityStaticColorlessCharacteristicDefinitionV1(AbilityStaticColorlessCharacteristicDefinitionV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurnE4ecd56c(ApplySourceCharacteristicsUntilEndOfTurnE4ecd56cSpec),
    CreateTokenE4ecfccd(CreateTokenE4ecfccdSpec),
    Populate(PopulateSpec),
    AbilityStaticEnchantV1E4f1acd6(AbilityStaticEnchantV1E4f1acd6Spec),
    P2B253SierraCombatDamage(P2B253SierraCombatDamageSpec),
    FixedPermanentAdditionalCostV1(FixedPermanentAdditionalCostV1Spec),
    P2B225WaytaFight(P2B225WaytaFightSpec),
    P2B534TooEvilToStayDead(P2B534TooEvilToStayDeadSpec),
    InspectOpponentShuffledLibraryTop(InspectOpponentShuffledLibraryTopSpec),
    EnshroudingMistPumpShield(EnshroudingMistPumpShieldSpec),
    PutCardsFromHand(PutCardsFromHandSpec),
    SearchE519cebf(SearchE519cebfSpec),
    PrintedKeywordListV1E51f89c8(PrintedKeywordListV1E51f89c8Spec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    ApplySourceCharacteristicsUntilEndOfTurnE53532db(ApplySourceCharacteristicsUntilEndOfTurnE53532dbSpec),
    ReturnPermanentTargetsToOwnerHand(ReturnPermanentTargetsToOwnerHandSpec),
    CastingKickerFixedManaV1(CastingKickerFixedManaV1Spec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    FixedChooseOneModalC6142cafa2aa7edaV1(FixedChooseOneModalC6142cafa2aa7edaV1Spec),
    BecomeMonarch(BecomeMonarchSpec),
    DamageFixedSetE56056dc(DamageFixedSetE56056dcSpec),
    P2B546RokusMastery(P2B546RokusMasterySpec),
    ApplySourceCharacteristicsUntilEndOfTurnE56a9b7b(ApplySourceCharacteristicsUntilEndOfTurnE56a9b7bSpec),
    Untap(UntapSpec),
    CreateTokenE579a72f(CreateTokenE579a72fSpec),
    DamageFixedSetE57d90ad(DamageFixedSetE57d90adSpec),
    PrintedKeywordListV1E5912d21(PrintedKeywordListV1E5912d21Spec),
    Mill(MillSpec),
    AddTypesUntilEndOfTurn(AddTypesUntilEndOfTurnSpec),
    SearchE5b43523(SearchE5b43523Spec),
    Life(LifeSpec),
    FixedChooseOneModalDe31057ca1bc011bV1(FixedChooseOneModalDe31057ca1bc011bV1Spec),
    LoseLife(LoseLifeSpec),
    AbilityStaticEnchantV1E5d896f0(AbilityStaticEnchantV1E5d896f0Spec),
    GrantCastPermission(GrantCastPermissionSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    P2B218MasterGallifreyMakeThemPay(P2B218MasterGallifreyMakeThemPaySpec),
    RevealEachLibraryTop(RevealEachLibraryTopSpec),
    FixedNonrepeatingModal53cca0898450f0a1V1(FixedNonrepeatingModal53cca0898450f0a1V1Spec),
}

pub fn dispatch_w8_bulk_2_9_46(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2946Spec>> {
    if schema_version < MIN_W8_BULK_2_9_46_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_46::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_46_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "cast_targeted_graveyard_spell" => W8Bulk2946Spec::CastTargetedGraveyardSpell(parse_cast_targeted_graveyard_spell_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2946Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, node)?),
        "shuffle_controller_library" => W8Bulk2946Spec::ShuffleControllerLibrary(parse_shuffle_controller_library_spec(schema_version, node)?),
        "ability.activated.mana.fixed-result.v2" => W8Bulk2946Spec::AbilityActivatedManaFixedResultV2(parse_ability_activated_mana_fixed_result_v2_spec(schema_version, node)?),
        "exile_until_nonland_then_cast" => W8Bulk2946Spec::ExileUntilNonlandThenCast(parse_exile_until_nonland_then_cast_spec(schema_version, node)?),
        "ability.static.colorless-characteristic-definition.v1" => W8Bulk2946Spec::AbilityStaticColorlessCharacteristicDefinitionV1(parse_ability_static_colorless_characteristic_definition_v1_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e4ecd56c" => W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE4ecd56c(parse_apply_source_characteristics_until_end_of_turn_e4ecd56c_spec(schema_version, node)?),
        "create_token__e4ecfccd" => W8Bulk2946Spec::CreateTokenE4ecfccd(parse_create_token_e4ecfccd_spec(schema_version, node)?),
        "populate" => W8Bulk2946Spec::Populate(parse_populate_spec(schema_version, node)?),
        "ability.static.enchant.v1__e4f1acd6" => W8Bulk2946Spec::AbilityStaticEnchantV1E4f1acd6(parse_ability_static_enchant_v1_e4f1acd6_spec(schema_version, node)?),
        "p2_b2_53_sierra_combat_damage" => W8Bulk2946Spec::P2B253SierraCombatDamage(parse_p2_b2_53_sierra_combat_damage_spec(schema_version, node)?),
        "fixed-permanent-additional-cost-v1" => W8Bulk2946Spec::FixedPermanentAdditionalCostV1(parse_fixed_permanent_additional_cost_v1_spec(schema_version, node)?),
        "p2_b2_25_wayta_fight" => W8Bulk2946Spec::P2B225WaytaFight(parse_p2_b2_25_wayta_fight_spec(schema_version, node)?),
        "p2_b5_34_too_evil_to_stay_dead" => W8Bulk2946Spec::P2B534TooEvilToStayDead(parse_p2_b5_34_too_evil_to_stay_dead_spec(schema_version, node)?),
        "inspect_opponent_shuffled_library_top" => W8Bulk2946Spec::InspectOpponentShuffledLibraryTop(parse_inspect_opponent_shuffled_library_top_spec(schema_version, node)?),
        "enshrouding_mist_pump_shield" => W8Bulk2946Spec::EnshroudingMistPumpShield(parse_enshrouding_mist_pump_shield_spec(schema_version, node)?),
        "put_cards_from_hand" => W8Bulk2946Spec::PutCardsFromHand(parse_put_cards_from_hand_spec(schema_version, node)?),
        "search__e519cebf" => W8Bulk2946Spec::SearchE519cebf(parse_search_e519cebf_spec(schema_version, node)?),
        "printed-keyword-list-v1__e51f89c8" => W8Bulk2946Spec::PrintedKeywordListV1E51f89c8(parse_printed_keyword_list_v1_e51f89c8_spec(schema_version, node)?),
        "move_public_zone_set" => W8Bulk2946Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e53532db" => W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE53532db(parse_apply_source_characteristics_until_end_of_turn_e53532db_spec(schema_version, node)?),
        "return_permanent_targets_to_owner_hand" => W8Bulk2946Spec::ReturnPermanentTargetsToOwnerHand(parse_return_permanent_targets_to_owner_hand_spec(schema_version, node)?),
        "casting.kicker.fixed-mana.v1" => W8Bulk2946Spec::CastingKickerFixedManaV1(parse_casting_kicker_fixed_mana_v1_spec(schema_version, node)?),
        "continuous.ability.fixed-query-keyword-grant.v1" => W8Bulk2946Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, node)?),
        "fixed-choose-one-modal-c6142cafa2aa7eda-v1" => W8Bulk2946Spec::FixedChooseOneModalC6142cafa2aa7edaV1(parse_fixed_choose_one_modal_c6142cafa2aa7eda_v1_spec(schema_version, node)?),
        "become_monarch" => W8Bulk2946Spec::BecomeMonarch(parse_become_monarch_spec(schema_version, node)?),
        "damage_fixed_set__e56056dc" => W8Bulk2946Spec::DamageFixedSetE56056dc(parse_damage_fixed_set_e56056dc_spec(schema_version, node)?),
        "p2_b5_46_rokus_mastery" => W8Bulk2946Spec::P2B546RokusMastery(parse_p2_b5_46_rokus_mastery_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e56a9b7b" => W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE56a9b7b(parse_apply_source_characteristics_until_end_of_turn_e56a9b7b_spec(schema_version, node)?),
        "untap" => W8Bulk2946Spec::Untap(parse_untap_spec(schema_version, node)?),
        "create_token__e579a72f" => W8Bulk2946Spec::CreateTokenE579a72f(parse_create_token_e579a72f_spec(schema_version, node)?),
        "damage_fixed_set__e57d90ad" => W8Bulk2946Spec::DamageFixedSetE57d90ad(parse_damage_fixed_set_e57d90ad_spec(schema_version, node)?),
        "printed-keyword-list-v1__e5912d21" => W8Bulk2946Spec::PrintedKeywordListV1E5912d21(parse_printed_keyword_list_v1_e5912d21_spec(schema_version, node)?),
        "mill" => W8Bulk2946Spec::Mill(parse_mill_spec(schema_version, node)?),
        "add_types_until_end_of_turn" => W8Bulk2946Spec::AddTypesUntilEndOfTurn(parse_add_types_until_end_of_turn_spec(schema_version, node)?),
        "search__e5b43523" => W8Bulk2946Spec::SearchE5b43523(parse_search_e5b43523_spec(schema_version, node)?),
        "life" => W8Bulk2946Spec::Life(parse_life_spec(schema_version, node)?),
        "fixed-choose-one-modal-de31057ca1bc011b-v1" => W8Bulk2946Spec::FixedChooseOneModalDe31057ca1bc011bV1(parse_fixed_choose_one_modal_de31057ca1bc011b_v1_spec(schema_version, node)?),
        "lose_life" => W8Bulk2946Spec::LoseLife(parse_lose_life_spec(schema_version, node)?),
        "ability.static.enchant.v1__e5d896f0" => W8Bulk2946Spec::AbilityStaticEnchantV1E5d896f0(parse_ability_static_enchant_v1_e5d896f0_spec(schema_version, node)?),
        "grant_cast_permission" => W8Bulk2946Spec::GrantCastPermission(parse_grant_cast_permission_spec(schema_version, node)?),
        "apply_if_public_condition" => W8Bulk2946Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?),
        "p2_b2_18_master_gallifrey_make_them_pay" => W8Bulk2946Spec::P2B218MasterGallifreyMakeThemPay(parse_p2_b2_18_master_gallifrey_make_them_pay_spec(schema_version, node)?),
        "reveal_each_library_top" => W8Bulk2946Spec::RevealEachLibraryTop(parse_reveal_each_library_top_spec(schema_version, node)?),
        "fixed-nonrepeating-modal-53cca0898450f0a1-v1" => W8Bulk2946Spec::FixedNonrepeatingModal53cca0898450f0a1V1(parse_fixed_nonrepeating_modal_53cca0898450f0a1_v1_spec(schema_version, node)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid sample payload JSON")
    }

    #[test]
    fn parses_group_01_to_05() {
        let n01 = sample_payload("{\"card\": \"$target.0\", \"exile_on_graveyard\": true, \"op\": \"cast_targeted_graveyard_spell\", \"owned_trigger_cast_scope\": \"instant_sorcery_mv4\", \"owner_relation\": \"you\", \"player\": \"$controller\"}");
        let s01 = parse_cast_targeted_graveyard_spell_spec(6, &n01).expect("cast_targeted_graveyard_spell");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "cast_targeted_graveyard_spell", &n01).expect("dispatch"), Some(W8Bulk2946Spec::CastTargetedGraveyardSpell(ref d)) if d == &s01));
        let n02 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": null, \"count\": 2, \"declarations\": [\"attack\", \"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"minimum_total_selections\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-attack-block-not-alone-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s02 = parse_ability_static_declaration_restriction_v1_spec(6, &n02).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "ability.static.declaration-restriction.v1", &n02).expect("dispatch"), Some(W8Bulk2946Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s02));
        let n03 = sample_payload("{\"op\": \"shuffle_controller_library\", \"player\": \"$target.0\", \"target_library_shuffle_version\": 1}");
        let s03 = parse_shuffle_controller_library_spec(6, &n03).expect("shuffle_controller_library");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "shuffle_controller_library", &n03).expect("dispatch"), Some(W8Bulk2946Spec::ShuffleControllerLibrary(ref d)) if d == &s03));
        let n04 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}, Remove a depletion counter from this land\", \"effect_text\": \"Add {U}{U}. If there are no depletion counters on this land, sacrifice it.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 2, \"W\": 0}}], \"oracle_line\": \"{T}, Remove a depletion counter from this land: Add {U}{U}. If there are no depletion counters on this land, sacrifice it.\", \"result\": {\"amount\": 0, \"counter_name\": \"depletion\", \"kind\": \"sacrifice_if_no_counters\", \"schema_version\": 2}, \"sacrifice_source\": false, \"source_counter_removal_cost\": {\"amount\": 1, \"counter_name\": \"depletion\", \"schema_version\": 1}, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-result.v2\", \"schema_version\": 2}");
        let s04 = parse_ability_activated_mana_fixed_result_v2_spec(6, &n04).expect("ability.activated.mana.fixed-result.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "ability.activated.mana.fixed-result.v2", &n04).expect("dispatch"), Some(W8Bulk2946Spec::AbilityActivatedManaFixedResultV2(ref d)) if d == &s04));
        let n05 = sample_payload("{\"op\": \"exile_until_nonland_then_cast\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s05 = parse_exile_until_nonland_then_cast_spec(6, &n05).expect("exile_until_nonland_then_cast");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "exile_until_nonland_then_cast", &n05).expect("dispatch"), Some(W8Bulk2946Spec::ExileUntilNonlandThenCast(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"colorless_characteristic_definition\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.colorless-characteristic-definition.v1\", \"schema_version\": 1}");
        let s06 = parse_ability_static_colorless_characteristic_definition_v1_spec(6, &n06).expect("ability.static.colorless-characteristic-definition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "ability.static.colorless-characteristic-definition.v1", &n06).expect("dispatch"), Some(W8Bulk2946Spec::AbilityStaticColorlessCharacteristicDefinitionV1(ref d)) if d == &s06));
        let n07 = sample_payload("{\"card\": \"$target.0\", \"color_mode\": \"set\", \"colors\": [\"W\"], \"duration\": \"until_end_of_turn\", \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 22}");
        let s07 = parse_apply_source_characteristics_until_end_of_turn_e4ecd56c_spec(6, &n07).expect("apply_source_characteristics_until_end_of_turn__e4ecd56c");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "apply_source_characteristics_until_end_of_turn__e4ecd56c", &n07).expect("dispatch"), Some(W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE4ecd56c(ref d)) if d == &s07));
        let n08 = sample_payload("{\"characteristics\": {\"colors\": [], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Artifact Creature \u{2014} Thopter\"}, \"controller\": \"$controller\", \"name\": \"Thopter Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s08 = parse_create_token_e4ecfccd_spec(6, &n08).expect("create_token__e4ecfccd");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "create_token__e4ecfccd", &n08).expect("dispatch"), Some(W8Bulk2946Spec::CreateTokenE4ecfccd(ref d)) if d == &s08));
        let n09 = sample_payload("{\"op\": \"populate\", \"schema_version\": 3}");
        let s09 = parse_populate_spec(6, &n09).expect("populate");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "populate", &n09).expect("dispatch"), Some(W8Bulk2946Spec::Populate(ref d)) if d == &s09));
        let n10 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s10 = parse_ability_static_enchant_v1_e4f1acd6_spec(6, &n10).expect("ability.static.enchant.v1__e4f1acd6");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "ability.static.enchant.v1__e4f1acd6", &n10).expect("dispatch"), Some(W8Bulk2946Spec::AbilityStaticEnchantV1E4f1acd6(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"op\": \"p2_b2_53_sierra_combat_damage\", \"p2_b2_53_version\": 1}");
        let s11 = parse_p2_b2_53_sierra_combat_damage_spec(6, &n11).expect("p2_b2_53_sierra_combat_damage");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "p2_b2_53_sierra_combat_damage", &n11).expect("dispatch"), Some(W8Bulk2946Spec::P2B253SierraCombatDamage(ref d)) if d == &s11));
        let n12 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.fixed_sacrifice\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"additional_costs\": [{\"choice_field\": \"sacrifice_cards\", \"count\": 1, \"kind\": \"sacrifice\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}]}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Grafted Identity\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-permanent-additional-cost-declaration\", \"cr-601-casting-spells\"], \"destination\": \"battlefield\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"ba3a07a1d17dff65f300284ff30264a31e4aa30c3c54d3da9c8527bbb5c52778\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_program_admission\": {\"material_residual_count\": 0, \"oracle_ir_status\": \"exact\", \"schema_version\": 1}, \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"b6a5e9dc15faa149b9f40daa562311c8ecd9a4f517ca58300555de49bc81b403\", \"source_oracle_hash\": \"a50ac5cd965d4b7a6225f645968d7360c135e277a1f4c0092ce32a098ead5d33\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 63, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-permanent-additional-cost-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-permanent-additional-cost-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e4fb97b5-0d4a-4c9a-bd51-42ff723b5854:spell:front\", \"source_span\": {\"end\": 63, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"ba3a07a1d17dff65f300284ff30264a31e4aa30c3c54d3da9c8527bbb5c52778\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.fixed_sacrifice\", \"trigger.event.normalized_zone_change\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.fixed_sacrifice\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s12 = parse_fixed_permanent_additional_cost_v1_spec(6, &n12).expect("fixed-permanent-additional-cost-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "fixed-permanent-additional-cost-v1", &n12).expect("dispatch"), Some(W8Bulk2946Spec::FixedPermanentAdditionalCostV1(ref d)) if d == &s12));
        let n13 = sample_payload("{\"op\": \"p2_b2_25_wayta_fight\", \"p2_b2_25_version\": 1, \"player\": \"$controller\"}");
        let s13 = parse_p2_b2_25_wayta_fight_spec(6, &n13).expect("p2_b2_25_wayta_fight");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "p2_b2_25_wayta_fight", &n13).expect("dispatch"), Some(W8Bulk2946Spec::P2B225WaytaFight(ref d)) if d == &s13));
        let n14 = sample_payload("{\"op\": \"p2_b5_34_too_evil_to_stay_dead\", \"p2_b5_34_version\": 1, \"player\": \"$controller\", \"threshold\": 4}");
        let s14 = parse_p2_b5_34_too_evil_to_stay_dead_spec(6, &n14).expect("p2_b5_34_too_evil_to_stay_dead");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "p2_b5_34_too_evil_to_stay_dead", &n14).expect("dispatch"), Some(W8Bulk2946Spec::P2B534TooEvilToStayDead(ref d)) if d == &s14));
        let n15 = sample_payload("{\"library_owner\": \"$context.player\", \"op\": \"inspect_opponent_shuffled_library_top\", \"player\": \"$controller\", \"schema_version\": 1, \"shuffle_count\": \"$context.shuffle_count\"}");
        let s15 = parse_inspect_opponent_shuffled_library_top_spec(6, &n15).expect("inspect_opponent_shuffled_library_top");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "inspect_opponent_shuffled_library_top", &n15).expect("dispatch"), Some(W8Bulk2946Spec::InspectOpponentShuffledLibraryTop(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"op\": \"enshrouding_mist_pump_shield\", \"player\": \"$controller\"}");
        let s16 = parse_enshrouding_mist_pump_shield_spec(6, &n16).expect("enshrouding_mist_pump_shield");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "enshrouding_mist_pump_shield", &n16).expect("dispatch"), Some(W8Bulk2946Spec::EnshroudingMistPumpShield(ref d)) if d == &s16));
        let n17 = sample_payload("{\"op\": \"put_cards_from_hand\", \"player\": \"$controller\", \"selection\": {\"maximum\": 2, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"schema_version\": 1, \"tapped\": true}}");
        let s17 = parse_put_cards_from_hand_spec(6, &n17).expect("put_cards_from_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "put_cards_from_hand", &n17).expect("dispatch"), Some(W8Bulk2946Spec::PutCardsFromHand(ref d)) if d == &s17));
        let n18 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": true, \"selector\": {\"subtypes_any\": [\"plains\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s18 = parse_search_e519cebf_spec(6, &n18).expect("search__e519cebf");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "search__e519cebf", &n18).expect("dispatch"), Some(W8Bulk2946Spec::SearchE519cebf(ref d)) if d == &s18));
        let n19 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Incisor Glider \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"2496bff855af65b27687786eb47a8b5f86c4e6d78b9d20c67ad9b072be7bafaf\", \"source_oracle_hash\": \"08f245480093b364775898be21d297f139aaa9c4398179f635134a647fdeaee5\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e51f89c8-3d7f-4f1a-bc35-67b92db20e10:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s19 = parse_printed_keyword_list_v1_e51f89c8_spec(6, &n19).expect("printed-keyword-list-v1__e51f89c8");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "printed-keyword-list-v1__e51f89c8", &n19).expect("dispatch"), Some(W8Bulk2946Spec::PrintedKeywordListV1E51f89c8(ref d)) if d == &s19));
        let n20 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": \"actor\", \"battlefield_tapped\": false, \"destination\": \"battlefield\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 3, \"seat_relation\": \"any\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s20 = parse_move_public_zone_set_spec(6, &n20).expect("move_public_zone_set");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "move_public_zone_set", &n20).expect("dispatch"), Some(W8Bulk2946Spec::MovePublicZoneSet(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"forest\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"forest\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s21 = parse_apply_source_characteristics_until_end_of_turn_e53532db_spec(6, &n21).expect("apply_source_characteristics_until_end_of_turn__e53532db");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "apply_source_characteristics_until_end_of_turn__e53532db", &n21).expect("dispatch"), Some(W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE53532db(ref d)) if d == &s21));
        let n22 = sample_payload("{\"announced_target_count\": true, \"cards\": \"$targets\", \"maximum_targets\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"return_permanent_targets_to_owner_hand\"}");
        let s22 = parse_return_permanent_targets_to_owner_hand_spec(6, &n22).expect("return_permanent_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "return_permanent_targets_to_owner_hand", &n22).expect("dispatch"), Some(W8Bulk2946Spec::ReturnPermanentTargetsToOwnerHand(ref d)) if d == &s22));
        let n23 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.kicker.fixed-mana.v1\", \"kicker\": {\"ability_id\": \"ab1\", \"cost_text\": \"{2}{G}\", \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 1, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"oracle_line\": \"Kicker {2}{G} (You may pay an additional {2}{G} as you cast this spell.)\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s23 = parse_casting_kicker_fixed_mana_v1_spec(6, &n23).expect("casting.kicker.fixed-mana.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "casting.kicker.fixed-mana.v1", &n23).expect("dispatch"), Some(W8Bulk2946Spec::CastingKickerFixedManaV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"condition\": {\"exclude_source\": false, \"predicate\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"counter_name\": \"+1/+1\", \"entered_this_turn\": false, \"minimum_counter_count\": 1, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.fixed-query-keyword-grant.v1\", \"modifier\": {\"add_abilities\": [\"Trample\"]}, \"schema_version\": 1}");
        let s24 = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &n24).expect("continuous.ability.fixed-query-keyword-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "continuous.ability.fixed-query-keyword-grant.v1", &n24).expect("dispatch"), Some(W8Bulk2946Spec::ContinuousAbilityFixedQueryKeywordGrantV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.fixed_one\", \"combat.declaration.typed_components\", \"continuous.control.fixed_resolution\", \"continuous.resolution.declaration_rules_until_end_of_turn\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.multitype_permanent\", \"damage.source.stack_current_or_lki\", \"target.permanent.characteristic_predicate\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Gruul Charm\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": \"cant_block\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}}], \"groups\": [], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-509-declare-blockers-step\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"controller\": \"$controller\", \"duration\": \"zone_object\", \"op\": \"gain_control_set\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": \"$controller\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"source\": \"$source\", \"steps\": [\"gain_control\"]}], \"groups\": [], \"mechanics\": [\"fixed-resolution-control\", \"cr-611-continuous-effects\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"effects\": [{\"amount\": 3, \"groups\": [{\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [\"flying\"], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-120-damage\"]}, \"mode_id\": \"mode_3\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-choose-one-modal-spell\", \"cr-611-continuous-effects\", \"cr-509-declare-blockers-step\", \"fixed-resolution-control\", \"cr-120-damage\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"145234d18e21c5da3ae63145838cd97cdbbf2eb194fea91564c751938f98f069\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"60d3233529185795678b3f30f556fc8f5bdad6d4d5e3efc6973ecba740e8c118\", \"source_oracle_hash\": \"f72a7c841ad06e837cfce07b4c0f05b0649202ec89465995ab31ce1a59edaed1\", \"source_rulings_hash\": \"53b64c2ceb4433b644f6527e4a203f35e80ccd3bd1dad70e5fd9f1bb853c96fa\", \"source_span\": {\"end\": 163, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-choose-one-modal-c6142cafa2aa7eda-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-choose-one-modal-c6142cafa2aa7eda-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e552cab2-cee0-4420-9419-4bada4b2f241:spell:front\", \"source_span\": {\"end\": 163, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": \"cant_block\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}}], \"groups\": [], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-509-declare-blockers-step\"]}, \"mode_2\": {\"effects\": [{\"controller\": \"$controller\", \"duration\": \"zone_object\", \"op\": \"gain_control_set\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": \"$controller\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"source\": \"$source\", \"steps\": [\"gain_control\"]}], \"groups\": [], \"mechanics\": [\"fixed-resolution-control\", \"cr-611-continuous-effects\"]}, \"mode_3\": {\"effects\": [{\"amount\": 3, \"groups\": [{\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [\"flying\"], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}], \"groups\": [], \"mechanics\": [\"cr-120-damage\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"145234d18e21c5da3ae63145838cd97cdbbf2eb194fea91564c751938f98f069\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_one\", \"combat.declaration.typed_components\", \"continuous.control.fixed_resolution\", \"continuous.resolution.declaration_rules_until_end_of_turn\", \"counter.removal.rule_generated\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.battle_defense\", \"damage.result.creature_mark\", \"damage.result.multitype_permanent\", \"damage.result.planeswalker_loyalty\", \"damage.source.stack_current_or_lki\", \"permanent.untap.effect\", \"target.permanent.characteristic_predicate\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_one\", \"combat.declaration.typed_components\", \"continuous.control.fixed_resolution\", \"continuous.resolution.declaration_rules_until_end_of_turn\", \"damage.amount.positive\", \"damage.batch.fixed_set\", \"damage.result.multitype_permanent\", \"damage.source.stack_current_or_lki\", \"target.permanent.characteristic_predicate\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s25 = parse_fixed_choose_one_modal_c6142cafa2aa7eda_v1_spec(6, &n25).expect("fixed-choose-one-modal-c6142cafa2aa7eda-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "fixed-choose-one-modal-c6142cafa2aa7eda-v1", &n25).expect("dispatch"), Some(W8Bulk2946Spec::FixedChooseOneModalC6142cafa2aa7edaV1(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"op\": \"become_monarch\", \"player\": \"$controller\"}");
        let s26 = parse_become_monarch_spec(6, &n26).expect("become_monarch");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "become_monarch", &n26).expect("dispatch"), Some(W8Bulk2946Spec::BecomeMonarch(ref d)) if d == &s26));
        let n27 = sample_payload("{\"amount\": 2, \"fixed_target_role_damage\": {\"amounts\": [1], \"maximums\": [2], \"minimums\": [0], \"schema_version\": 2}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s27 = parse_damage_fixed_set_e56056dc_spec(6, &n27).expect("damage_fixed_set__e56056dc");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "damage_fixed_set__e56056dc", &n27).expect("dispatch"), Some(W8Bulk2946Spec::DamageFixedSetE56056dc(ref d)) if d == &s27));
        let n28 = sample_payload("{\"op\": \"p2_b5_46_rokus_mastery\", \"p2_b5_46_version\": 1, \"player\": \"$controller\", \"scry_amount\": 2, \"scry_threshold\": 4}");
        let s28 = parse_p2_b5_46_rokus_mastery_spec(6, &n28).expect("p2_b5_46_rokus_mastery");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "p2_b5_46_rokus_mastery", &n28).expect("dispatch"), Some(W8Bulk2946Spec::P2B546RokusMastery(ref d)) if d == &s28));
        let n29 = sample_payload("{\"card\": \"$source.zone_object\", \"characteristics\": {\"base_power\": 10, \"base_toughness\": 10, \"card_types\": null, \"colors\": null, \"creature_subtypes\": null, \"keywords\": [], \"remove_all_abilities\": false, \"retain_creature_subtypes\": false, \"retain_types\": false, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}");
        let s29 = parse_apply_source_characteristics_until_end_of_turn_e56a9b7b_spec(6, &n29).expect("apply_source_characteristics_until_end_of_turn__e56a9b7b");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "apply_source_characteristics_until_end_of_turn__e56a9b7b", &n29).expect("dispatch"), Some(W8Bulk2946Spec::ApplySourceCharacteristicsUntilEndOfTurnE56a9b7b(ref d)) if d == &s29));
        let n30 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"untap\"}");
        let s30 = parse_untap_spec(6, &n30).expect("untap");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "untap", &n30).expect("dispatch"), Some(W8Bulk2946Spec::Untap(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"characteristics\": {\"colors\": [\"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Saproling\"}, \"controller\": \"$controller\", \"name\": \"Saproling Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s31 = parse_create_token_e579a72f_spec(6, &n31).expect("create_token__e579a72f");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "create_token__e579a72f", &n31).expect("dispatch"), Some(W8Bulk2946Spec::CreateTokenE579a72f(ref d)) if d == &s31));
        let n32 = sample_payload("{\"amount\": 6, \"fixed_target_controller_damage\": {\"controller_amount\": 2, \"schema_version\": 1, \"target_amount\": 4}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s32 = parse_damage_fixed_set_e57d90ad_spec(6, &n32).expect("damage_fixed_set__e57d90ad");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "damage_fixed_set__e57d90ad", &n32).expect("dispatch"), Some(W8Bulk2946Spec::DamageFixedSetE57d90ad(ref d)) if d == &s32));
        let n33 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"permanent.indestructible.ordinary\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Mogis, God of Slaughter \u{2014} Indestructible\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"indestructible\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f43ab3b73fbd0f0edca3bc023e11f7970427ae3adc88f71465e442a246928640\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"8ce3ca1fc4e0cdd925f9a1ab82c7047d49abe62ff84de9c3bebbf1a1a14feab5\", \"source_oracle_hash\": \"f38830d33bbcd6f8ffbd0a5ad4e2412e6e4097234858b6b4182f7cfd46145264\", \"source_rulings_hash\": \"685042769053986d0c067a2a87e77a6ba4b662f05afa9a1154f24ca5bfd2dd43\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e5912d21-e188-4b9e-8e92-a6e8196353c6:static:front:n1\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f43ab3b73fbd0f0edca3bc023e11f7970427ae3adc88f71465e442a246928640\", \"profile\": \"commander_review\", \"reachable\": [\"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\", \"damage.amount.positive\", \"damage.result.creature_mark\", \"damage.result.deathtouch\", \"permanent.destroy.effect\", \"permanent.destroy.fixed_set\", \"permanent.destroy.state_based_damage\", \"permanent.indestructible.ordinary\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"permanent.indestructible.ordinary\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s33 = parse_printed_keyword_list_v1_e5912d21_spec(6, &n33).expect("printed-keyword-list-v1__e5912d21");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "printed-keyword-list-v1__e5912d21", &n33).expect("dispatch"), Some(W8Bulk2946Spec::PrintedKeywordListV1E5912d21(ref d)) if d == &s33));
        let n34 = sample_payload("{\"count\": 2, \"op\": \"mill\", \"scope\": \"all_active_players\"}");
        let s34 = parse_mill_spec(6, &n34).expect("mill");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "mill", &n34).expect("dispatch"), Some(W8Bulk2946Spec::Mill(ref d)) if d == &s34));
        let n35 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"add_types_until_end_of_turn\", \"types\": [\"Artifact\", \"Creature\"]}");
        let s35 = parse_add_types_until_end_of_turn_spec(6, &n35).expect("add_types_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "add_types_until_end_of_turn", &n35).expect("dispatch"), Some(W8Bulk2946Spec::AddTypesUntilEndOfTurn(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": true, \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s36 = parse_search_e5b43523_spec(6, &n36).expect("search__e5b43523");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "search__e5b43523", &n36).expect("dispatch"), Some(W8Bulk2946Spec::SearchE5b43523(ref d)) if d == &s36));
        let n37 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"event_object_characteristic\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s37 = parse_life_spec(6, &n37).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "life", &n37).expect("dispatch"), Some(W8Bulk2946Spec::Life(ref d)) if d == &s37));
        let n38 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"choice.modal.fixed_one\", \"permanent.return.owner_hand\", \"resolution.effect.fixed_homogeneous_target_set\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Read the Tides\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"count\": 3, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"groups\": [], \"mechanics\": [\"cr-121-drawing-a-card\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"categories\": [\"permanent\"], \"effects\": [{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"return_permanent_targets_to_owner_hand\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\", \"fixed-homogeneous-target-set\"], \"types_any\": [\"creature\"], \"up_to\": 2, \"zones\": [\"battlefield\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-choose-one-modal-spell\", \"cr-121-drawing-a-card\", \"return-to-owner-hand\", \"cr-115-targets\", \"fixed-homogeneous-target-set\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"e1e0da3d9e6caa9550d59240286f81e96a769412d1cbf7d611c218183a2b4271\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"b7de809368665608bb307bd97c9f0ab444b8272ae75cf179775d023eb3d68b9b\", \"source_oracle_hash\": \"4a9674f6a2c0b519bf800c1b86dae84b22fa769de766640397f9803b21975ac6\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 92, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-choose-one-modal-de31057ca1bc011b-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-choose-one-modal-de31057ca1bc011b-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e5c4ed40-5069-4606-81f2-59dcfa1345bd:spell:front\", \"source_span\": {\"end\": 92, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"count\": 3, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"groups\": [], \"mechanics\": [\"cr-121-drawing-a-card\"]}, \"mode_2\": {\"categories\": [\"permanent\"], \"effects\": [{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"return_permanent_targets_to_owner_hand\"}], \"mechanics\": [\"return-to-owner-hand\", \"cr-115-targets\", \"fixed-homogeneous-target-set\"], \"types_any\": [\"creature\"], \"up_to\": 2, \"zones\": [\"battlefield\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"e1e0da3d9e6caa9550d59240286f81e96a769412d1cbf7d611c218183a2b4271\", \"profile\": \"commander_review\", \"reachable\": [\"choice.modal.fixed_one\", \"permanent.return.owner_hand\", \"resolution.effect.fixed_homogeneous_target_set\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_one\", \"permanent.return.owner_hand\", \"resolution.effect.fixed_homogeneous_target_set\", \"target.revalidate_resolution\", \"zone.draw.library_to_hand\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s38 = parse_fixed_choose_one_modal_de31057ca1bc011b_v1_spec(6, &n38).expect("fixed-choose-one-modal-de31057ca1bc011b-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "fixed-choose-one-modal-de31057ca1bc011b-v1", &n38).expect("dispatch"), Some(W8Bulk2946Spec::FixedChooseOneModalDe31057ca1bc011bV1(ref d)) if d == &s38));
        let n39 = sample_payload("{\"amount\": 2, \"op\": \"lose_life\", \"player\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}");
        let s39 = parse_lose_life_spec(6, &n39).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "lose_life", &n39).expect("dispatch"), Some(W8Bulk2946Spec::LoseLife(ref d)) if d == &s39));
        let n40 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s40 = parse_ability_static_enchant_v1_e5d896f0_spec(6, &n40).expect("ability.static.enchant.v1__e5d896f0");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "ability.static.enchant.v1__e5d896f0", &n40).expect("dispatch"), Some(W8Bulk2946Spec::AbilityStaticEnchantV1E5d896f0(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"additional_land_plays\": 3, \"op\": \"grant_cast_permission\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s41 = parse_grant_cast_permission_spec(6, &n41).expect("grant_cast_permission");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "grant_cast_permission", &n41).expect("dispatch"), Some(W8Bulk2946Spec::GrantCastPermission(ref d)) if d == &s41));
        let n42 = sample_payload("{\"condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"any\", \"schema_version\": 6, \"terms\": [{\"amount\": 1, \"counter_name\": null, \"history_query\": {\"event\": \"permanent_left\", \"excluded_types\": [\"land\"], \"reduction\": \"count\", \"relation\": \"any_player\", \"schema_version\": 1, \"types_all\": [], \"types_any\": []}, \"kind\": \"history_count_at_least\", \"schema_version\": 8}, {\"amount\": 1, \"counter_name\": null, \"history_query\": {\"event\": \"spell_warped\", \"excluded_types\": [], \"reduction\": \"count\", \"relation\": \"any_player\", \"schema_version\": 1, \"types_all\": [], \"types_any\": []}, \"kind\": \"history_count_at_least\", \"schema_version\": 8}]}, \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -10, \"toughness\": -10}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -2, \"toughness\": -2}], \"otherwise_mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 8, \"target_binding\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}");
        let s42 = parse_apply_if_public_condition_spec(6, &n42).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "apply_if_public_condition", &n42).expect("dispatch"), Some(W8Bulk2946Spec::ApplyIfPublicCondition(ref d)) if d == &s42));
        let n43 = sample_payload("{\"life_loss\": 4, \"op\": \"p2_b2_18_master_gallifrey_make_them_pay\", \"optional\": true, \"p2_b2_18_version\": 1}");
        let s43 = parse_p2_b2_18_master_gallifrey_make_them_pay_spec(6, &n43).expect("p2_b2_18_master_gallifrey_make_them_pay");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "p2_b2_18_master_gallifrey_make_them_pay", &n43).expect("dispatch"), Some(W8Bulk2946Spec::P2B218MasterGallifreyMakeThemPay(ref d)) if d == &s43));
        let n44 = sample_payload("{\"followup\": {\"instructions\": [{\"effect\": {\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Spirit\"}, \"controller\": \"$controller\", \"name\": \"Spirit Token\", \"op\": \"create_token\", \"quantity\": 1}, \"kind\": \"nonland\"}], \"schema_version\": 1}, \"op\": \"reveal_each_library_top\"}");
        let s44 = parse_reveal_each_library_top_spec(6, &n44).expect("reveal_each_library_top");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "reveal_each_library_top", &n44).expect("dispatch"), Some(W8Bulk2946Spec::RevealEachLibraryTop(ref d)) if d == &s44));
        let n45 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Shambling Ghast \u{2014} When this creature dies, choose one \u{2014}\\n\u{2022} Target creature an opponent controls gets -1/-1 until end of turn.\\n\u{2022} Create a Treasure token. (It's an artifact with \\\"{T}, Sacrifice this token: Add one mana of any color.\\\")\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -1, \"toughness\": -1}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count\": 1, \"id\": \"mode_1_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"trigger-event-normalized-zone-change\", \"fixed-nonrepeating-modal\", \"cr-611-continuous-effects\", \"cr-115-targets\", \"cr-111-tokens\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"9c41cb089ccc225e933cc20095bd3c92806377676793af790d6053416ef5b1e6\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"75f8d30ba01998e172190266814765eeb3ded20e7e19e7a38b0aca0c4291693a\", \"source_oracle_hash\": \"220fa328b152f02fec6e91601e746c0f25c08df405c9853eea299f5d1dca3446\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 213, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-nonrepeating-modal-53cca0898450f0a1-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-nonrepeating-modal-53cca0898450f0a1-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e5e6229a-3422-4afd-9a87-86daa2d31d3a:trigger:front:n1\", \"source_span\": {\"end\": 213, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -1, \"toughness\": -1}], \"groups\": [{\"categories\": [\"permanent\"], \"controller_relation\": \"opponent\", \"count\": 1, \"id\": \"mode_1_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"cr-611-continuous-effects\", \"cr-115-targets\"]}, \"mode_2\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": 1}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}}}, \"timing_permissions\": {\"event\": \"creature.dies.self\"}, \"triggers\": [{\"condition\": null, \"effect_nodes\": [], \"event\": \"creature.dies.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"9c41cb089ccc225e933cc20095bd3c92806377676793af790d6053416ef5b1e6\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"mana.activated.fixed_output\", \"state_query.permanent.public_state_predicate\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"mana.activated.fixed_output\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s45 = parse_fixed_nonrepeating_modal_53cca0898450f0a1_v1_spec(6, &n45).expect("fixed-nonrepeating-modal-53cca0898450f0a1-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_46(6, "fixed-nonrepeating-modal-53cca0898450f0a1-v1", &n45).expect("dispatch"), Some(W8Bulk2946Spec::FixedNonrepeatingModal53cca0898450f0a1V1(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"card\": \"$target.0\", \"exile_on_graveyard\": true, \"op\": \"cast_targeted_graveyard_spell\", \"owned_trigger_cast_scope\": \"instant_sorcery_mv4\", \"owner_relation\": \"you\", \"player\": \"$controller\"}");
        assert!(parse_cast_targeted_graveyard_spell_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_46(5, "cast_targeted_graveyard_spell", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_cast_targeted_graveyard_spell_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("card");
        assert!(parse_cast_targeted_graveyard_spell_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_cast_targeted_graveyard_spell_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_46(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
