//! W8_HOOKLIST:
//! Additive Wave 9A-6 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 40)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `2` or `3`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_06_bulk_2_9_40.json`).
//!
//! Covered families (45 total):
//!  1. `destroy` (`DestroySpec`) — Spark Harvest (25756e33-25e5-4976-8cce-a39fa2c4b007)
//!  2. `casting.lifecycle.fixed-public.v1` (`CastingLifecycleFixedPublicV1Spec`) — Vaultbreaker (2577860a-663a-4b56-880c-05576522e3b7)
//!  3. `resolve_stack_counter_followup` (`ResolveStackCounterFollowupSpec`) — Reject Imperfection (25781dc5-d6ea-4273-9fe3-06a8808b3718)
//!  4. `create_token__2578e8e4` (`CreateToken2578e8e4Spec`) — Hoard Hauler (2578e8e4-a93c-4904-9037-92a1529c2c67)
//!  5. `create_token__2579e9e0` (`CreateToken2579e9e0Spec`) — Angelic Sleuth (2579e9e0-b00f-4a1b-8fce-15d06bb7fe5a)
//!  6. `choose_option__2583836d` (`ChooseOption2583836dSpec`) — Stirring Bard (2583836d-7fd3-47b3-9b69-6814efe54a90)
//!  7. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Death of a Thousand Stings (25895c28-23c1-439e-858b-5cb31fdc31de)
//!  8. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Golden Egg (25977c02-e2d4-4afd-b12d-37ce4d58f453)
//!  9. `apply_source_characteristics_until_end_of_turn__259ca16d` (`ApplySourceCharacteristicsUntilEndOfTurn259ca16dSpec`) — Levitating Statue (259ca16d-7753-402b-bcd0-2425500dee99)
//! 10. `damage` (`DamageSpec`) — Runeflare Trap (259efd92-416e-42d9-b501-ac1338fd35fc)
//! 11. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) — Blizzard Brawl (25a0fe3b-59c8-496a-a8d6-fca966ca6602)
//! 12. `destroy_targets` (`DestroyTargetsSpec`) — Spiteful Blow (25a20f94-1703-4bcd-862d-f2db7014ba90)
//! 13. `place_counters` (`PlaceCountersSpec`) — Malamet Veteran (25a9c864-59c6-4230-a234-bf78bf1ef24c)
//! 14. `choose_option__25afddd2` (`ChooseOption25afddd2Spec`) — Pippin, Guard of the Citadel (25afddd2-6e48-4742-b34e-e3b5def7c0fd)
//! 15. `rule.spell.cascade.conditional-self.v1` (`RuleSpellCascadeConditionalSelfV1Spec`) — Bloodbraid Marauder (25ca4b6c-2c4a-40f1-aee8-3bd373572eb7)
//! 16. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Terra, Herald of Hope (25d40d28-1b46-4055-959a-45719040ed30)
//! 17. `create_token__25dce517` (`CreateToken25dce517Spec`) — Sedgemoor Witch (25dce517-ac0a-4577-89ed-04296c7c4069)
//! 18. `exile_creatures_then_power_tokens` (`ExileCreaturesThenPowerTokensSpec`) — Oversimplify (25e1d5fe-c2d8-4a11-ad54-bf1626f9ab45)
//! 19. `life` (`LifeSpec`) — Severed Strands (25f0527c-1340-4218-970f-9e4f84ef96e8)
//! 20. `choose_creature_type__25fc3bc2` (`ChooseCreatureType25fc3bc2Spec`) — Patriarch's Bidding (25fc3bc2-d852-4f52-9adb-c7e35c06f3af)
//! 21. `casting.conspire.fixed-tap.v1` (`CastingConspireFixedTapV1Spec`) — Gleeful Sabotage (25fe48be-95c4-4011-8c60-4628fb5ecfcb)
//! 22. `ability.static.all-nonbasic-land-types-definition.v1` (`AbilityStaticAllNonbasicLandTypesDefinitionV1Spec`) — Planar Nexus (26005003-afcb-4c32-a760-be950246ff0f)
//! 23. `life.gain.prohibition.v1` (`LifeGainProhibitionV1Spec`) — Leyline of Punishment (2608df54-dfbe-417d-aef5-49afbdfb03da)
//! 24. `recycle_graveyards_into_libraries` (`RecycleGraveyardsIntoLibrariesSpec`) — Cranial Archive (260f95c5-4058-4627-981f-98b9eafc2265)
//! 25. `ability.activated.mana.fixed-result.v2` (`AbilityActivatedManaFixedResultV2Spec`) — Hickory Woodlot (26259c65-8f4e-42a6-b8a7-f65c36d35c4d)
//! 26. `choose_cards_apnap` (`ChooseCardsApnapSpec`) — Burning Sands (262dd956-d90d-4782-91b6-6d183ec08b6c)
//! 27. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) — Lurking Green Dragon (262e1cf6-61c8-444d-a71b-050eebcaf932)
//! 28. `copy_stack_item` (`CopyStackItemSpec`) — Fire Lord Azula (2631130e-63e2-43a3-914a-648e76722203)
//! 29. `permission.cast.classic-flash-cleanup.v1` (`PermissionCastClassicFlashCleanupV1Spec`) — Spider Climb (2636aafa-83f9-4b72-b729-04e1c3aa0eec)
//! 30. `printed-keyword-list-v1` (`PrintedKeywordListV1Spec`) — Spider-Gwen, Free Spirit (2648559d-1d96-47d2-a769-cfa2cbca2be5)
//! 31. `create_token__26486a42` (`CreateToken26486a42Spec`) — Molten Echoes (26486a42-4dc6-472b-9a9b-3c3ca78cc3b5)
//! 32. `choose_own_graveyard_return` (`ChooseOwnGraveyardReturnSpec`) — Desecrator Hag (264e60a3-3191-497d-ab06-1411e668b4aa)
//! 33. `create_token__26516566` (`CreateToken26516566Spec`) — Spoils of Blood (26516566-c837-428d-bc81-582c74da2c28)
//! 34. `choose_damage_source` (`ChooseDamageSourceSpec`) — Pentagram of the Ages (265204a9-0ce2-4a0a-a9ea-8537cd94b079)
//! 35. `self_zone_move` (`SelfZoneMoveSpec`) — Blood Speaker (2659c0ea-9ae0-4be3-b9f7-5a38230815ad)
//! 36. `shuffle_into_library` (`ShuffleIntoLibrarySpec`) — Stay Hidden, Stay Silent (266561cc-d014-48cc-ba5d-fa72f3a91736)
//! 37. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Might of the Old Ways (266d3f06-c982-4427-b421-7520e5da5c2e)
//! 38. `choose_other_creature_sacrifice_reveal_lesser` (`ChooseOtherCreatureSacrificeRevealLesserSpec`) — Kethek, Crucible Goliath (26747bdc-6bd4-4218-ae83-bd46c7668880)
//! 39. `continuous.characteristics.fixed-public-state.v1` (`ContinuousCharacteristicsFixedPublicStateV1Spec`) — War Historian (2676d0c3-0a24-4e93-ae80-8f3fe03da483)
//! 40. `discard_random_cards` (`DiscardRandomCardsSpec`) — Mind Shatter (26809033-a823-4251-887e-0410a545f993)
//! 41. `prevention.damage.all.v1` (`PreventionDamageAllV1Spec`) — Champion Lancer (2681bfb5-127b-4046-85ac-72be584999cb)
//! 42. `grant_keyword_until_end_of_turn` (`GrantKeywordUntilEndOfTurnSpec`) — How to Start a Riot (268d0056-0d3e-438a-ab17-625a6f5ec68a)
//! 43. `choose_creature_type__268f423e` (`ChooseCreatureType268f423eSpec`) — Mistform Seaswift (268f423e-b368-4561-ae24-db0f7ca775f4)
//! 44. `apply_source_characteristics_until_end_of_turn__26957a44` (`ApplySourceCharacteristicsUntilEndOfTurn26957a44Spec`) — Ghost Hounds (26957a44-6155-4688-a850-a3b49b011a9f)
//! 45. `choose_option__269a02ca` (`ChooseOption269a02caSpec`) — Goliath Paladin (269a02ca-1425-4b32-81f3-440e1caadb17)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_40;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_40_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_40::dispatch_w8_bulk_2_9_40`
//!      (or directly to `super::w8_bulk_2_9_40::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_40_SCHEMA_VERSION: u16 = 6;

const K01_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K02_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "lifecycle", "requires_complete_card_program", "schema_version"];
const K03_RESOLVE_STACK_COUNTER_FOLLOWUP_EXACT_KEYS: &[&str] = &["op", "result", "schema_version", "stack"];
const K04_CREATE_TOKEN_2578E8E4_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K05_CREATE_TOKEN_2579E9E0_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K06_CHOOSE_OPTION_2583836D_EXACT_KEYS: &[&str] = &["op", "player", "take_initiative"];
const K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K08_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_259CA16D_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K10_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K11_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "condition_target", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version", "target_binding"];
const K12_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "target_roles"];
const K13_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K14_CHOOSE_OPTION_25AFDDD2_EXACT_KEYS: &[&str] = &["chosen_card_type_target_protection_version", "op", "options", "player", "prompt", "then_by_choice"];
const K15_RULE_SPELL_CASCADE_CONDITIONAL_SELF_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version", "source_condition"];
const K16_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "op", "payment", "player", "reflexive_program", "schema_version"];
const K17_CREATE_TOKEN_25DCE517_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K18_EXILE_CREATURES_THEN_POWER_TOKENS_EXACT_KEYS: &[&str] = &["controller", "op", "schema_version", "source", "token", "token_mechanics"];
const K19_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K20_CHOOSE_CREATURE_TYPE_25FC3BC2_EXACT_KEYS: &[&str] = &["apnap_creature_type_return", "op"];
const K21_CASTING_CONSPIRE_FIXED_TAP_V1_EXACT_KEYS: &[&str] = &["conspire", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const K22_ABILITY_STATIC_ALL_NONBASIC_LAND_TYPES_DEFINITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K23_LIFE_GAIN_PROHIBITION_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "schema_version"];
const K24_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS: &[&str] = &["op", "player", "recycling"];
const K25_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K26_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K27_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K28_COPY_STACK_ITEM_EXACT_KEYS: &[&str] = &["copy_source", "op", "stack"];
const K29_PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K30_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K31_CREATE_TOKEN_26486A42_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K32_CHOOSE_OWN_GRAVEYARD_RETURN_EXACT_KEYS: &[&str] = &["op", "player", "selection"];
const K33_CREATE_TOKEN_26516566_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K34_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K35_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped", "triggered_graveyard_hand_version"];
const K36_SHUFFLE_INTO_LIBRARY_EXACT_KEYS: &[&str] = &["card", "op"];
const K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K38_CHOOSE_OTHER_CREATURE_SACRIFICE_REVEAL_LESSER_EXACT_KEYS: &[&str] = &["op", "player", "schema_version"];
const K39_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K40_DISCARD_RANDOM_CARDS_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players"];
const K41_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const K42_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "keyword", "op"];
const K43_CHOOSE_CREATURE_TYPE_268F423E_EXACT_KEYS: &[&str] = &["card", "excluded", "op", "schema_version"];
const K44_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_26957A44_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K45_CHOOSE_OPTION_269A02CA_EXACT_KEYS: &[&str] = &["op", "player", "take_initiative"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingLifecycleFixedPublicV1SpecLifecycleManaCost {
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
pub struct CastingLifecycleFixedPublicV1SpecLifecycle {
    pub ability_id: String,
    pub cost_text: String,
    pub kind: String,
    pub line_index: i64,
    pub mana_cost: CastingLifecycleFixedPublicV1SpecLifecycleManaCost,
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
pub struct ResolveStackCounterFollowupSpec {
    pub op: String,
    pub result: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2578e8e4SpecCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2578e8e4SpecQuantity {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2578e8e4Spec {
    pub characteristics: CreateToken2578e8e4SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: CreateToken2578e8e4SpecQuantity,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2579e9e0SpecCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2579e9e0Spec {
    pub characteristics: CreateToken2579e9e0SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption2583836dSpecTakeInitiative {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption2583836dSpec {
    pub op: String,
    pub player: String,
    pub take_initiative: ChooseOption2583836dSpecTakeInitiative,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_hand_version: i64,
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityManaCost {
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
pub struct ApplySourceCharacteristicsUntilEndOfTurn259ca16dSpec {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: i64,
    pub set_card_types: Vec<String>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Vec<String>,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecAmount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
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
pub struct ApplyIfPublicConditionSpecConditionConditionQuantityQuery {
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
    pub supertypes_all: Vec<String>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionConditionQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ApplyIfPublicConditionSpecConditionConditionQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: ApplyIfPublicConditionSpecConditionConditionQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub condition: ApplyIfPublicConditionSpecConditionCondition,
    pub kind: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecTargetBinding {
    pub categories: Vec<String>,
    pub controller_relation: String,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: ApplyIfPublicConditionSpecCondition,
    pub condition_target: String,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<Value>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
    pub target_binding: ApplyIfPublicConditionSpecTargetBinding,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub target_roles: bool,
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
pub struct ChooseOption25afddd2SpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceArtifactItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceBattleItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceConspiracyItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceCreatureItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceDungeonItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceEnchantmentItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceInstantItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceKindredItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceLandItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoicePhenomenonItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoicePlaneItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoicePlaneswalkerItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceSchemeItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceSorceryItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoiceVanguardItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2SpecThenByChoice {
    pub artifact: Vec<ChooseOption25afddd2SpecThenByChoiceArtifactItem>,
    pub battle: Vec<ChooseOption25afddd2SpecThenByChoiceBattleItem>,
    pub conspiracy: Vec<ChooseOption25afddd2SpecThenByChoiceConspiracyItem>,
    pub creature: Vec<ChooseOption25afddd2SpecThenByChoiceCreatureItem>,
    pub dungeon: Vec<ChooseOption25afddd2SpecThenByChoiceDungeonItem>,
    pub enchantment: Vec<ChooseOption25afddd2SpecThenByChoiceEnchantmentItem>,
    pub instant: Vec<ChooseOption25afddd2SpecThenByChoiceInstantItem>,
    pub kindred: Vec<ChooseOption25afddd2SpecThenByChoiceKindredItem>,
    pub land: Vec<ChooseOption25afddd2SpecThenByChoiceLandItem>,
    pub phenomenon: Vec<ChooseOption25afddd2SpecThenByChoicePhenomenonItem>,
    pub plane: Vec<ChooseOption25afddd2SpecThenByChoicePlaneItem>,
    pub planeswalker: Vec<ChooseOption25afddd2SpecThenByChoicePlaneswalkerItem>,
    pub scheme: Vec<ChooseOption25afddd2SpecThenByChoiceSchemeItem>,
    pub sorcery: Vec<ChooseOption25afddd2SpecThenByChoiceSorceryItem>,
    pub vanguard: Vec<ChooseOption25afddd2SpecThenByChoiceVanguardItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption25afddd2Spec {
    pub chosen_card_type_target_protection_version: i64,
    pub op: String,
    pub options: Vec<ChooseOption25afddd2SpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOption25afddd2SpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellCascadeConditionalSelfV1SpecSourceCondition {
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
pub struct RuleSpellCascadeConditionalSelfV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub source_condition: RuleSpellCascadeConditionalSelfV1SpecSourceCondition,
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
pub struct OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgramTargetSchemaNumericCharacteristic {
    pub characteristic: String,
    pub comparison: String,
    pub value: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub numeric_characteristic: OfferOptionalManaPaymentSpecReflexiveProgramTargetSchemaNumericCharacteristic,
    pub owner_relation: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecReflexiveProgram {
    pub effects: Vec<OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub cost: OfferOptionalManaPaymentSpecCost,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub reflexive_program: OfferOptionalManaPaymentSpecReflexiveProgram,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken25dce517SpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken25dce517SpecCharacteristics {
    pub ability_fragments: Vec<CreateToken25dce517SpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken25dce517Spec {
    pub characteristics: CreateToken25dce517SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileCreaturesThenPowerTokensSpecTokenCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileCreaturesThenPowerTokensSpecToken {
    pub characteristics: ExileCreaturesThenPowerTokensSpecTokenCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileCreaturesThenPowerTokensSpec {
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: ExileCreaturesThenPowerTokensSpecToken,
    pub token_mechanics: Vec<String>,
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
pub struct ChooseCreatureType25fc3bc2Spec {
    pub apnap_creature_type_return: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingConspireFixedTapV1SpecConspire {
    pub instance_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingConspireFixedTapV1Spec {
    pub conspire: CastingConspireFixedTapV1SpecConspire,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllNonbasicLandTypesDefinitionV1SpecFragmentValue {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllNonbasicLandTypesDefinitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticAllNonbasicLandTypesDefinitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAllNonbasicLandTypesDefinitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticAllNonbasicLandTypesDefinitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainProhibitionV1SpecCondition {
    pub affected_player_relation: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainProhibitionV1Spec {
    pub condition: LifeGainProhibitionV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpecRecycling {
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: RecycleGraveyardsIntoLibrariesSpecRecycling,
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
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueConditionPredicatesAnyItem {
    pub additional_stats: Value,
    pub colors_any: Value,
    pub colors_none: Value,
    pub enchanted: Option<Value>,
    pub goaded: Option<Value>,
    pub has_any_counter: Option<Value>,
    pub keywords_any: Value,
    pub keywords_none: Value,
    pub stat: Option<Value>,
    pub subtypes_any: Value,
    pub subtypes_none: Value,
    pub supertypes_any: Value,
    pub supertypes_none: Value,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_any: Value,
    pub types_none: Value,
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
pub struct CopyStackItemSpec {
    pub copy_source: String,
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastClassicFlashCleanupV1SpecPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastClassicFlashCleanupV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: PermissionCastClassicFlashCleanupV1SpecPermission,
    pub schema_version: i64,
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
pub struct CreateToken26486a42SpecCopySpecException {
    pub add_ability_fragments: Vec<Value>,
    pub add_card_types: Vec<Value>,
    pub add_keywords: Vec<Value>,
    pub add_subtypes: Vec<Value>,
    pub colors: Option<Value>,
    pub creature_subtypes: Option<Value>,
    pub power: Option<Value>,
    pub remove_legendary: bool,
    pub schema_version: i64,
    pub toughness: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26486a42SpecCopySpec {
    pub cleanup: String,
    pub exception: CreateToken26486a42SpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26486a42Spec {
    pub controller: String,
    pub copy_spec: CreateToken26486a42SpecCopySpec,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOwnGraveyardReturnSpecSelection {
    pub schema_version: i64,
    pub types_any: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOwnGraveyardReturnSpec {
    pub op: String,
    pub player: String,
    pub selection: ChooseOwnGraveyardReturnSpecSelection,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26516566SpecCharacteristicsPower {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: String,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26516566SpecCharacteristicsToughness {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub history_fact: String,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26516566SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: CreateToken26516566SpecCharacteristicsPower,
    pub toughness: CreateToken26516566SpecCharacteristicsToughness,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken26516566Spec {
    pub characteristics: CreateToken26516566SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpecShield {
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpecSourcePredicate {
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
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub shield: ChooseDamageSourceSpecShield,
    pub source_predicate: ChooseDamageSourceSpecSourcePredicate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_hand_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpec {
    pub card: ShuffleIntoLibrarySpecCard,
    pub op: String,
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
pub struct ChooseOtherCreatureSacrificeRevealLesserSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1SpecSourceCondition {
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
pub struct DiscardRandomCardsSpecCount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardRandomCardsSpec {
    pub actor: String,
    pub count: DiscardRandomCardsSpecCount,
    pub op: String,
    pub players: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1SpecConditionScopesItem {
    pub damage_kind: String,
    pub scope: Value,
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
pub struct GrantKeywordUntilEndOfTurnSpec {
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureType268f423eSpec {
    pub card: String,
    pub excluded: Option<Value>,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn26957a44Spec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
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
pub struct ChooseOption269a02caSpecTakeInitiative {
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOption269a02caSpec {
    pub op: String,
    pub player: String,
    pub take_initiative: ChooseOption269a02caSpecTakeInitiative,
}

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers
// ---------------------------------------------------------------------------

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::destroy: invalid spec: {err}"))
    })
}

pub fn parse_casting_lifecycle_fixed_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingLifecycleFixedPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_CASTING_LIFECYCLE_FIXED_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: missing string handler_id"))?;
    if tag_value != "casting.lifecycle.fixed-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: expected handler_id casting.lifecycle.fixed-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingLifecycleFixedPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::casting.lifecycle.fixed-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_resolve_stack_counter_followup_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::resolve_stack_counter_followup: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::resolve_stack_counter_followup: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_RESOLVE_STACK_COUNTER_FOLLOWUP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::resolve_stack_counter_followup: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_RESOLVE_STACK_COUNTER_FOLLOWUP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::resolve_stack_counter_followup: missing string op"))?;
    if tag_value != "resolve_stack_counter_followup" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::resolve_stack_counter_followup: expected op resolve_stack_counter_followup, got {tag_value}"
        )));
    }
    serde_json::from_value::<ResolveStackCounterFollowupSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::resolve_stack_counter_followup: invalid spec: {err}"))
    })
}

pub fn parse_create_token_2578e8e4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken2578e8e4Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2578e8e4: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::create_token__2578e8e4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_CREATE_TOKEN_2578E8E4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2578e8e4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_CREATE_TOKEN_2578E8E4_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::create_token__2578e8e4: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2578e8e4: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken2578e8e4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::create_token__2578e8e4: invalid spec: {err}"))
    })
}

pub fn parse_create_token_2579e9e0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken2579e9e0Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2579e9e0: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::create_token__2579e9e0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_CREATE_TOKEN_2579E9E0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2579e9e0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_CREATE_TOKEN_2579E9E0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::create_token__2579e9e0: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__2579e9e0: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken2579e9e0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::create_token__2579e9e0: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_2583836d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOption2583836dSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__2583836d: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_option__2583836d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_CHOOSE_OPTION_2583836D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__2583836d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_CHOOSE_OPTION_2583836D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_option__2583836d: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__2583836d: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOption2583836dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_option__2583836d: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_259ca16d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn259ca16dSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_259CA16D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_259CA16D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn259ca16dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__259ca16d: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::damage: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::damage: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::apply_if_public_condition: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_if_public_condition: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy_targets: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::destroy_targets: missing string op"))?;
    if tag_value != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::destroy_targets: expected op destroy_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_25afddd2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOption25afddd2Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__25afddd2: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_option__25afddd2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_CHOOSE_OPTION_25AFDDD2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__25afddd2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_CHOOSE_OPTION_25AFDDD2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_option__25afddd2: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__25afddd2: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOption25afddd2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_option__25afddd2: invalid spec: {err}"))
    })
}

pub fn parse_rule_spell_cascade_conditional_self_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RuleSpellCascadeConditionalSelfV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_RULE_SPELL_CASCADE_CONDITIONAL_SELF_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_RULE_SPELL_CASCADE_CONDITIONAL_SELF_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: missing string handler_id"))?;
    if tag_value != "rule.spell.cascade.conditional-self.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: expected handler_id rule.spell.cascade.conditional-self.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<RuleSpellCascadeConditionalSelfV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::rule.spell.cascade.conditional-self.v1: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_create_token_25dce517_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken25dce517Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__25dce517: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::create_token__25dce517: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CREATE_TOKEN_25DCE517_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__25dce517: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CREATE_TOKEN_25DCE517_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::create_token__25dce517: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__25dce517: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken25dce517Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::create_token__25dce517: invalid spec: {err}"))
    })
}

pub fn parse_exile_creatures_then_power_tokens_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileCreaturesThenPowerTokensSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::exile_creatures_then_power_tokens: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::exile_creatures_then_power_tokens: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_EXILE_CREATURES_THEN_POWER_TOKENS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::exile_creatures_then_power_tokens: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_EXILE_CREATURES_THEN_POWER_TOKENS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::exile_creatures_then_power_tokens: missing string op"))?;
    if tag_value != "exile_creatures_then_power_tokens" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::exile_creatures_then_power_tokens: expected op exile_creatures_then_power_tokens, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExileCreaturesThenPowerTokensSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::exile_creatures_then_power_tokens: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::life: invalid spec: {err}"))
    })
}

pub fn parse_choose_creature_type_25fc3bc2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureType25fc3bc2Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__25fc3bc2: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_creature_type__25fc3bc2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_CHOOSE_CREATURE_TYPE_25FC3BC2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__25fc3bc2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_CHOOSE_CREATURE_TYPE_25FC3BC2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_creature_type__25fc3bc2: missing string op"))?;
    if tag_value != "choose_creature_type" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__25fc3bc2: expected op choose_creature_type, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCreatureType25fc3bc2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_creature_type__25fc3bc2: invalid spec: {err}"))
    })
}

pub fn parse_casting_conspire_fixed_tap_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastingConspireFixedTapV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_CASTING_CONSPIRE_FIXED_TAP_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_CASTING_CONSPIRE_FIXED_TAP_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: missing string handler_id"))?;
    if tag_value != "casting.conspire.fixed-tap.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: expected handler_id casting.conspire.fixed-tap.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastingConspireFixedTapV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::casting.conspire.fixed-tap.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_all_nonbasic_land_types_definition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticAllNonbasicLandTypesDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_ABILITY_STATIC_ALL_NONBASIC_LAND_TYPES_DEFINITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_ABILITY_STATIC_ALL_NONBASIC_LAND_TYPES_DEFINITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: missing string handler_id"))?;
    if tag_value != "ability.static.all-nonbasic-land-types-definition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: expected handler_id ability.static.all-nonbasic-land-types-definition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticAllNonbasicLandTypesDefinitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::ability.static.all-nonbasic-land-types-definition.v1: invalid spec: {err}"))
    })
}

pub fn parse_life_gain_prohibition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeGainProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life.gain.prohibition.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::life.gain.prohibition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_LIFE_GAIN_PROHIBITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life.gain.prohibition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_LIFE_GAIN_PROHIBITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::life.gain.prohibition.v1: missing string handler_id"))?;
    if tag_value != "life.gain.prohibition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::life.gain.prohibition.v1: expected handler_id life.gain.prohibition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeGainProhibitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::life.gain.prohibition.v1: invalid spec: {err}"))
    })
}

pub fn parse_recycle_graveyards_into_libraries_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RecycleGraveyardsIntoLibrariesSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::recycle_graveyards_into_libraries: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::recycle_graveyards_into_libraries: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::recycle_graveyards_into_libraries: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::recycle_graveyards_into_libraries: missing string op"))?;
    if tag_value != "recycle_graveyards_into_libraries" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::recycle_graveyards_into_libraries: expected op recycle_graveyards_into_libraries, got {tag_value}"
        )));
    }
    serde_json::from_value::<RecycleGraveyardsIntoLibrariesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::recycle_graveyards_into_libraries: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_result_v2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedResultV2Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_ABILITY_ACTIVATED_MANA_FIXED_RESULT_V2_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-result.v2" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: expected handler_id ability.activated.mana.fixed-result.v2, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedResultV2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::ability.activated.mana.fixed-result.v2: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_cards_apnap: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_cards_apnap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_cards_apnap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_CHOOSE_CARDS_APNAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_cards_apnap: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_cards_apnap: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_cards_apnap: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.declaration-restriction.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::ability.static.declaration-restriction.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.declaration-restriction.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::ability.static.declaration-restriction.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::ability.static.declaration-restriction.v1: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::ability.static.declaration-restriction.v1: invalid spec: {err}"))
    })
}

pub fn parse_copy_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopyStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::copy_stack_item: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::copy_stack_item: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_COPY_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::copy_stack_item: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_COPY_STACK_ITEM_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::copy_stack_item: missing string op"))?;
    if tag_value != "copy_stack_item" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::copy_stack_item: expected op copy_stack_item, got {tag_value}"
        )));
    }
    serde_json::from_value::<CopyStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::copy_stack_item: invalid spec: {err}"))
    })
}

pub fn parse_permission_cast_classic_flash_cleanup_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PermissionCastClassicFlashCleanupV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: missing string handler_id"))?;
    if tag_value != "permission.cast.classic-flash-cleanup.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: expected handler_id permission.cast.classic-flash-cleanup.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PermissionCastClassicFlashCleanupV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::permission.cast.classic-flash-cleanup.v1: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::printed-keyword-list-v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::printed-keyword-list-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::printed-keyword-list-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_PRINTED_KEYWORD_LIST_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::printed-keyword-list-v1: missing string ability_id"))?;
    if tag_value != "static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::printed-keyword-list-v1: expected ability_id static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::printed-keyword-list-v1: invalid spec: {err}"))
    })
}

pub fn parse_create_token_26486a42_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken26486a42Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26486a42: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::create_token__26486a42: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_CREATE_TOKEN_26486A42_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26486a42: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_CREATE_TOKEN_26486A42_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::create_token__26486a42: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26486a42: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken26486a42Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::create_token__26486a42: invalid spec: {err}"))
    })
}

pub fn parse_choose_own_graveyard_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOwnGraveyardReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_own_graveyard_return: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_own_graveyard_return: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_CHOOSE_OWN_GRAVEYARD_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_own_graveyard_return: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_CHOOSE_OWN_GRAVEYARD_RETURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_own_graveyard_return: missing string op"))?;
    if tag_value != "choose_own_graveyard_return" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_own_graveyard_return: expected op choose_own_graveyard_return, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOwnGraveyardReturnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_own_graveyard_return: invalid spec: {err}"))
    })
}

pub fn parse_create_token_26516566_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken26516566Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26516566: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::create_token__26516566: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_CREATE_TOKEN_26516566_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26516566: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_CREATE_TOKEN_26516566_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::create_token__26516566: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::create_token__26516566: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken26516566Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::create_token__26516566: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_damage_source: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_damage_source: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_damage_source: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_damage_source: missing string op"))?;
    if tag_value != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_damage_source: expected op choose_damage_source, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_damage_source: invalid spec: {err}"))
    })
}

pub fn parse_self_zone_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::self_zone_move: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::self_zone_move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::self_zone_move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_SELF_ZONE_MOVE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::self_zone_move: missing string op"))?;
    if tag_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::self_zone_move: expected op self_zone_move, got {tag_value}"
        )));
    }
    serde_json::from_value::<SelfZoneMoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::self_zone_move: invalid spec: {err}"))
    })
}

pub fn parse_shuffle_into_library_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ShuffleIntoLibrarySpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::shuffle_into_library: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::shuffle_into_library: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_SHUFFLE_INTO_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::shuffle_into_library: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_SHUFFLE_INTO_LIBRARY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::shuffle_into_library: missing string op"))?;
    if tag_value != "shuffle_into_library" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::shuffle_into_library: expected op shuffle_into_library, got {tag_value}"
        )));
    }
    serde_json::from_value::<ShuffleIntoLibrarySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::shuffle_into_library: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_choose_other_creature_sacrifice_reveal_lesser_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOtherCreatureSacrificeRevealLesserSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_CHOOSE_OTHER_CREATURE_SACRIFICE_REVEAL_LESSER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_CHOOSE_OTHER_CREATURE_SACRIFICE_REVEAL_LESSER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: missing string op"))?;
    if tag_value != "choose_other_creature_sacrifice_reveal_lesser" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: expected op choose_other_creature_sacrifice_reveal_lesser, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOtherCreatureSacrificeRevealLesserSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_other_creature_sacrifice_reveal_lesser: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::continuous.characteristics.fixed-public-state.v1: invalid spec: {err}"))
    })
}

pub fn parse_discard_random_cards_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardRandomCardsSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::discard_random_cards: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::discard_random_cards: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_DISCARD_RANDOM_CARDS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::discard_random_cards: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_DISCARD_RANDOM_CARDS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::discard_random_cards: missing string op"))?;
    if tag_value != "discard_random_cards" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::discard_random_cards: expected op discard_random_cards, got {tag_value}"
        )));
    }
    serde_json::from_value::<DiscardRandomCardsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::discard_random_cards: invalid spec: {err}"))
    })
}

pub fn parse_prevention_damage_all_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PreventionDamageAllV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::prevention.damage.all.v1: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::prevention.damage.all.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::prevention.damage.all.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_PREVENTION_DAMAGE_ALL_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::prevention.damage.all.v1: missing string handler_id"))?;
    if tag_value != "prevention.damage.all.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::prevention.damage.all.v1: expected handler_id prevention.damage.all.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PreventionDamageAllV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::prevention.damage.all.v1: invalid spec: {err}"))
    })
}

pub fn parse_grant_keyword_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantKeywordUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::grant_keyword_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::grant_keyword_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::grant_keyword_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::grant_keyword_until_end_of_turn: missing string op"))?;
    if tag_value != "grant_keyword_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::grant_keyword_until_end_of_turn: expected op grant_keyword_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantKeywordUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::grant_keyword_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_choose_creature_type_268f423e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCreatureType268f423eSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__268f423e: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_creature_type__268f423e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_CHOOSE_CREATURE_TYPE_268F423E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__268f423e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_CHOOSE_CREATURE_TYPE_268F423E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_creature_type__268f423e: missing string op"))?;
    if tag_value != "choose_creature_type" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_creature_type__268f423e: expected op choose_creature_type, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCreatureType268f423eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_creature_type__268f423e: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_26957a44_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn26957a44Spec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_26957A44_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_26957A44_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn26957a44Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::apply_source_characteristics_until_end_of_turn__26957a44: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_269a02ca_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOption269a02caSpec> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__269a02ca: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_40::choose_option__269a02ca: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_CHOOSE_OPTION_269A02CA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__269a02ca: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_CHOOSE_OPTION_269A02CA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_40::choose_option__269a02ca: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::choose_option__269a02ca: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOption269a02caSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_40::choose_option__269a02ca: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2940Spec {
    Destroy(DestroySpec),
    CastingLifecycleFixedPublicV1(CastingLifecycleFixedPublicV1Spec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    CreateToken2578e8e4(CreateToken2578e8e4Spec),
    CreateToken2579e9e0(CreateToken2579e9e0Spec),
    ChooseOption2583836d(ChooseOption2583836dSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn259ca16d(ApplySourceCharacteristicsUntilEndOfTurn259ca16dSpec),
    Damage(DamageSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    DestroyTargets(DestroyTargetsSpec),
    PlaceCounters(PlaceCountersSpec),
    ChooseOption25afddd2(ChooseOption25afddd2Spec),
    RuleSpellCascadeConditionalSelfV1(RuleSpellCascadeConditionalSelfV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    CreateToken25dce517(CreateToken25dce517Spec),
    ExileCreaturesThenPowerTokens(ExileCreaturesThenPowerTokensSpec),
    Life(LifeSpec),
    ChooseCreatureType25fc3bc2(ChooseCreatureType25fc3bc2Spec),
    CastingConspireFixedTapV1(CastingConspireFixedTapV1Spec),
    AbilityStaticAllNonbasicLandTypesDefinitionV1(AbilityStaticAllNonbasicLandTypesDefinitionV1Spec),
    LifeGainProhibitionV1(LifeGainProhibitionV1Spec),
    RecycleGraveyardsIntoLibraries(RecycleGraveyardsIntoLibrariesSpec),
    AbilityActivatedManaFixedResultV2(AbilityActivatedManaFixedResultV2Spec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    CopyStackItem(CopyStackItemSpec),
    PermissionCastClassicFlashCleanupV1(PermissionCastClassicFlashCleanupV1Spec),
    PrintedKeywordListV1(PrintedKeywordListV1Spec),
    CreateToken26486a42(CreateToken26486a42Spec),
    ChooseOwnGraveyardReturn(ChooseOwnGraveyardReturnSpec),
    CreateToken26516566(CreateToken26516566Spec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    SelfZoneMove(SelfZoneMoveSpec),
    ShuffleIntoLibrary(ShuffleIntoLibrarySpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ChooseOtherCreatureSacrificeRevealLesser(ChooseOtherCreatureSacrificeRevealLesserSpec),
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    DiscardRandomCards(DiscardRandomCardsSpec),
    PreventionDamageAllV1(PreventionDamageAllV1Spec),
    GrantKeywordUntilEndOfTurn(GrantKeywordUntilEndOfTurnSpec),
    ChooseCreatureType268f423e(ChooseCreatureType268f423eSpec),
    ApplySourceCharacteristicsUntilEndOfTurn26957a44(ApplySourceCharacteristicsUntilEndOfTurn26957a44Spec),
    ChooseOption269a02ca(ChooseOption269a02caSpec),
}

pub fn dispatch_w8_bulk_2_9_40(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2940Spec>> {
    if schema_version < MIN_W8_BULK_2_9_40_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_40::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_40_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "destroy" => W8Bulk2940Spec::Destroy(parse_destroy_spec(schema_version, node)?),
        "casting.lifecycle.fixed-public.v1" => W8Bulk2940Spec::CastingLifecycleFixedPublicV1(parse_casting_lifecycle_fixed_public_v1_spec(schema_version, node)?),
        "resolve_stack_counter_followup" => W8Bulk2940Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, node)?),
        "create_token__2578e8e4" => W8Bulk2940Spec::CreateToken2578e8e4(parse_create_token_2578e8e4_spec(schema_version, node)?),
        "create_token__2579e9e0" => W8Bulk2940Spec::CreateToken2579e9e0(parse_create_token_2579e9e0_spec(schema_version, node)?),
        "choose_option__2583836d" => W8Bulk2940Spec::ChooseOption2583836d(parse_choose_option_2583836d_spec(schema_version, node)?),
        "offer_optional_effect" => W8Bulk2940Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2940Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__259ca16d" => W8Bulk2940Spec::ApplySourceCharacteristicsUntilEndOfTurn259ca16d(parse_apply_source_characteristics_until_end_of_turn_259ca16d_spec(schema_version, node)?),
        "damage" => W8Bulk2940Spec::Damage(parse_damage_spec(schema_version, node)?),
        "apply_if_public_condition" => W8Bulk2940Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?),
        "destroy_targets" => W8Bulk2940Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?),
        "place_counters" => W8Bulk2940Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?),
        "choose_option__25afddd2" => W8Bulk2940Spec::ChooseOption25afddd2(parse_choose_option_25afddd2_spec(schema_version, node)?),
        "rule.spell.cascade.conditional-self.v1" => W8Bulk2940Spec::RuleSpellCascadeConditionalSelfV1(parse_rule_spell_cascade_conditional_self_v1_spec(schema_version, node)?),
        "offer_optional_mana_payment" => W8Bulk2940Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?),
        "create_token__25dce517" => W8Bulk2940Spec::CreateToken25dce517(parse_create_token_25dce517_spec(schema_version, node)?),
        "exile_creatures_then_power_tokens" => W8Bulk2940Spec::ExileCreaturesThenPowerTokens(parse_exile_creatures_then_power_tokens_spec(schema_version, node)?),
        "life" => W8Bulk2940Spec::Life(parse_life_spec(schema_version, node)?),
        "choose_creature_type__25fc3bc2" => W8Bulk2940Spec::ChooseCreatureType25fc3bc2(parse_choose_creature_type_25fc3bc2_spec(schema_version, node)?),
        "casting.conspire.fixed-tap.v1" => W8Bulk2940Spec::CastingConspireFixedTapV1(parse_casting_conspire_fixed_tap_v1_spec(schema_version, node)?),
        "ability.static.all-nonbasic-land-types-definition.v1" => W8Bulk2940Spec::AbilityStaticAllNonbasicLandTypesDefinitionV1(parse_ability_static_all_nonbasic_land_types_definition_v1_spec(schema_version, node)?),
        "life.gain.prohibition.v1" => W8Bulk2940Spec::LifeGainProhibitionV1(parse_life_gain_prohibition_v1_spec(schema_version, node)?),
        "recycle_graveyards_into_libraries" => W8Bulk2940Spec::RecycleGraveyardsIntoLibraries(parse_recycle_graveyards_into_libraries_spec(schema_version, node)?),
        "ability.activated.mana.fixed-result.v2" => W8Bulk2940Spec::AbilityActivatedManaFixedResultV2(parse_ability_activated_mana_fixed_result_v2_spec(schema_version, node)?),
        "choose_cards_apnap" => W8Bulk2940Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2940Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, node)?),
        "copy_stack_item" => W8Bulk2940Spec::CopyStackItem(parse_copy_stack_item_spec(schema_version, node)?),
        "permission.cast.classic-flash-cleanup.v1" => W8Bulk2940Spec::PermissionCastClassicFlashCleanupV1(parse_permission_cast_classic_flash_cleanup_v1_spec(schema_version, node)?),
        "printed-keyword-list-v1" => W8Bulk2940Spec::PrintedKeywordListV1(parse_printed_keyword_list_v1_spec(schema_version, node)?),
        "create_token__26486a42" => W8Bulk2940Spec::CreateToken26486a42(parse_create_token_26486a42_spec(schema_version, node)?),
        "choose_own_graveyard_return" => W8Bulk2940Spec::ChooseOwnGraveyardReturn(parse_choose_own_graveyard_return_spec(schema_version, node)?),
        "create_token__26516566" => W8Bulk2940Spec::CreateToken26516566(parse_create_token_26516566_spec(schema_version, node)?),
        "choose_damage_source" => W8Bulk2940Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, node)?),
        "self_zone_move" => W8Bulk2940Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, node)?),
        "shuffle_into_library" => W8Bulk2940Spec::ShuffleIntoLibrary(parse_shuffle_into_library_spec(schema_version, node)?),
        "modify_stats_until_end_of_turn" => W8Bulk2940Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?),
        "choose_other_creature_sacrifice_reveal_lesser" => W8Bulk2940Spec::ChooseOtherCreatureSacrificeRevealLesser(parse_choose_other_creature_sacrifice_reveal_lesser_spec(schema_version, node)?),
        "continuous.characteristics.fixed-public-state.v1" => W8Bulk2940Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, node)?),
        "discard_random_cards" => W8Bulk2940Spec::DiscardRandomCards(parse_discard_random_cards_spec(schema_version, node)?),
        "prevention.damage.all.v1" => W8Bulk2940Spec::PreventionDamageAllV1(parse_prevention_damage_all_v1_spec(schema_version, node)?),
        "grant_keyword_until_end_of_turn" => W8Bulk2940Spec::GrantKeywordUntilEndOfTurn(parse_grant_keyword_until_end_of_turn_spec(schema_version, node)?),
        "choose_creature_type__268f423e" => W8Bulk2940Spec::ChooseCreatureType268f423e(parse_choose_creature_type_268f423e_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__26957a44" => W8Bulk2940Spec::ApplySourceCharacteristicsUntilEndOfTurn26957a44(parse_apply_source_characteristics_until_end_of_turn_26957a44_spec(schema_version, node)?),
        "choose_option__269a02ca" => W8Bulk2940Spec::ChooseOption269a02ca(parse_choose_option_269a02ca_spec(schema_version, node)?),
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
        let n01 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s01 = parse_destroy_spec(6, &n01).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "destroy", &n01).expect("dispatch"), Some(W8Bulk2940Spec::Destroy(ref d)) if d == &s01));
        let n02 = sample_payload("{\"event\": \"cast.cost\", \"handler_id\": \"casting.lifecycle.fixed-public.v1\", \"lifecycle\": {\"ability_id\": \"ab2\", \"cost_text\": \"{2}{R}\", \"kind\": \"dash\", \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 1, \"U\": 0, \"W\": 0}, \"oracle_line\": \"Dash {2}{R} (You may cast this spell for its dash cost. If you do, it gains haste, and it's returned from the battlefield to its owner's hand at the beginning of the next end step.)\", \"schema_version\": 1}, \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s02 = parse_casting_lifecycle_fixed_public_v1_spec(6, &n02).expect("casting.lifecycle.fixed-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "casting.lifecycle.fixed-public.v1", &n02).expect("dispatch"), Some(W8Bulk2940Spec::CastingLifecycleFixedPublicV1(ref d)) if d == &s02));
        let n03 = sample_payload("{\"op\": \"resolve_stack_counter_followup\", \"result\": \"proliferate_at_most_three\", \"schema_version\": 3, \"stack\": \"$target.0\"}");
        let s03 = parse_resolve_stack_counter_followup_spec(6, &n03).expect("resolve_stack_counter_followup");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "resolve_stack_counter_followup", &n03).expect("dispatch"), Some(W8Bulk2940Spec::ResolveStackCounterFollowup(ref d)) if d == &s03));
        let n04 = sample_payload("{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": {\"kind\": \"damaged_player_artifact_treasures\", \"schema_version\": 1}}");
        let s04 = parse_create_token_2578e8e4_spec(6, &n04).expect("create_token__2578e8e4");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "create_token__2578e8e4", &n04).expect("dispatch"), Some(W8Bulk2940Spec::CreateToken2578e8e4(ref d)) if d == &s04));
        let n05 = sample_payload("{\"characteristics\": {\"activated_ability_profile\": \"two_sac_draw_card_v1\", \"display_text\": \"{2}, Sacrifice this token: Draw a card.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Clue\"}, \"controller\": \"$controller\", \"name\": \"Clue Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s05 = parse_create_token_2579e9e0_spec(6, &n05).expect("create_token__2579e9e0");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "create_token__2579e9e0", &n05).expect("dispatch"), Some(W8Bulk2940Spec::CreateToken2579e9e0(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"op\": \"choose_option\", \"player\": \"$controller\", \"take_initiative\": {\"schema_version\": 1}}");
        let s06 = parse_choose_option_2583836d_spec(6, &n06).expect("choose_option__2583836d");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_option__2583836d", &n06).expect("dispatch"), Some(W8Bulk2940Spec::ChooseOption2583836d(ref d)) if d == &s06));
        let n07 = sample_payload("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s07 = parse_offer_optional_effect_spec(6, &n07).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "offer_optional_effect", &n07).expect("dispatch"), Some(W8Bulk2940Spec::OfferOptionalEffect(ref d)) if d == &s07));
        let n08 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{1}, {T}, Sacrifice this artifact\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{1}, {T}, Sacrifice this artifact: Add one mana of any color.\", \"sacrifice_source\": true, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s08 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n08).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "ability.activated.mana.fixed-output.v1", &n08).expect("dispatch"), Some(W8Bulk2940Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s08));
        let n09 = sample_payload("{\"base_power\": 1, \"base_toughness\": 1, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": [\"Artifact\", \"Creature\"], \"set_colors\": null, \"set_subtypes\": [\"Construct\"], \"toughness\": 0}");
        let s09 = parse_apply_source_characteristics_until_end_of_turn_259ca16d_spec(6, &n09).expect("apply_source_characteristics_until_end_of_turn__259ca16d");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "apply_source_characteristics_until_end_of_turn__259ca16d", &n09).expect("dispatch"), Some(W8Bulk2940Spec::ApplySourceCharacteristicsUntilEndOfTurn259ca16d(ref d)) if d == &s09));
        let n10 = sample_payload("{\"amount\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"target_player_hand_count\", \"schema_version\": 4}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s10 = parse_damage_spec(6, &n10).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "damage", &n10).expect("dispatch"), Some(W8Bulk2940Spec::Damage(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"condition\": {\"condition\": {\"amount\": 3, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [\"snow\"], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"kind\": \"bound_preparation_condition\", \"schema_version\": 1, \"scope\": \"controller\"}, \"condition_target\": \"$target.0\", \"effects\": [{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 1, \"toughness\": 0}, {\"card\": \"$target.0\", \"keyword\": \"Indestructible\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"mechanic_ids\": [\"cr-611-continuous-effects\", \"cr-115-targets\", \"indestructible\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [], \"otherwise_mechanic_ids\": [], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 16, \"target_binding\": {\"categories\": [\"permanent\"], \"controller_relation\": \"you\", \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}");
        let s11 = parse_apply_if_public_condition_spec(6, &n11).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "apply_if_public_condition", &n11).expect("dispatch"), Some(W8Bulk2940Spec::ApplyIfPublicCondition(ref d)) if d == &s11));
        let n12 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"destroy_targets\", \"target_roles\": true}");
        let s12 = parse_destroy_targets_spec(6, &n12).expect("destroy_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "destroy_targets", &n12).expect("dispatch"), Some(W8Bulk2940Spec::DestroyTargets(ref d)) if d == &s12));
        let n13 = sample_payload("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s13 = parse_place_counters_spec(6, &n13).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "place_counters", &n13).expect("dispatch"), Some(W8Bulk2940Spec::PlaceCounters(ref d)) if d == &s13));
        let n14 = sample_payload("{\"chosen_card_type_target_protection_version\": 1, \"op\": \"choose_option\", \"options\": [{\"id\": \"artifact\", \"label\": \"Artifact\"}, {\"id\": \"battle\", \"label\": \"Battle\"}, {\"id\": \"conspiracy\", \"label\": \"Conspiracy\"}, {\"id\": \"creature\", \"label\": \"Creature\"}, {\"id\": \"dungeon\", \"label\": \"Dungeon\"}, {\"id\": \"enchantment\", \"label\": \"Enchantment\"}, {\"id\": \"instant\", \"label\": \"Instant\"}, {\"id\": \"kindred\", \"label\": \"Kindred\"}, {\"id\": \"land\", \"label\": \"Land\"}, {\"id\": \"phenomenon\", \"label\": \"Phenomenon\"}, {\"id\": \"plane\", \"label\": \"Plane\"}, {\"id\": \"planeswalker\", \"label\": \"Planeswalker\"}, {\"id\": \"scheme\", \"label\": \"Scheme\"}, {\"id\": \"sorcery\", \"label\": \"Sorcery\"}, {\"id\": \"vanguard\", \"label\": \"Vanguard\"}], \"player\": \"$controller\", \"prompt\": \"Choose a card type for protection.\", \"then_by_choice\": {\"artifact\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"artifact\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"battle\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"battle\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"conspiracy\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"conspiracy\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"creature\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"creature\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"dungeon\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"dungeon\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"enchantment\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"enchantment\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"instant\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"instant\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"kindred\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"kindred\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"land\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"land\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"phenomenon\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"phenomenon\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"plane\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"plane\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"planeswalker\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"planeswalker\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"scheme\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"scheme\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"sorcery\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"sorcery\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"vanguard\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"vanguard\", \"quality_kind\": \"card_type\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}]}}");
        let s14 = parse_choose_option_25afddd2_spec(6, &n14).expect("choose_option__25afddd2");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_option__25afddd2", &n14).expect("dispatch"), Some(W8Bulk2940Spec::ChooseOption25afddd2(ref d)) if d == &s14));
        let n15 = sample_payload("{\"event\": \"spell.stack.conditional-cascade\", \"handler_id\": \"rule.spell.cascade.conditional-self.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1, \"source_condition\": {\"amount\": 4, \"counter_name\": null, \"fact\": \"controller_graveyard_distinct_card_types\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}}");
        let s15 = parse_rule_spell_cascade_conditional_self_v1_spec(6, &n15).expect("rule.spell.cascade.conditional-self.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "rule.spell.cascade.conditional-self.v1", &n15).expect("dispatch"), Some(W8Bulk2940Spec::RuleSpellCascadeConditionalSelfV1(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"reflexive_program\": {\"effects\": [{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": true}], \"kind\": \"reflexive_trigger_program\", \"mechanic_ids\": [\"fixed-target-reanimation\", \"cr-115-targets\"], \"schema_version\": 1, \"target_schema\": {\"categories\": [\"card\"], \"count\": 1, \"numeric_characteristic\": {\"characteristic\": \"power\", \"comparison\": \"at_most\", \"value\": 3}, \"owner_relation\": \"you\", \"types_any\": [\"creature\"], \"zones\": [\"graveyard\"]}}, \"schema_version\": 4}");
        let s16 = parse_offer_optional_mana_payment_spec(6, &n16).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "offer_optional_mana_payment", &n16).expect("dispatch"), Some(W8Bulk2940Spec::OfferOptionalManaPayment(ref d)) if d == &s16));
        let n17 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n3:granted:token:1\", \"event\": \"creature.dies.self\", \"label\": \"When this token dies, you gain 1 life.\", \"schema_version\": 1, \"semantic_key\": \"25dce517-ac0a-4577-89ed-04296c7c4069:trigger:front:n3:granted:token:1\"}}], \"colors\": [\"B\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Pest\"}, \"controller\": \"$controller\", \"name\": \"Pest Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s17 = parse_create_token_25dce517_spec(6, &n17).expect("create_token__25dce517");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "create_token__25dce517", &n17).expect("dispatch"), Some(W8Bulk2940Spec::CreateToken25dce517(ref d)) if d == &s17));
        let n18 = sample_payload("{\"controller\": \"$controller\", \"op\": \"exile_creatures_then_power_tokens\", \"schema_version\": 1, \"source\": \"$source\", \"token\": {\"characteristics\": {\"colors\": [\"U\", \"G\"], \"literal_token_name_version\": 1, \"power\": \"0\", \"toughness\": \"0\", \"type_line\": \"Token Creature \u{2014} Fractal\"}, \"controller\": \"$controller\", \"name\": \"Fractal Token\", \"op\": \"create_token\", \"quantity\": 1}, \"token_mechanics\": [\"cr-111-tokens\"]}");
        let s18 = parse_exile_creatures_then_power_tokens_spec(6, &n18).expect("exile_creatures_then_power_tokens");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "exile_creatures_then_power_tokens", &n18).expect("dispatch"), Some(W8Bulk2940Spec::ExileCreaturesThenPowerTokens(ref d)) if d == &s18));
        let n19 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": \"toughness\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_sacrifice_creature_stat\", \"schema_version\": 9}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s19 = parse_life_spec(6, &n19).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "life", &n19).expect("dispatch"), Some(W8Bulk2940Spec::Life(ref d)) if d == &s19));
        let n20 = sample_payload("{\"apnap_creature_type_return\": 1, \"op\": \"choose_creature_type\"}");
        let s20 = parse_choose_creature_type_25fc3bc2_spec(6, &n20).expect("choose_creature_type__25fc3bc2");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_creature_type__25fc3bc2", &n20).expect("dispatch"), Some(W8Bulk2940Spec::ChooseCreatureType25fc3bc2(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"conspire\": {\"instance_id\": \"front:conspire:line:2\", \"schema_version\": 1}, \"event\": \"cast.cost\", \"handler_id\": \"casting.conspire.fixed-tap.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s21 = parse_casting_conspire_fixed_tap_v1_spec(6, &n21).expect("casting.conspire.fixed-tap.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "casting.conspire.fixed-tap.v1", &n21).expect("dispatch"), Some(W8Bulk2940Spec::CastingConspireFixedTapV1(ref d)) if d == &s21));
        let n22 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"all_nonbasic_land_types_definition\", \"value\": {\"schema_version\": 1}}, \"handler_id\": \"ability.static.all-nonbasic-land-types-definition.v1\", \"schema_version\": 1}");
        let s22 = parse_ability_static_all_nonbasic_land_types_definition_v1_spec(6, &n22).expect("ability.static.all-nonbasic-land-types-definition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "ability.static.all-nonbasic-land-types-definition.v1", &n22).expect("dispatch"), Some(W8Bulk2940Spec::AbilityStaticAllNonbasicLandTypesDefinitionV1(ref d)) if d == &s22));
        let n23 = sample_payload("{\"condition\": {\"affected_player_relation\": \"any\", \"schema_version\": 1}, \"event\": \"life.gain.permission\", \"handler_id\": \"life.gain.prohibition.v1\", \"schema_version\": 1}");
        let s23 = parse_life_gain_prohibition_v1_spec(6, &n23).expect("life.gain.prohibition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "life.gain.prohibition.v1", &n23).expect("dispatch"), Some(W8Bulk2940Spec::LifeGainProhibitionV1(ref d)) if d == &s23));
        let n24 = sample_payload("{\"op\": \"recycle_graveyards_into_libraries\", \"player\": \"$target.0\", \"recycling\": {\"schema_version\": 1, \"scope\": \"target_player\"}}");
        let s24 = parse_recycle_graveyards_into_libraries_spec(6, &n24).expect("recycle_graveyards_into_libraries");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "recycle_graveyards_into_libraries", &n24).expect("dispatch"), Some(W8Bulk2940Spec::RecycleGraveyardsIntoLibraries(ref d)) if d == &s24));
        let n25 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}, Remove a depletion counter from this land\", \"effect_text\": \"Add {G}{G}. If there are no depletion counters on this land, sacrifice it.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 2, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Remove a depletion counter from this land: Add {G}{G}. If there are no depletion counters on this land, sacrifice it.\", \"result\": {\"amount\": 0, \"counter_name\": \"depletion\", \"kind\": \"sacrifice_if_no_counters\", \"schema_version\": 2}, \"sacrifice_source\": false, \"source_counter_removal_cost\": {\"amount\": 1, \"counter_name\": \"depletion\", \"schema_version\": 1}, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-result.v2\", \"schema_version\": 2}");
        let s25 = parse_ability_activated_mana_fixed_result_v2_spec(6, &n25).expect("ability.activated.mana.fixed-result.v2");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "ability.activated.mana.fixed-result.v2", &n25).expect("dispatch"), Some(W8Bulk2940Spec::AbilityActivatedManaFixedResultV2(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.previous_controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to sacrifice.\", \"then\": \"sacrifice\", \"zone\": \"battlefield\"}");
        let s26 = parse_choose_cards_apnap_spec(6, &n26).expect("choose_cards_apnap");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_cards_apnap", &n26).expect("dispatch"), Some(W8Bulk2940Spec::ChooseCardsApnap(ref d)) if d == &s26));
        let n27 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": false, \"condition\": {\"compare_player\": null, \"exclude_source\": false, \"kind\": \"battlefield_count\", \"maximum\": null, \"minimum\": 1, \"player\": \"defending_player\", \"predicates_any\": [{\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [\"Flying\"], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [\"Creature\"], \"types_none\": []}]}, \"count\": 0, \"declarations\": [\"attack\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-defending-player-battlefield-attack-unless-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s27 = parse_ability_static_declaration_restriction_v1_spec(6, &n27).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "ability.static.declaration-restriction.v1", &n27).expect("dispatch"), Some(W8Bulk2940Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s27));
        let n28 = sample_payload("{\"copy_source\": \"$context.event_spell_copy_source\", \"op\": \"copy_stack_item\", \"stack\": \"$context.stack\"}");
        let s28 = parse_copy_stack_item_spec(6, &n28).expect("copy_stack_item");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "copy_stack_item", &n28).expect("dispatch"), Some(W8Bulk2940Spec::CopyStackItem(ref d)) if d == &s28));
        let n29 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"permission.cast.classic-flash-cleanup.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s29 = parse_permission_cast_classic_flash_cleanup_v1_spec(6, &n29).expect("permission.cast.classic-flash-cleanup.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "permission.cast.classic-flash-cleanup.v1", &n29).expect("dispatch"), Some(W8Bulk2940Spec::PermissionCastClassicFlashCleanupV1(ref d)) if d == &s29));
        let n30 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.reach\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Spider-Gwen, Free Spirit \u{2014} Reach\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"reach\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a11f77817e68cfbd172c27d98d3edb1f8450b8c771895bb20e05b29cc9cbddb8\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"85d5ee3de9f66bca164555c93ce329750db51b6346be99dfaa7bf795891b3d0f\", \"source_oracle_hash\": \"c04f034e7113f5e8b94a9692e0f15ff898d718f832a1cb4421f3656fcdb5be0d\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"2648559d-1d96-47d2-a769-cfa2cbca2be5:static:front:n1\", \"source_span\": {\"end\": 5, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a11f77817e68cfbd172c27d98d3edb1f8450b8c771895bb20e05b29cc9cbddb8\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.reach\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s30 = parse_printed_keyword_list_v1_spec(6, &n30).expect("printed-keyword-list-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "printed-keyword-list-v1", &n30).expect("dispatch"), Some(W8Bulk2940Spec::PrintedKeywordListV1(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"exile_next_end_step\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"event_object\", \"schema_version\": 1, \"temporary_keywords\": [\"Haste\"]}, \"op\": \"create_token\", \"quantity\": 1}");
        let s31 = parse_create_token_26486a42_spec(6, &n31).expect("create_token__26486a42");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "create_token__26486a42", &n31).expect("dispatch"), Some(W8Bulk2940Spec::CreateToken26486a42(ref d)) if d == &s31));
        let n32 = sample_payload("{\"op\": \"choose_own_graveyard_return\", \"player\": \"$controller\", \"selection\": {\"schema_version\": 2, \"types_any\": [\"creature\"]}}");
        let s32 = parse_choose_own_graveyard_return_spec(6, &n32).expect("choose_own_graveyard_return");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_own_graveyard_return", &n32).expect("dispatch"), Some(W8Bulk2940Spec::ChooseOwnGraveyardReturn(ref d)) if d == &s32));
        let n33 = sample_payload("{\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": {\"binding_id\": \"front:front:n1:scalar:x:ac5ad11e3f75ffad70c7d7cb\", \"characteristic\": null, \"coefficient\": 1, \"history_fact\": \"creatures_died\", \"kind\": \"scalar_effect_amount\", \"origin\": \"public_turn_history\", \"schema_version\": 1}, \"toughness\": {\"binding_id\": \"front:front:n1:scalar:x:ac5ad11e3f75ffad70c7d7cb\", \"characteristic\": null, \"coefficient\": 1, \"history_fact\": \"creatures_died\", \"kind\": \"scalar_effect_amount\", \"origin\": \"public_turn_history\", \"schema_version\": 1}, \"type_line\": \"Token Creature \u{2014} Horror\"}, \"controller\": \"$controller\", \"name\": \"Horror Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s33 = parse_create_token_26516566_spec(6, &n33).expect("create_token__26516566");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "create_token__26516566", &n33).expect("dispatch"), Some(W8Bulk2940Spec::CreateToken26516566(ref d)) if d == &s33));
        let n34 = sample_payload("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"next_instance\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$controller\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}");
        let s34 = parse_choose_damage_source_spec(6, &n34).expect("choose_damage_source");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_damage_source", &n34).expect("dispatch"), Some(W8Bulk2940Spec::ChooseDamageSource(ref d)) if d == &s34));
        let n35 = sample_payload("{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}");
        let s35 = parse_self_zone_move_spec(6, &n35).expect("self_zone_move");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "self_zone_move", &n35).expect("dispatch"), Some(W8Bulk2940Spec::SelfZoneMove(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"creature\", \"schema_version\": 1}, \"op\": \"shuffle_into_library\"}");
        let s36 = parse_shuffle_into_library_spec(6, &n36).expect("shuffle_into_library");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "shuffle_into_library", &n36).expect("dispatch"), Some(W8Bulk2940Spec::ShuffleIntoLibrary(ref d)) if d == &s36));
        let n37 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 2}");
        let s37 = parse_modify_stats_until_end_of_turn_spec(6, &n37).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "modify_stats_until_end_of_turn", &n37).expect("dispatch"), Some(W8Bulk2940Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s37));
        let n38 = sample_payload("{\"op\": \"choose_other_creature_sacrifice_reveal_lesser\", \"player\": \"$controller\", \"schema_version\": 1}");
        let s38 = parse_choose_other_creature_sacrifice_reveal_lesser_spec(6, &n38).expect("choose_other_creature_sacrifice_reveal_lesser");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_other_creature_sacrifice_reveal_lesser", &n38).expect("dispatch"), Some(W8Bulk2940Spec::ChooseOtherCreatureSacrificeRevealLesser(ref d)) if d == &s38));
        let n39 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Indestructible\"], \"power\": 0, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"source_attacked_battle_this_turn\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}");
        let s39 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n39).expect("continuous.characteristics.fixed-public-state.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "continuous.characteristics.fixed-public-state.v1", &n39).expect("dispatch"), Some(W8Bulk2940Spec::ContinuousCharacteristicsFixedPublicStateV1(ref d)) if d == &s39));
        let n40 = sample_payload("{\"actor\": \"$controller\", \"count\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"discard_random_cards\", \"players\": [\"$target.0\"]}");
        let s40 = parse_discard_random_cards_spec(6, &n40).expect("discard_random_cards");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "discard_random_cards", &n40).expect("dispatch"), Some(W8Bulk2940Spec::DiscardRandomCards(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"condition\": {\"scopes\": [{\"damage_kind\": \"any\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [\"creature\"], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": \"$source\"}, \"source_controller_turn_only\": false}]}, \"event\": \"damage\", \"handler_id\": \"prevention.damage.all.v1\", \"modification\": {\"amount\": \"all\"}, \"schema_version\": 1}");
        let s41 = parse_prevention_damage_all_v1_spec(6, &n41).expect("prevention.damage.all.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "prevention.damage.all.v1", &n41).expect("dispatch"), Some(W8Bulk2940Spec::PreventionDamageAllV1(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$target_group.clause_0.0\", \"keyword\": \"Menace\", \"op\": \"grant_keyword_until_end_of_turn\"}");
        let s42 = parse_grant_keyword_until_end_of_turn_spec(6, &n42).expect("grant_keyword_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "grant_keyword_until_end_of_turn", &n42).expect("dispatch"), Some(W8Bulk2940Spec::GrantKeywordUntilEndOfTurn(ref d)) if d == &s42));
        let n43 = sample_payload("{\"card\": \"$source.zone_object\", \"excluded\": null, \"op\": \"choose_creature_type\", \"schema_version\": 2}");
        let s43 = parse_choose_creature_type_268f423e_spec(6, &n43).expect("choose_creature_type__268f423e");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_creature_type__268f423e", &n43).expect("dispatch"), Some(W8Bulk2940Spec::ChooseCreatureType268f423e(ref d)) if d == &s43));
        let n44 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [\"First Strike\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s44 = parse_apply_source_characteristics_until_end_of_turn_26957a44_spec(6, &n44).expect("apply_source_characteristics_until_end_of_turn__26957a44");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "apply_source_characteristics_until_end_of_turn__26957a44", &n44).expect("dispatch"), Some(W8Bulk2940Spec::ApplySourceCharacteristicsUntilEndOfTurn26957a44(ref d)) if d == &s44));
        let n45 = sample_payload("{\"op\": \"choose_option\", \"player\": \"$controller\", \"take_initiative\": {\"schema_version\": 1}}");
        let s45 = parse_choose_option_269a02ca_spec(6, &n45).expect("choose_option__269a02ca");
        assert!(matches!(dispatch_w8_bulk_2_9_40(6, "choose_option__269a02ca", &n45).expect("dispatch"), Some(W8Bulk2940Spec::ChooseOption269a02ca(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        assert!(parse_destroy_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_40(5, "destroy", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_destroy_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("card");
        assert!(parse_destroy_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_destroy_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_40(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
