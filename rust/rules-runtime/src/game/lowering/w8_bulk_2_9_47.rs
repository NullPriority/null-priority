//! W8_HOOKLIST:
//! Additive Wave 9B-15 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 47)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `0` or `1`,
//! sorted by `oracle_id` ascending, slice `[270:315]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9b_15_bulk_2_9_47.json`).
//!
//! Covered families (45 total):
//!  1. `ability.static.ascend.v1` (`AbilityStaticAscendV1Spec`) — Radiant Destiny (068cbbe3-43c3-425e-80ec-d1ce5c02ea9b)
//!  2. `apply_source_characteristics_until_end_of_turn__069862f9` (`ApplySourceCharacteristicsUntilEndOfTurn069862f9Spec`) — Warped Researcher (069862f9-f051-40cc-84f2-c0208873a34c)
//!  3. `ability.static.flash.v1` (`AbilityStaticFlashV1Spec`) — Indomitable Might (069c3c87-81a8-4d2a-ad2f-8d3243d0e3db)
//!  4. `fixed_library_selection` (`FixedLibrarySelectionSpec`) — Beast Hunt (069c8fa1-fa04-4620-9356-a618158dad3e)
//!  5. `printed-keyword-list-v1__06a158c6` (`PrintedKeywordListV106a158c6Spec`) — Phantasmal Forces (06a158c6-7e36-49f8-a8e0-a7b7df5fd7ed)
//!  6. `create_token__06a37f16` (`CreateToken06a37f16Spec`) — Leering Onlooker (06a37f16-c929-4b89-bf18-1b3f8f472eef)
//!  7. `lose_life` (`LoseLifeSpec`) — Thoughtcutter Agent (06ada754-da78-4eda-8be7-3ac4f06115c4)
//!  8. `fixed_impulse_access` (`FixedImpulseAccessSpec`) — Knacksaw Clique (06af8e20-6f60-400d-9120-c99311232dde)
//!  9. `printed-keyword-list-v1__06b1fd96` (`PrintedKeywordListV106b1fd96Spec`) — Tithe Drinker (06b1fd96-a3ad-4ebd-9ea4-b3cfb4c9c43d)
//! 10. `create_token__06b77a80` (`CreateToken06b77a80Spec`) — Dragonkin Berserker (06b77a80-4968-4385-960a-fb66bb4faa94)
//! 11. `choose_cards_apnap` (`ChooseCardsApnapSpec`) — Eradicator Valkyrie (06b7987d-c876-4369-9c2d-ce1d35a01097)
//! 12. `choose_option` (`ChooseOptionSpec`) — Pale Wayfarer (06b8acf2-3f2f-4e8f-9584-8d2ffa18a496)
//! 13. `permission.action.library-top-visibility.v1` (`PermissionActionLibraryTopVisibilityV1Spec`) — One with the Multiverse (06bb4272-25d1-46db-8585-15f919267e1e)
//! 14. `fixed-nonrepeating-modal-264ee1079b9f3a1e-v1` (`FixedNonrepeatingModal264ee1079b9f3a1eV1Spec`) — Arbalest Engineers (06bea0b2-1d0f-4d64-a13e-723d08042e83)
//! 15. `reanimate` (`ReanimateSpec`) — Sister Hospitaller (06c39c1c-0e34-4ef0-bd06-23245cb9cc59)
//! 16. `printed-keyword-list-v1__06cf7b77` (`PrintedKeywordListV106cf7b77Spec`) — Bothersome Quasit (06cf7b77-ffd7-4192-903e-19bd06887ba1)
//! 17. `continuous.characteristics.fixed-public-state.v1__06d219ff` (`ContinuousCharacteristicsFixedPublicStateV106d219ffSpec`) — Skrelv's Hive (06d219ff-0083-4c2a-b5b3-2b84bb58f57e)
//! 18. `choose_damage_source` (`ChooseDamageSourceSpec`) — Consulate Surveillance (06d62e22-df9c-488e-8d2d-793eaf4cd75c)
//! 19. `continuous.characteristics.fixed-public-state.v1__06d63395` (`ContinuousCharacteristicsFixedPublicStateV106d63395Spec`) — Deadly Wanderings (06d63395-6d05-44d8-bae6-0155f8026e57)
//! 20. `damage_fixed_set__06db7444` (`DamageFixedSet06db7444Spec`) — Goblin Artillery (06db7444-0225-48c8-ab04-d69ff06e97b6)
//! 21. `return_opposing_graveyard_targets_to_owner_hand` (`ReturnOpposingGraveyardTargetsToOwnerHandSpec`) — Pulsemage Advocate (06e4355b-02d4-4238-a6e6-b03a5773346c)
//! 22. `draw__06eb43af` (`Draw06eb43afSpec`) — Corpse Augur (06eb43af-637a-4f73-8071-a7036d4c8c3d)
//! 23. `move_public_zone_set` (`MovePublicZoneSetSpec`) — Wave Goodbye (06ef46c6-00ba-40e6-b866-d0095ab83749)
//! 24. `printed-keyword-list-v1__06f09e5a` (`PrintedKeywordListV106f09e5aSpec`) — Aetherstorm Roc (06f09e5a-5cfb-437f-9dd1-1682d71f4e7f)
//! 25. `apply_source_characteristics_until_end_of_turn__070d82db` (`ApplySourceCharacteristicsUntilEndOfTurn070d82dbSpec`) — Sick and Tired (070d82db-0851-4f6d-8bf7-1a79c4c2cfee)
//! 26. `printed-keyword-list-v1__0715167b` (`PrintedKeywordListV10715167bSpec`) — Rakdos Drake (0715167b-00b1-45a4-94a0-60d4097a1428)
//! 27. `untap` (`UntapSpec`) — Nanoform Sentinel (07155470-c5ab-41ae-ade3-bdc06d357379)
//! 28. `printed-keyword-list-v1__0718ea67` (`PrintedKeywordListV10718ea67Spec`) — Sunrise Cavalier (0718ea67-ced3-46bc-9164-8841e6bd73ae)
//! 29. `create_token__071e15b5` (`CreateToken071e15b5Spec`) — Sporoloth Ancient (071e15b5-6d21-4695-9ad0-69f40eb8f4ef)
//! 30. `copy_stack_item` (`CopyStackItemSpec`) — Abstruse Archaic (0727dc95-03df-4a2c-aed5-73fb840f3db7)
//! 31. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Interplanar Beacon (073169f2-da3a-4a93-8c01-b3fd8558d225)
//! 32. `modification.cast-cost.self-public.v1` (`ModificationCastCostSelfPublicV1Spec`) — Gargantuan Leech (073f12d1-eaa1-4d08-bc1d-b216a3dc0c67)
//! 33. `ability.static.legend-rule-exemption.v1` (`AbilityStaticLegendRuleExemptionV1Spec`) — The Master, Multiplied (0741e5b5-35c8-4f4d-b49f-c53e960240b9)
//! 34. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) — Sarkhan, Fireblood (074cbe14-a0c8-4772-955a-b4052333d6ce)
//! 35. `fixed-entwine-modal-926070dde54e7e0e-v1` (`FixedEntwineModal926070dde54e7e0eV1Spec`) — Rain of Rust (074e467e-f574-4b44-b5a3-798b592a5a87)
//! 36. `reanimate_targets` (`ReanimateTargetsSpec`) — Dewdrop Cure (07634620-a83a-4ca0-8a60-2a21368a2661)
//! 37. `intrinsic_entry_counter` (`IntrinsicEntryCounterSpec`) — Battle at the Helvault (076584c8-ec58-4711-8f59-4839a4fa88ad)
//! 38. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Chorus of Might (0765c18b-25a0-4f79-aa1e-7adba7f5c91e)
//! 39. `draw__0767fb65` (`Draw0767fb65Spec`) — Fathom Feeder (0767fb65-a621-494b-97a4-f23a4c8b4bec)
//! 40. `return_graveyard_card_to_owner_hand` (`ReturnGraveyardCardToOwnerHandSpec`) — Cemetery Recruitment (07792d72-d5db-41b9-871c-e720e12ce659)
//! 41. `damage_each_opponent` (`DamageEachOpponentSpec`) — Colossus of the Blood Age (0788fdd2-6fab-460c-b054-a736df670f96)
//! 42. `exile_fixed_library_tops_and_cast` (`ExileFixedLibraryTopsAndCastSpec`) — Etali, Primal Storm (078def07-ae5d-4591-8db6-d156834aab97)
//! 43. `damage_fixed_set__079ac521` (`DamageFixedSet079ac521Spec`) — Cosmotronic Wave (079ac521-9414-46c1-acd9-2ff2ff047d22)
//! 44. `variable_library_selection` (`VariableLibrarySelectionSpec`) — Worldly Counsel (079b1f07-6910-491b-83ba-5ec41260f32d)
//! 45. `ability.trigger.ward.v1` (`AbilityTriggerWardV1Spec`) — Kwia Vigorbloom (07a28621-e617-46b0-af3e-2efb03b5056a)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_47;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_47_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_47::dispatch_w8_bulk_2_9_47`
//!      (or directly to `super::w8_bulk_2_9_47::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_47_SCHEMA_VERSION: u16 = 6;

const K01_ABILITY_STATIC_ASCEND_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const K02_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_069862F9_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K03_ABILITY_STATIC_FLASH_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const K04_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const K05_PRINTED_KEYWORD_LIST_V1_06A158C6_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K06_CREATE_TOKEN_06A37F16_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity", "tapped"];
const K07_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K08_FIXED_IMPULSE_ACCESS_EXACT_KEYS: &[&str] = &["count", "duration", "op", "player", "schema_version"];
const K09_PRINTED_KEYWORD_LIST_V1_06B1FD96_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K10_CREATE_TOKEN_06B77A80_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K11_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K12_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K13_PERMISSION_ACTION_LIBRARY_TOP_VISIBILITY_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "scope", "visibility"];
const K14_FIXED_NONREPEATING_MODAL_264EE1079B9F3A1E_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K15_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K16_PRINTED_KEYWORD_LIST_V1_06CF7B77_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D219FF_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K18_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K19_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D63395_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "recipient", "schema_version", "source_condition", "target"];
const K20_DAMAGE_FIXED_SET_06DB7444_EXACT_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const K21_RETURN_OPPOSING_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K22_DRAW_06EB43AF_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K23_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K24_PRINTED_KEYWORD_LIST_V1_06F09E5A_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K25_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_070D82DB_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness"];
const K26_PRINTED_KEYWORD_LIST_V1_0715167B_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K27_UNTAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K28_PRINTED_KEYWORD_LIST_V1_0718EA67_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K29_CREATE_TOKEN_071E15B5_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K30_COPY_STACK_ITEM_EXACT_KEYS: &[&str] = &["op", "stack"];
const K31_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K32_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const K33_ABILITY_STATIC_LEGEND_RULE_EXEMPTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K34_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const K35_FIXED_ENTWINE_MODAL_926070DDE54E7E0E_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K36_REANIMATE_TARGETS_EXACT_KEYS: &[&str] = &["battlefield_controller", "battlefield_tapped", "cards", "maximum_targets", "op", "schema_version"];
const K37_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K38_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K39_DRAW_0767FB65_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K40_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "graveyard_return_subtype_draw", "op"];
const K41_DAMAGE_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op", "source"];
const K42_EXILE_FIXED_LIBRARY_TOPS_AND_CAST_EXACT_KEYS: &[&str] = &["decline", "op", "player", "schema_version", "scope", "supplier"];
const K43_DAMAGE_FIXED_SET_079AC521_EXACT_KEYS: &[&str] = &["amount", "groups", "op", "source"];
const K44_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_reveal", "selection_policy"];
const K45_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAscendV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn069862f9Spec {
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
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV106a158c6Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken06a37f16SpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken06a37f16Spec {
    pub characteristics: CreateToken06a37f16SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub tapped: bool,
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
pub struct FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV106b1fd96Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken06b77a80SpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken06b77a80Spec {
    pub characteristics: CreateToken06b77a80SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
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
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: String,
    pub predicate: ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceBItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceGItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceRItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceUItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceWItem {
    pub ability_fragment: Value,
    pub card: String,
    pub keyword: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoice {
    #[serde(rename = "B")]
    pub b: Vec<ChooseOptionSpecThenByChoiceBItem>,
    #[serde(rename = "G")]
    pub g: Vec<ChooseOptionSpecThenByChoiceGItem>,
    #[serde(rename = "R")]
    pub r: Vec<ChooseOptionSpecThenByChoiceRItem>,
    #[serde(rename = "U")]
    pub u: Vec<ChooseOptionSpecThenByChoiceUItem>,
    #[serde(rename = "W")]
    pub w: Vec<ChooseOptionSpecThenByChoiceWItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionLibraryTopVisibilityV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub scope: String,
    pub visibility: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal264ee1079b9f3a1eV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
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
pub struct PrintedKeywordListV106cf7b77Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d219ffSpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d219ffSpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d219ffSpecTargetPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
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
pub struct ContinuousCharacteristicsFixedPublicStateV106d219ffSpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: ContinuousCharacteristicsFixedPublicStateV106d219ffSpecTargetPredicate,
    pub target_controller: String,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d219ffSpec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedPublicStateV106d219ffSpecModifier,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsFixedPublicStateV106d219ffSpecSourceCondition,
    pub target: ContinuousCharacteristicsFixedPublicStateV106d219ffSpecTarget,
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
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecModifier {
    pub add_abilities: Vec<String>,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecRecipient {
    pub role: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecSourceConditionTermsItem {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecSourceCondition {
    pub amount: Option<Value>,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
    pub terms: Vec<ContinuousCharacteristicsFixedPublicStateV106d63395SpecSourceConditionTermsItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecTargetPredicate {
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
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395SpecTarget {
    pub exclude_source: bool,
    pub kind: String,
    pub predicate: ContinuousCharacteristicsFixedPublicStateV106d63395SpecTargetPredicate,
    pub target_controller: String,
    pub types_all: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV106d63395Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsFixedPublicStateV106d63395SpecModifier,
    pub recipient: ContinuousCharacteristicsFixedPublicStateV106d63395SpecRecipient,
    pub schema_version: i64,
    pub source_condition: ContinuousCharacteristicsFixedPublicStateV106d63395SpecSourceCondition,
    pub target: ContinuousCharacteristicsFixedPublicStateV106d63395SpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet06db7444SpecFixedTargetControllerDamage {
    pub controller_amount: i64,
    pub schema_version: i64,
    pub target_amount: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet06db7444Spec {
    pub amount: i64,
    pub fixed_target_controller_damage: DamageFixedSet06db7444SpecFixedTargetControllerDamage,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnOpposingGraveyardTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw06eb43afSpecCountAmount {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: Value,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw06eb43afSpecCount {
    pub amount: Draw06eb43afSpecCountAmount,
    pub kind: String,
    pub schema_version: i64,
    pub target_index: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw06eb43afSpec {
    pub count: Draw06eb43afSpecCount,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetQuery {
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
pub struct MovePublicZoneSetSpecSet {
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
pub struct PrintedKeywordListV106f09e5aSpec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn070d82dbSpec {
    pub cards: String,
    pub keywords: Vec<Value>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV10715167bSpec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV10718ea67Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken071e15b5SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken071e15b5Spec {
    pub characteristics: CreateToken071e15b5SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyStackItemSpec {
    pub op: String,
    pub stack: String,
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
pub struct ModificationCastCostSelfPublicV1SpecReductionTermsItem {
    pub metric: Value,
    pub reduction: Value,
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
pub struct AbilityStaticLegendRuleExemptionV1SpecFragmentValue {
    pub predicate: Value,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLegendRuleExemptionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticLegendRuleExemptionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLegendRuleExemptionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticLegendRuleExemptionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecEffectsItem {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPaymentPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: bool,
    pub owner: String,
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
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: OfferOptionalManaPaymentSpecPaymentPredicate,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub effects: Vec<OfferOptionalManaPaymentSpecEffectsItem>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwineModal926070dde54e7e0eV1Spec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
    pub capability_dependencies: Vec<Value>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: Value,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateTargetsSpec {
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicEntryCounterSpec {
    pub ability_id: String,
    pub active_zones: Vec<Value>,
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
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: Value,
    pub triggers: Vec<Value>,
    pub trust_closure: Value,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Value,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyStatsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Value,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyStatsUntilEndOfTurnSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: ModifyStatsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw0767fb65Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpecGraveyardReturnSubtypeDraw {
    pub schema_version: i64,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub graveyard_return_subtype_draw: ReturnGraveyardCardToOwnerHandSpecGraveyardReturnSubtypeDraw,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFixedLibraryTopsAndCastSpec {
    pub decline: Option<Value>,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub scope: String,
    pub supplier: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet079ac521SpecGroupsItemQuery {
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
pub struct DamageFixedSet079ac521SpecGroupsItem {
    pub controller_relation: String,
    pub kind: String,
    pub query: DamageFixedSet079ac521SpecGroupsItemQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet079ac521Spec {
    pub amount: i64,
    pub groups: Vec<DamageFixedSet079ac521SpecGroupsItem>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpecLookCountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: Value,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpecLookCount {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: VariableLibrarySelectionSpecLookCountQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpec {
    pub look_count: VariableLibrarySelectionSpecLookCount,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_reveal: bool,
    pub selection_policy: String,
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

// ---------------------------------------------------------------------------
// Schema-Gated Spec Parsers
// ---------------------------------------------------------------------------

pub fn parse_ability_static_ascend_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticAscendV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.ascend.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::ability.static.ascend.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_ABILITY_STATIC_ASCEND_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.ascend.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_ABILITY_STATIC_ASCEND_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::ability.static.ascend.v1: missing string handler_id"))?;
    if tag_value != "ability.static.ascend.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.ascend.v1: expected handler_id ability.static.ascend.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticAscendV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::ability.static.ascend.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_069862f9_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn069862f9Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_069862F9_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_069862F9_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn069862f9Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__069862f9: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_flash_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticFlashV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.flash.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::ability.static.flash.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_ABILITY_STATIC_FLASH_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.flash.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_ABILITY_STATIC_FLASH_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::ability.static.flash.v1: missing string handler_id"))?;
    if tag_value != "ability.static.flash.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.flash.v1: expected handler_id ability.static.flash.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticFlashV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::ability.static.flash.v1: invalid spec: {err}"))
    })
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::fixed_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::fixed_library_selection: missing string op"))?;
    if tag_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_library_selection: expected op fixed_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::fixed_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_06a158c6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV106a158c6Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_PRINTED_KEYWORD_LIST_V1_06A158C6_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_PRINTED_KEYWORD_LIST_V1_06A158C6_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: missing string semantic_key"))?;
    if tag_value != "06a158c6-7e36-49f8-a8e0-a7b7df5fd7ed:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: expected semantic_key 06a158c6-7e36-49f8-a8e0-a7b7df5fd7ed:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV106a158c6Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__06a158c6: invalid spec: {err}"))
    })
}

pub fn parse_create_token_06a37f16_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken06a37f16Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06a37f16: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::create_token__06a37f16: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_CREATE_TOKEN_06A37F16_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06a37f16: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_CREATE_TOKEN_06A37F16_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::create_token__06a37f16: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06a37f16: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken06a37f16Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::create_token__06a37f16: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::lose_life: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::lose_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::lose_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_LOSE_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::lose_life: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::lose_life: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::lose_life: invalid spec: {err}"))
    })
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_impulse_access: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::fixed_impulse_access: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_FIXED_IMPULSE_ACCESS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_impulse_access: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_FIXED_IMPULSE_ACCESS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::fixed_impulse_access: missing string op"))?;
    if tag_value != "fixed_impulse_access" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed_impulse_access: expected op fixed_impulse_access, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedImpulseAccessSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::fixed_impulse_access: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_06b1fd96_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV106b1fd96Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_PRINTED_KEYWORD_LIST_V1_06B1FD96_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_PRINTED_KEYWORD_LIST_V1_06B1FD96_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: missing string semantic_key"))?;
    if tag_value != "06b1fd96-a3ad-4ebd-9ea4-b3cfb4c9c43d:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: expected semantic_key 06b1fd96-a3ad-4ebd-9ea4-b3cfb4c9c43d:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV106b1fd96Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__06b1fd96: invalid spec: {err}"))
    })
}

pub fn parse_create_token_06b77a80_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken06b77a80Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06b77a80: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::create_token__06b77a80: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_CREATE_TOKEN_06B77A80_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06b77a80: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_CREATE_TOKEN_06B77A80_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::create_token__06b77a80: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__06b77a80: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken06b77a80Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::create_token__06b77a80: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_cards_apnap: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::choose_cards_apnap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_cards_apnap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_CHOOSE_CARDS_APNAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::choose_cards_apnap: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_cards_apnap: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::choose_cards_apnap: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_permission_action_library_top_visibility_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PermissionActionLibraryTopVisibilityV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::permission.action.library-top-visibility.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::permission.action.library-top-visibility.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_PERMISSION_ACTION_LIBRARY_TOP_VISIBILITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::permission.action.library-top-visibility.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_PERMISSION_ACTION_LIBRARY_TOP_VISIBILITY_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::permission.action.library-top-visibility.v1: missing string handler_id"))?;
    if tag_value != "permission.action.library-top-visibility.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::permission.action.library-top-visibility.v1: expected handler_id permission.action.library-top-visibility.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PermissionActionLibraryTopVisibilityV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::permission.action.library-top-visibility.v1: invalid spec: {err}"))
    })
}

pub fn parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedNonrepeatingModal264ee1079b9f3a1eV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_FIXED_NONREPEATING_MODAL_264EE1079B9F3A1E_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_FIXED_NONREPEATING_MODAL_264EE1079B9F3A1E_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: missing string semantic_key"))?;
    if tag_value != "06bea0b2-1d0f-4d64-a13e-723d08042e83:trigger:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: expected semantic_key 06bea0b2-1d0f-4d64-a13e-723d08042e83:trigger:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedNonrepeatingModal264ee1079b9f3a1eV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::fixed-nonrepeating-modal-264ee1079b9f3a1e-v1: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_REANIMATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::reanimate: missing string op"))?;
    if tag_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate: expected op reanimate, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_06cf7b77_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV106cf7b77Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_PRINTED_KEYWORD_LIST_V1_06CF7B77_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_PRINTED_KEYWORD_LIST_V1_06CF7B77_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: missing string semantic_key"))?;
    if tag_value != "06cf7b77-ffd7-4192-903e-19bd06887ba1:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: expected semantic_key 06cf7b77-ffd7-4192-903e-19bd06887ba1:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV106cf7b77Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__06cf7b77: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_06d219ff_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV106d219ffSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D219FF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D219FF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV106d219ffSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d219ff: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_damage_source: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::choose_damage_source: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_damage_source: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::choose_damage_source: missing string op"))?;
    if tag_value != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::choose_damage_source: expected op choose_damage_source, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::choose_damage_source: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_06d63395_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV106d63395Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D63395_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_06D63395_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: missing string handler_id"))?;
    if tag_value != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV106d63395Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::continuous.characteristics.fixed-public-state.v1__06d63395: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_06db7444_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet06db7444Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__06db7444: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::damage_fixed_set__06db7444: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_DAMAGE_FIXED_SET_06DB7444_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__06db7444: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_DAMAGE_FIXED_SET_06DB7444_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::damage_fixed_set__06db7444: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__06db7444: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSet06db7444Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::damage_fixed_set__06db7444: invalid spec: {err}"))
    })
}

pub fn parse_return_opposing_graveyard_targets_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnOpposingGraveyardTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_RETURN_OPPOSING_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_RETURN_OPPOSING_GRAVEYARD_TARGETS_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: missing string op"))?;
    if tag_value != "return_opposing_graveyard_targets_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: expected op return_opposing_graveyard_targets_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnOpposingGraveyardTargetsToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::return_opposing_graveyard_targets_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_draw_06eb43af_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw06eb43afSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__06eb43af: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::draw__06eb43af: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_DRAW_06EB43AF_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__06eb43af: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_DRAW_06EB43AF_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::draw__06eb43af: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__06eb43af: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw06eb43afSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::draw__06eb43af: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::move_public_zone_set: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::move_public_zone_set: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_06f09e5a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV106f09e5aSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_PRINTED_KEYWORD_LIST_V1_06F09E5A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_PRINTED_KEYWORD_LIST_V1_06F09E5A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: missing string semantic_key"))?;
    if tag_value != "06f09e5a-5cfb-437f-9dd1-1682d71f4e7f:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: expected semantic_key 06f09e5a-5cfb-437f-9dd1-1682d71f4e7f:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV106f09e5aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__06f09e5a: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_070d82db_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn070d82dbSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_070D82DB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_070D82DB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn070d82dbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::apply_source_characteristics_until_end_of_turn__070d82db: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_0715167b_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV10715167bSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_PRINTED_KEYWORD_LIST_V1_0715167B_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_PRINTED_KEYWORD_LIST_V1_0715167B_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: missing string semantic_key"))?;
    if tag_value != "0715167b-00b1-45a4-94a0-60d4097a1428:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: expected semantic_key 0715167b-00b1-45a4-94a0-60d4097a1428:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV10715167bSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__0715167b: invalid spec: {err}"))
    })
}

pub fn parse_untap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::untap: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::untap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_UNTAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::untap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_UNTAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::untap: missing string op"))?;
    if tag_value != "untap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::untap: expected op untap, got {tag_value}"
        )));
    }
    serde_json::from_value::<UntapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::untap: invalid spec: {err}"))
    })
}

pub fn parse_printed_keyword_list_v1_0718ea67_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordListV10718ea67Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_PRINTED_KEYWORD_LIST_V1_0718EA67_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_PRINTED_KEYWORD_LIST_V1_0718EA67_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: missing string semantic_key"))?;
    if tag_value != "0718ea67-ced3-46bc-9164-8841e6bd73ae:static:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: expected semantic_key 0718ea67-ced3-46bc-9164-8841e6bd73ae:static:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PrintedKeywordListV10718ea67Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::printed-keyword-list-v1__0718ea67: invalid spec: {err}"))
    })
}

pub fn parse_create_token_071e15b5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken071e15b5Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__071e15b5: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::create_token__071e15b5: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_CREATE_TOKEN_071E15B5_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__071e15b5: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_CREATE_TOKEN_071E15B5_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::create_token__071e15b5: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::create_token__071e15b5: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateToken071e15b5Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::create_token__071e15b5: invalid spec: {err}"))
    })
}

pub fn parse_copy_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopyStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::copy_stack_item: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::copy_stack_item: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_COPY_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::copy_stack_item: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_COPY_STACK_ITEM_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::copy_stack_item: missing string op"))?;
    if tag_value != "copy_stack_item" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::copy_stack_item: expected op copy_stack_item, got {tag_value}"
        )));
    }
    serde_json::from_value::<CopyStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::copy_stack_item: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modification.cast-cost.self-public.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::modification.cast-cost.self-public.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modification.cast-cost.self-public.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_MODIFICATION_CAST_COST_SELF_PUBLIC_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::modification.cast-cost.self-public.v1: missing string handler_id"))?;
    if tag_value != "modification.cast-cost.self-public.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modification.cast-cost.self-public.v1: expected handler_id modification.cast-cost.self-public.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModificationCastCostSelfPublicV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::modification.cast-cost.self-public.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_legend_rule_exemption_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticLegendRuleExemptionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_ABILITY_STATIC_LEGEND_RULE_EXEMPTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_ABILITY_STATIC_LEGEND_RULE_EXEMPTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: missing string handler_id"))?;
    if tag_value != "ability.static.legend-rule-exemption.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: expected handler_id ability.static.legend-rule-exemption.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticLegendRuleExemptionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::ability.static.legend-rule-exemption.v1: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::offer_optional_mana_payment: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::offer_optional_mana_payment: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedEntwineModal926070dde54e7e0eV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_FIXED_ENTWINE_MODAL_926070DDE54E7E0E_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_FIXED_ENTWINE_MODAL_926070DDE54E7E0E_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: missing string semantic_key"))?;
    if tag_value != "074e467e-f574-4b44-b5a3-798b592a5a87:spell:front" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: expected semantic_key 074e467e-f574-4b44-b5a3-798b592a5a87:spell:front, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedEntwineModal926070dde54e7e0eV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::fixed-entwine-modal-926070dde54e7e0e-v1: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate_targets: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::reanimate_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_REANIMATE_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_REANIMATE_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::reanimate_targets: missing string op"))?;
    if tag_value != "reanimate_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::reanimate_targets: expected op reanimate_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReanimateTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::reanimate_targets: invalid spec: {err}"))
    })
}

pub fn parse_intrinsic_entry_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<IntrinsicEntryCounterSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::intrinsic_entry_counter: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::intrinsic_entry_counter: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::intrinsic_entry_counter: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_INTRINSIC_ENTRY_COUNTER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("semantic_key")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::intrinsic_entry_counter: missing string semantic_key"))?;
    if tag_value != "076584c8-ec58-4711-8f59-4839a4fa88ad:static:front:intrinsic-entry-lore" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::intrinsic_entry_counter: expected semantic_key 076584c8-ec58-4711-8f59-4839a4fa88ad:static:front:intrinsic-entry-lore, got {tag_value}"
        )));
    }
    serde_json::from_value::<IntrinsicEntryCounterSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::intrinsic_entry_counter: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_draw_0767fb65_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw0767fb65Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__0767fb65: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::draw__0767fb65: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_DRAW_0767FB65_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__0767fb65: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_DRAW_0767FB65_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::draw__0767fb65: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::draw__0767fb65: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<Draw0767fb65Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::draw__0767fb65: invalid spec: {err}"))
    })
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: missing string op"))?;
    if tag_value != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_damage_each_opponent_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageEachOpponentSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_each_opponent: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::damage_each_opponent: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_DAMAGE_EACH_OPPONENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_each_opponent: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_DAMAGE_EACH_OPPONENT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::damage_each_opponent: missing string op"))?;
    if tag_value != "damage_each_opponent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_each_opponent: expected op damage_each_opponent, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageEachOpponentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::damage_each_opponent: invalid spec: {err}"))
    })
}

pub fn parse_exile_fixed_library_tops_and_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExileFixedLibraryTopsAndCastSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_EXILE_FIXED_LIBRARY_TOPS_AND_CAST_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_EXILE_FIXED_LIBRARY_TOPS_AND_CAST_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: missing string op"))?;
    if tag_value != "exile_fixed_library_tops_and_cast" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: expected op exile_fixed_library_tops_and_cast, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExileFixedLibraryTopsAndCastSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::exile_fixed_library_tops_and_cast: invalid spec: {err}"))
    })
}

pub fn parse_damage_fixed_set_079ac521_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageFixedSet079ac521Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__079ac521: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::damage_fixed_set__079ac521: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_DAMAGE_FIXED_SET_079AC521_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__079ac521: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_DAMAGE_FIXED_SET_079AC521_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::damage_fixed_set__079ac521: missing string op"))?;
    if tag_value != "damage_fixed_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::damage_fixed_set__079ac521: expected op damage_fixed_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageFixedSet079ac521Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::damage_fixed_set__079ac521: invalid spec: {err}"))
    })
}

pub fn parse_variable_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VariableLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::variable_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::variable_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::variable_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::variable_library_selection: missing string op"))?;
    if tag_value != "variable_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::variable_library_selection: expected op variable_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<VariableLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::variable_library_selection: invalid spec: {err}"))
    })
}

pub fn parse_ability_trigger_ward_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityTriggerWardV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.trigger.ward.v1: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_47::ability.trigger.ward.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.trigger.ward.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_ABILITY_TRIGGER_WARD_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_47::ability.trigger.ward.v1: missing string handler_id"))?;
    if tag_value != "ability.trigger.ward.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::ability.trigger.ward.v1: expected handler_id ability.trigger.ward.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityTriggerWardV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_47::ability.trigger.ward.v1: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2947Spec {
    AbilityStaticAscendV1(AbilityStaticAscendV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn069862f9(ApplySourceCharacteristicsUntilEndOfTurn069862f9Spec),
    AbilityStaticFlashV1(AbilityStaticFlashV1Spec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    PrintedKeywordListV106a158c6(PrintedKeywordListV106a158c6Spec),
    CreateToken06a37f16(CreateToken06a37f16Spec),
    LoseLife(LoseLifeSpec),
    FixedImpulseAccess(FixedImpulseAccessSpec),
    PrintedKeywordListV106b1fd96(PrintedKeywordListV106b1fd96Spec),
    CreateToken06b77a80(CreateToken06b77a80Spec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ChooseOption(ChooseOptionSpec),
    PermissionActionLibraryTopVisibilityV1(PermissionActionLibraryTopVisibilityV1Spec),
    FixedNonrepeatingModal264ee1079b9f3a1eV1(FixedNonrepeatingModal264ee1079b9f3a1eV1Spec),
    Reanimate(ReanimateSpec),
    PrintedKeywordListV106cf7b77(PrintedKeywordListV106cf7b77Spec),
    ContinuousCharacteristicsFixedPublicStateV106d219ff(ContinuousCharacteristicsFixedPublicStateV106d219ffSpec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    ContinuousCharacteristicsFixedPublicStateV106d63395(ContinuousCharacteristicsFixedPublicStateV106d63395Spec),
    DamageFixedSet06db7444(DamageFixedSet06db7444Spec),
    ReturnOpposingGraveyardTargetsToOwnerHand(ReturnOpposingGraveyardTargetsToOwnerHandSpec),
    Draw06eb43af(Draw06eb43afSpec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    PrintedKeywordListV106f09e5a(PrintedKeywordListV106f09e5aSpec),
    ApplySourceCharacteristicsUntilEndOfTurn070d82db(ApplySourceCharacteristicsUntilEndOfTurn070d82dbSpec),
    PrintedKeywordListV10715167b(PrintedKeywordListV10715167bSpec),
    Untap(UntapSpec),
    PrintedKeywordListV10718ea67(PrintedKeywordListV10718ea67Spec),
    CreateToken071e15b5(CreateToken071e15b5Spec),
    CopyStackItem(CopyStackItemSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    AbilityStaticLegendRuleExemptionV1(AbilityStaticLegendRuleExemptionV1Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    FixedEntwineModal926070dde54e7e0eV1(FixedEntwineModal926070dde54e7e0eV1Spec),
    ReanimateTargets(ReanimateTargetsSpec),
    IntrinsicEntryCounter(IntrinsicEntryCounterSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    Draw0767fb65(Draw0767fb65Spec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    DamageEachOpponent(DamageEachOpponentSpec),
    ExileFixedLibraryTopsAndCast(ExileFixedLibraryTopsAndCastSpec),
    DamageFixedSet079ac521(DamageFixedSet079ac521Spec),
    VariableLibrarySelection(VariableLibrarySelectionSpec),
    AbilityTriggerWardV1(AbilityTriggerWardV1Spec),
}

pub fn dispatch_w8_bulk_2_9_47(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2947Spec>> {
    if schema_version < MIN_W8_BULK_2_9_47_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_47::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_47_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "ability.static.ascend.v1" => W8Bulk2947Spec::AbilityStaticAscendV1(parse_ability_static_ascend_v1_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__069862f9" => W8Bulk2947Spec::ApplySourceCharacteristicsUntilEndOfTurn069862f9(parse_apply_source_characteristics_until_end_of_turn_069862f9_spec(schema_version, node)?),
        "ability.static.flash.v1" => W8Bulk2947Spec::AbilityStaticFlashV1(parse_ability_static_flash_v1_spec(schema_version, node)?),
        "fixed_library_selection" => W8Bulk2947Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, node)?),
        "printed-keyword-list-v1__06a158c6" => W8Bulk2947Spec::PrintedKeywordListV106a158c6(parse_printed_keyword_list_v1_06a158c6_spec(schema_version, node)?),
        "create_token__06a37f16" => W8Bulk2947Spec::CreateToken06a37f16(parse_create_token_06a37f16_spec(schema_version, node)?),
        "lose_life" => W8Bulk2947Spec::LoseLife(parse_lose_life_spec(schema_version, node)?),
        "fixed_impulse_access" => W8Bulk2947Spec::FixedImpulseAccess(parse_fixed_impulse_access_spec(schema_version, node)?),
        "printed-keyword-list-v1__06b1fd96" => W8Bulk2947Spec::PrintedKeywordListV106b1fd96(parse_printed_keyword_list_v1_06b1fd96_spec(schema_version, node)?),
        "create_token__06b77a80" => W8Bulk2947Spec::CreateToken06b77a80(parse_create_token_06b77a80_spec(schema_version, node)?),
        "choose_cards_apnap" => W8Bulk2947Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, node)?),
        "choose_option" => W8Bulk2947Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?),
        "permission.action.library-top-visibility.v1" => W8Bulk2947Spec::PermissionActionLibraryTopVisibilityV1(parse_permission_action_library_top_visibility_v1_spec(schema_version, node)?),
        "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1" => W8Bulk2947Spec::FixedNonrepeatingModal264ee1079b9f3a1eV1(parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(schema_version, node)?),
        "reanimate" => W8Bulk2947Spec::Reanimate(parse_reanimate_spec(schema_version, node)?),
        "printed-keyword-list-v1__06cf7b77" => W8Bulk2947Spec::PrintedKeywordListV106cf7b77(parse_printed_keyword_list_v1_06cf7b77_spec(schema_version, node)?),
        "continuous.characteristics.fixed-public-state.v1__06d219ff" => W8Bulk2947Spec::ContinuousCharacteristicsFixedPublicStateV106d219ff(parse_continuous_characteristics_fixed_public_state_v1_06d219ff_spec(schema_version, node)?),
        "choose_damage_source" => W8Bulk2947Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, node)?),
        "continuous.characteristics.fixed-public-state.v1__06d63395" => W8Bulk2947Spec::ContinuousCharacteristicsFixedPublicStateV106d63395(parse_continuous_characteristics_fixed_public_state_v1_06d63395_spec(schema_version, node)?),
        "damage_fixed_set__06db7444" => W8Bulk2947Spec::DamageFixedSet06db7444(parse_damage_fixed_set_06db7444_spec(schema_version, node)?),
        "return_opposing_graveyard_targets_to_owner_hand" => W8Bulk2947Spec::ReturnOpposingGraveyardTargetsToOwnerHand(parse_return_opposing_graveyard_targets_to_owner_hand_spec(schema_version, node)?),
        "draw__06eb43af" => W8Bulk2947Spec::Draw06eb43af(parse_draw_06eb43af_spec(schema_version, node)?),
        "move_public_zone_set" => W8Bulk2947Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, node)?),
        "printed-keyword-list-v1__06f09e5a" => W8Bulk2947Spec::PrintedKeywordListV106f09e5a(parse_printed_keyword_list_v1_06f09e5a_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__070d82db" => W8Bulk2947Spec::ApplySourceCharacteristicsUntilEndOfTurn070d82db(parse_apply_source_characteristics_until_end_of_turn_070d82db_spec(schema_version, node)?),
        "printed-keyword-list-v1__0715167b" => W8Bulk2947Spec::PrintedKeywordListV10715167b(parse_printed_keyword_list_v1_0715167b_spec(schema_version, node)?),
        "untap" => W8Bulk2947Spec::Untap(parse_untap_spec(schema_version, node)?),
        "printed-keyword-list-v1__0718ea67" => W8Bulk2947Spec::PrintedKeywordListV10718ea67(parse_printed_keyword_list_v1_0718ea67_spec(schema_version, node)?),
        "create_token__071e15b5" => W8Bulk2947Spec::CreateToken071e15b5(parse_create_token_071e15b5_spec(schema_version, node)?),
        "copy_stack_item" => W8Bulk2947Spec::CopyStackItem(parse_copy_stack_item_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2947Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?),
        "modification.cast-cost.self-public.v1" => W8Bulk2947Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, node)?),
        "ability.static.legend-rule-exemption.v1" => W8Bulk2947Spec::AbilityStaticLegendRuleExemptionV1(parse_ability_static_legend_rule_exemption_v1_spec(schema_version, node)?),
        "offer_optional_mana_payment" => W8Bulk2947Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?),
        "fixed-entwine-modal-926070dde54e7e0e-v1" => W8Bulk2947Spec::FixedEntwineModal926070dde54e7e0eV1(parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(schema_version, node)?),
        "reanimate_targets" => W8Bulk2947Spec::ReanimateTargets(parse_reanimate_targets_spec(schema_version, node)?),
        "intrinsic_entry_counter" => W8Bulk2947Spec::IntrinsicEntryCounter(parse_intrinsic_entry_counter_spec(schema_version, node)?),
        "modify_stats_until_end_of_turn" => W8Bulk2947Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?),
        "draw__0767fb65" => W8Bulk2947Spec::Draw0767fb65(parse_draw_0767fb65_spec(schema_version, node)?),
        "return_graveyard_card_to_owner_hand" => W8Bulk2947Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, node)?),
        "damage_each_opponent" => W8Bulk2947Spec::DamageEachOpponent(parse_damage_each_opponent_spec(schema_version, node)?),
        "exile_fixed_library_tops_and_cast" => W8Bulk2947Spec::ExileFixedLibraryTopsAndCast(parse_exile_fixed_library_tops_and_cast_spec(schema_version, node)?),
        "damage_fixed_set__079ac521" => W8Bulk2947Spec::DamageFixedSet079ac521(parse_damage_fixed_set_079ac521_spec(schema_version, node)?),
        "variable_library_selection" => W8Bulk2947Spec::VariableLibrarySelection(parse_variable_library_selection_spec(schema_version, node)?),
        "ability.trigger.ward.v1" => W8Bulk2947Spec::AbilityTriggerWardV1(parse_ability_trigger_ward_v1_spec(schema_version, node)?),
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
        let n01 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.ascend.v1\", \"schema_version\": 1}");
        let s01 = parse_ability_static_ascend_v1_spec(6, &n01).expect("ability.static.ascend.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "ability.static.ascend.v1", &n01).expect("dispatch"), Some(W8Bulk2947Spec::AbilityStaticAscendV1(ref d)) if d == &s01));
        let n02 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [\"Flying\", \"Shroud\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 0}");
        let s02 = parse_apply_source_characteristics_until_end_of_turn_069862f9_spec(6, &n02).expect("apply_source_characteristics_until_end_of_turn__069862f9");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "apply_source_characteristics_until_end_of_turn__069862f9", &n02).expect("dispatch"), Some(W8Bulk2947Spec::ApplySourceCharacteristicsUntilEndOfTurn069862f9(ref d)) if d == &s02));
        let n03 = sample_payload("{\"event\": \"cast.permission\", \"handler_id\": \"ability.static.flash.v1\", \"permission\": {\"schema_version\": 1, \"scope\": \"this_face\", \"timing\": \"instant\"}, \"schema_version\": 1}");
        let s03 = parse_ability_static_flash_v1_spec(6, &n03).expect("ability.static.flash.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "ability.static.flash.v1", &n03).expect("dispatch"), Some(W8Bulk2947Spec::AbilityStaticFlashV1(ref d)) if d == &s03));
        let n04 = sample_payload("{\"look_count\": 3, \"maximum\": 3, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\"], \"zones\": [\"library\"]}]], \"public_reveal\": true, \"remainder_destination\": \"graveyard\", \"remainder_order\": \"chosen\", \"selected_reveal\": false, \"selection_policy\": \"all_matching\"}");
        let s04 = parse_fixed_library_selection_spec(6, &n04).expect("fixed_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "fixed_library_selection", &n04).expect("dispatch"), Some(W8Bulk2947Spec::FixedLibrarySelection(ref d)) if d == &s04));
        let n05 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Phantasmal Forces \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"471d24191e2f1d0293987a9d86ea0a9871172ccb048d5796efb56efe66e641bf\", \"source_oracle_hash\": \"ad26a510201781b4a9fcfd796a467b65322b0896e9d94110f0376d811561324d\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"06a158c6-7e36-49f8-a8e0-a7b7df5fd7ed:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s05 = parse_printed_keyword_list_v1_06a158c6_spec(6, &n05).expect("printed-keyword-list-v1__06a158c6");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__06a158c6", &n05).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV106a158c6(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"characteristics\": {\"colors\": [\"B\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Bat\"}, \"controller\": \"$controller\", \"name\": \"Bat Token\", \"op\": \"create_token\", \"quantity\": 2, \"tapped\": true}");
        let s06 = parse_create_token_06a37f16_spec(6, &n06).expect("create_token__06a37f16");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "create_token__06a37f16", &n06).expect("dispatch"), Some(W8Bulk2947Spec::CreateToken06a37f16(ref d)) if d == &s06));
        let n07 = sample_payload("{\"amount\": 1, \"op\": \"lose_life\", \"player\": \"$target.0\"}");
        let s07 = parse_lose_life_spec(6, &n07).expect("lose_life");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "lose_life", &n07).expect("dispatch"), Some(W8Bulk2947Spec::LoseLife(ref d)) if d == &s07));
        let n08 = sample_payload("{\"count\": 1, \"duration\": \"until_end_of_turn\", \"op\": \"fixed_impulse_access\", \"player\": \"$target.0\", \"schema_version\": 3}");
        let s08 = parse_fixed_impulse_access_spec(6, &n08).expect("fixed_impulse_access");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "fixed_impulse_access", &n08).expect("dispatch"), Some(W8Bulk2947Spec::FixedImpulseAccess(ref d)) if d == &s08));
        let n09 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"damage.result.lifelink\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Tithe Drinker \u{2014} Lifelink (Damage dealt by this creature also causes you to gain that much life.)\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"lifelink\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f3b80c6f4fe4f9c982214bb45e29814858d736d89c23c9754282f67b6f19785e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"4eca4ee51bcc4447bbe34c042ded2e604ed3c4a2b5617c833ee883eb82776220\", \"source_oracle_hash\": \"601d1977939da75a6c314f1cb50a1414fe30c32ba70b30555e32e653816b8837\", \"source_rulings_hash\": \"58a2f3ce4fecfcce93a34573a71b393bf47fb4d37b6d158499ce8118706879c7\", \"source_span\": {\"end\": 80, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"06b1fd96-a3ad-4ebd-9ea4-b3cfb4c9c43d:static:front:n1\", \"source_span\": {\"end\": 80, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f3b80c6f4fe4f9c982214bb45e29814858d736d89c23c9754282f67b6f19785e\", \"profile\": \"commander_review\", \"reachable\": [\"damage.amount.positive\", \"damage.result.lifelink\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"damage.result.lifelink\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s09 = parse_printed_keyword_list_v1_06b1fd96_spec(6, &n09).expect("printed-keyword-list-v1__06b1fd96");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__06b1fd96", &n09).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV106b1fd96(ref d)) if d == &s09));
        let n10 = sample_payload("{\"characteristics\": {\"colors\": [\"R\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"5\", \"toughness\": \"5\", \"type_line\": \"Token Creature \u{2014} Dragon\"}, \"controller\": \"$controller\", \"name\": \"Dragon Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s10 = parse_create_token_06b77a80_spec(6, &n10).expect("create_token__06b77a80");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "create_token__06b77a80", &n10).expect("dispatch"), Some(W8Bulk2947Spec::CreateToken06b77a80(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"op\": \"choose_cards_apnap\", \"players\": \"opponents\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\", \"planeswalker\"], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to sacrifice.\", \"then\": \"sacrifice\", \"zone\": \"battlefield\"}");
        let s11 = parse_choose_cards_apnap_spec(6, &n11).expect("choose_cards_apnap");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "choose_cards_apnap", &n11).expect("dispatch"), Some(W8Bulk2947Spec::ChooseCardsApnap(ref d)) if d == &s11));
        let n12 = sample_payload("{\"op\": \"choose_option\", \"options\": [{\"id\": \"W\", \"label\": \"White\"}, {\"id\": \"U\", \"label\": \"Blue\"}, {\"id\": \"B\", \"label\": \"Black\"}, {\"id\": \"R\", \"label\": \"Red\"}, {\"id\": \"G\", \"label\": \"Green\"}], \"player\": \"$target.current_controller.0\", \"prompt\": \"Choose a protection color.\", \"then_by_choice\": {\"B\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"B\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"G\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"G\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"R\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"R\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"U\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"U\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"W\": [{\"ability_fragment\": {\"kind\": \"protection\", \"value\": {\"quality\": \"W\", \"quality_kind\": \"color\", \"schema_version\": 1}}, \"card\": \"$target.0\", \"keyword\": \"Protection\", \"op\": \"grant_keyword_until_end_of_turn\"}]}}");
        let s12 = parse_choose_option_spec(6, &n12).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "choose_option", &n12).expect("dispatch"), Some(W8Bulk2947Spec::ChooseOption(ref d)) if d == &s12));
        let n13 = sample_payload("{\"event\": \"action.permission\", \"handler_id\": \"permission.action.library-top-visibility.v1\", \"schema_version\": 1, \"scope\": \"controller\", \"visibility\": \"controller\"}");
        let s13 = parse_permission_action_library_top_visibility_v1_spec(6, &n13).expect("permission.action.library-top-visibility.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "permission.action.library-top-visibility.v1", &n13).expect("dispatch"), Some(W8Bulk2947Spec::PermissionActionLibraryTopVisibilityV1(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"combat.attack.haste\", \"combat.damage.assignment.trample\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"counter.producer.fixed_effect\", \"damage.amount.positive\", \"damage.result.multitype_permanent\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"mana.activated.restricted_fixed_output\", \"resolution.effect_sequence.fixed_target\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"choices\": [], \"continuous_effects\": [{\"effect_nodes\": []}], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Arbalest Engineers \u{2014} When this creature enters, choose one \u{2014}\\n\u{2022} This creature deals 1 damage to any target.\\n\u{2022} Put a +1/+1 counter on target creature. It gains trample and haste until end of turn.\\n\u{2022} Create a tapped Powerstone token. (It's an artifact with \\\"{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.\\\")\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"groups\": [{\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"id\": \"mode_1_target_1\", \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}], \"mechanics\": [\"cr-120-damage\", \"cr-115-targets\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"card\": \"$target.0\", \"keyword\": \"Trample\", \"op\": \"grant_keyword_until_end_of_turn\"}, {\"card\": \"$target.0\", \"keyword\": \"Haste\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"fixed-target-effect-sequence\", \"cr-115-targets\", \"cr-122-counters\", \"cr-611-continuous-effects\", \"trample\", \"haste\"]}, \"mode_id\": \"mode_2\"}, {\"definition\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_colorless_restricted_v1\", \"display_text\": \"{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Powerstone\"}, \"controller\": \"$controller\", \"name\": \"Powerstone Token\", \"op\": \"create_token\", \"quantity\": 1, \"tapped\": true}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}, \"mode_id\": \"mode_3\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"trigger-event-normalized-zone-change\", \"fixed-nonrepeating-modal\", \"cr-120-damage\", \"cr-115-targets\", \"fixed-target-effect-sequence\", \"cr-122-counters\", \"cr-611-continuous-effects\", \"trample\", \"haste\", \"cr-111-tokens\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"6768dc9a8df65357806f1cae0e162eb472b304bb362b192c3e5f5922fa2b6bc5\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"32075659baf703f6cab91d65097b99a31a5a6bf40ee05bc78e2b3d2613052e20\", \"source_oracle_hash\": \"3473589a2835ab190f69678540e3378fb0557411122fd82f7743fb3817078cc3\", \"source_rulings_hash\": \"d5ae7b8d1d2c12783b6423737e77f2b750c33a09b04e8986e1480e788fbbe490\", \"source_span\": {\"end\": 303, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-nonrepeating-modal-264ee1079b9f3a1e-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-nonrepeating-modal-264ee1079b9f3a1e-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"06bea0b2-1d0f-4d64-a13e-723d08042e83:trigger:front:n1\", \"source_span\": {\"end\": 303, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"amount\": 1, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}], \"groups\": [{\"categories\": [\"player\", \"permanent\"], \"count\": 1, \"id\": \"mode_1_target_1\", \"predicate\": \"damageable\", \"zones\": [\"player\", \"battlefield\"]}], \"mechanics\": [\"cr-120-damage\", \"cr-115-targets\"]}, \"mode_2\": {\"effects\": [{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}, {\"card\": \"$target.0\", \"keyword\": \"Trample\", \"op\": \"grant_keyword_until_end_of_turn\"}, {\"card\": \"$target.0\", \"keyword\": \"Haste\", \"op\": \"grant_keyword_until_end_of_turn\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"fixed-target-effect-sequence\", \"cr-115-targets\", \"cr-122-counters\", \"cr-611-continuous-effects\", \"trample\", \"haste\"]}, \"mode_3\": {\"effects\": [{\"characteristics\": {\"activated_ability_profile\": \"tap_colorless_restricted_v1\", \"display_text\": \"{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Powerstone\"}, \"controller\": \"$controller\", \"name\": \"Powerstone Token\", \"op\": \"create_token\", \"quantity\": 1, \"tapped\": true}], \"groups\": [], \"mechanics\": [\"cr-111-tokens\"]}}}, \"timing_permissions\": {\"event\": \"permanent.enter.self\"}, \"triggers\": [{\"condition\": null, \"effect_nodes\": [], \"event\": \"permanent.enter.self\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"6768dc9a8df65357806f1cae0e162eb472b304bb362b192c3e5f5922fa2b6bc5\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"combat.attack.haste\", \"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"counter.placement.quantity_replacement\", \"counter.producer.fixed_effect\", \"counter.removal.rule_generated\", \"damage.amount.positive\", \"damage.result.battle_defense\", \"damage.result.creature_mark\", \"damage.result.multitype_permanent\", \"damage.result.planeswalker_loyalty\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"mana.activated.restricted_fixed_output\", \"resolution.effect_sequence.fixed_target\", \"state_query.permanent.public_state_predicate\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.tap_untap_cost.haste\", \"choice.modal.fixed_nonrepeating\", \"combat.attack.haste\", \"combat.damage.assignment.trample\", \"continuous.resolution.fixed_characteristics_until_end_of_turn\", \"counter.producer.fixed_effect\", \"damage.amount.positive\", \"damage.result.multitype_permanent\", \"damage.result.player_life\", \"damage.source.stack_current_or_lki\", \"mana.activated.restricted_fixed_output\", \"resolution.effect_sequence.fixed_target\", \"target.public.player_or_damageable_permanent\", \"target.revalidate_resolution\", \"token.creation.fixed_definition\", \"trigger.event.normalized_zone_change\", \"trigger.placement.apnap\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s14 = parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(6, &n14).expect("fixed-nonrepeating-modal-264ee1079b9f3a1e-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1", &n14).expect("dispatch"), Some(W8Bulk2947Spec::FixedNonrepeatingModal264ee1079b9f3a1eV1(ref d)) if d == &s14));
        let n15 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}");
        let s15 = parse_reanimate_spec(6, &n15).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "reanimate", &n15).expect("dispatch"), Some(W8Bulk2947Spec::Reanimate(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.menace\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Bothersome Quasit \u{2014} Menace\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"menace\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"aae5ba51fd7bd1b781aafb20a37d074e59bf526432ff8bb2fd9850460f9825cf\", \"source_oracle_hash\": \"8cb7c05e69d102aebb5ee9859d19f0b635f62fa5e732697bf5aa2d3f9f7d7630\", \"source_rulings_hash\": \"6a7ee0814602926ff850feb2e9675a025a67bf941d2733100118e38919b526de\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"06cf7b77-ffd7-4192-903e-19bd06887ba1:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"0e4f2a7e4aede910929ce03ed2993f816961cb5ca1401ef6713f65390c88c43e\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.menace\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.menace\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s16 = parse_printed_keyword_list_v1_06cf7b77_spec(6, &n16).expect("printed-keyword-list-v1__06cf7b77");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__06cf7b77", &n16).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV106cf7b77(ref d)) if d == &s16));
        let n17 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Lifelink\"], \"power\": 0, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 3, \"counter_name\": null, \"kind\": \"opponent_poison_counter_at_least\", \"schema_version\": 1}, \"target\": {\"exclude_source\": false, \"kind\": \"fixed_query\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [\"toxic\"], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\", \"types_all\": []}}");
        let s17 = parse_continuous_characteristics_fixed_public_state_v1_06d219ff_spec(6, &n17).expect("continuous.characteristics.fixed-public-state.v1__06d219ff");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "continuous.characteristics.fixed-public-state.v1__06d219ff", &n17).expect("dispatch"), Some(W8Bulk2947Spec::ContinuousCharacteristicsFixedPublicStateV106d219ff(ref d)) if d == &s17));
        let n18 = sample_payload("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"all\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$controller\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}");
        let s18 = parse_choose_damage_source_spec(6, &n18).expect("choose_damage_source");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "choose_damage_source", &n18).expect("dispatch"), Some(W8Bulk2947Spec::ChooseDamageSource(ref d)) if d == &s18));
        let n19 = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Deathtouch\", \"Lifelink\"], \"power\": 2, \"toughness\": 0}, \"recipient\": {\"role\": \"unique_creature\", \"schema_version\": 1}, \"schema_version\": 1, \"source_condition\": {\"amount\": null, \"counter_name\": null, \"kind\": \"all\", \"schema_version\": 6, \"terms\": [{\"amount\": 1, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, {\"amount\": 1, \"counter_name\": null, \"kind\": \"query_count_at_most\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 2}]}, \"target\": {\"exclude_source\": false, \"kind\": \"fixed_query\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\", \"types_all\": []}}");
        let s19 = parse_continuous_characteristics_fixed_public_state_v1_06d63395_spec(6, &n19).expect("continuous.characteristics.fixed-public-state.v1__06d63395");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "continuous.characteristics.fixed-public-state.v1__06d63395", &n19).expect("dispatch"), Some(W8Bulk2947Spec::ContinuousCharacteristicsFixedPublicStateV106d63395(ref d)) if d == &s19));
        let n20 = sample_payload("{\"amount\": 5, \"fixed_target_controller_damage\": {\"controller_amount\": 3, \"schema_version\": 1, \"target_amount\": 2}, \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s20 = parse_damage_fixed_set_06db7444_spec(6, &n20).expect("damage_fixed_set__06db7444");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "damage_fixed_set__06db7444", &n20).expect("dispatch"), Some(W8Bulk2947Spec::DamageFixedSet06db7444(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"cards\": \"$target_group.clause_0\", \"maximum_targets\": 3, \"op\": \"return_opposing_graveyard_targets_to_owner_hand\"}");
        let s21 = parse_return_opposing_graveyard_targets_to_owner_hand_spec(6, &n21).expect("return_opposing_graveyard_targets_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "return_opposing_graveyard_targets_to_owner_hand", &n21).expect("dispatch"), Some(W8Bulk2947Spec::ReturnOpposingGraveyardTargetsToOwnerHand(ref d)) if d == &s21));
        let n22 = sample_payload("{\"count\": {\"amount\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"kind\": \"target_player_public_query_amount\", \"schema_version\": 3, \"target_index\": 0}, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s22 = parse_draw_06eb43af_spec(6, &n22).expect("draw__06eb43af");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "draw__06eb43af", &n22).expect("dispatch"), Some(W8Bulk2947Spec::Draw06eb43af(ref d)) if d == &s22));
        let n23 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"battlefield\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"counter_absence\": {\"counter_name\": \"+1/+1\"}}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"relation_axis\": \"controller\", \"schema_version\": 1, \"seat_relation\": \"any\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s23 = parse_move_public_zone_set_spec(6, &n23).expect("move_public_zone_set");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "move_public_zone_set", &n23).expect("dispatch"), Some(W8Bulk2947Spec::MovePublicZoneSet(ref d)) if d == &s23));
        let n24 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Aetherstorm Roc \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"da61056bf1c8d33fa8886169d0a702c4a6d6dd8d1bfca77dd379b7779983a4bc\", \"source_oracle_hash\": \"51750a1f2ba823808f2e953f4b81d7f4c1d11a8aef100bbea39b6bb73c0dfc32\", \"source_rulings_hash\": \"f72f37129d73465c06c32c3731061f914792996d28e8a351cc2b779ea019ae94\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"06f09e5a-5cfb-437f-9dd1-1682d71f4e7f:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s24 = parse_printed_keyword_list_v1_06f09e5a_spec(6, &n24).expect("printed-keyword-list-v1__06f09e5a");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__06f09e5a", &n24).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV106f09e5a(ref d)) if d == &s24));
        let n25 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [], \"maximum_targets\": 2, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": -1, \"schema_version\": 6, \"toughness\": -1}");
        let s25 = parse_apply_source_characteristics_until_end_of_turn_070d82db_spec(6, &n25).expect("apply_source_characteristics_until_end_of_turn__070d82db");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "apply_source_characteristics_until_end_of_turn__070d82db", &n25).expect("dispatch"), Some(W8Bulk2947Spec::ApplySourceCharacteristicsUntilEndOfTurn070d82db(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"combat.block.flying\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Rakdos Drake \u{2014} Flying\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"flying\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"2c539d9ea09dca9406385407091f6a9e3981dd480fa768de63530b4d8dfc7aa3\", \"source_oracle_hash\": \"181471c60c2f3110483581ffec69449e4c855cf3af0bfbabb9477e2a4b1e2ecb\", \"source_rulings_hash\": \"4745056f62be00e28edfced974a68dba085b270a097455324c9f147f15154af2\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0715167b-00b1-45a4-94a0-60d4097a1428:static:front:n1\", \"source_span\": {\"end\": 6, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"a06115f5e450f5d538eacee4374601a6281a254ae04a2c62475b78c7ca75a217\", \"profile\": \"commander_review\", \"reachable\": [\"combat.block.flying\", \"combat.block.reach\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"combat.block.flying\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s26 = parse_printed_keyword_list_v1_0715167b_spec(6, &n26).expect("printed-keyword-list-v1__0715167b");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__0715167b", &n26).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV10715167b(ref d)) if d == &s26));
        let n27 = sample_payload("{\"card\": \"$target.0\", \"op\": \"untap\"}");
        let s27 = parse_untap_spec(6, &n27).expect("untap");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "untap", &n27).expect("dispatch"), Some(W8Bulk2947Spec::Untap(ref d)) if d == &s27));
        let n28 = sample_payload("{\"ability_id\": \"static:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.trample\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Sunrise Cavalier \u{2014} Trample, haste\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"activated_ability\", \"trample\", \"haste\"], \"destination\": null, \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"68ec3b8487301f0e9071ea0e99884abca67c6f12e748b7673073d29fab3042da\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"6b4a8beef22ecdd479c6c640109510116b5e26cd2c6cf709bcb4271448c5b6af\", \"source_oracle_hash\": \"737199a800f098c821bb0dcfd408aa9fe9e2798ccb6060f76de21a432bffb4d9\", \"source_rulings_hash\": \"328e3d1c9ec10e7a6cdeb21414857e35d18d5f9db27fcf6bde55c6b5a99dc0ce\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"template_id\": \"printed-keyword-list-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:printed-keyword-list-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"0718ea67-ced3-46bc-9164-8841e6bd73ae:static:front:n1\", \"source_span\": {\"end\": 14, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"continuous\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"68ec3b8487301f0e9071ea0e99884abca67c6f12e748b7673073d29fab3042da\", \"profile\": \"commander_review\", \"reachable\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.canonical\", \"combat.damage.assignment.deathtouch\", \"combat.damage.assignment.trample\", \"combat.damage.participation.strike_steps\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"activation.tap_untap_cost.haste\", \"combat.attack.haste\", \"combat.damage.assignment.trample\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s28 = parse_printed_keyword_list_v1_0718ea67_spec(6, &n28).expect("printed-keyword-list-v1__0718ea67");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "printed-keyword-list-v1__0718ea67", &n28).expect("dispatch"), Some(W8Bulk2947Spec::PrintedKeywordListV10718ea67(ref d)) if d == &s28));
        let n29 = sample_payload("{\"characteristics\": {\"colors\": [\"G\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Saproling\"}, \"controller\": \"$controller\", \"name\": \"Saproling Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s29 = parse_create_token_071e15b5_spec(6, &n29).expect("create_token__071e15b5");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "create_token__071e15b5", &n29).expect("dispatch"), Some(W8Bulk2947Spec::CreateToken071e15b5(ref d)) if d == &s29));
        let n30 = sample_payload("{\"op\": \"copy_stack_item\", \"stack\": \"$target.0\"}");
        let s30 = parse_copy_stack_item_spec(6, &n30).expect("copy_stack_item");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "copy_stack_item", &n30).expect("dispatch"), Some(W8Bulk2947Spec::CopyStackItem(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"cost_text\": \"{T}\", \"effect_text\": \"Add {C}.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 1, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}: Add {C}.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s31 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n31).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "ability.activated.mana.fixed-output.v1", &n31).expect("dispatch"), Some(W8Bulk2947Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s31));
        let n32 = sample_payload("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.self-public.v1\", \"reduction\": {\"schema_version\": 1, \"terms\": [{\"metric\": {\"color\": null, \"kind\": \"object_count\", \"maximum\": null, \"minimum\": null, \"queries\": [{\"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"cave\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, {\"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"cave\"], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}], \"require_all\": false, \"schema_version\": 1, \"turn_fact\": null}, \"reduction\": {\"GENERIC\": 1}, \"schema_version\": 1}]}, \"schema_version\": 1}");
        let s32 = parse_modification_cast_cost_self_public_v1_spec(6, &n32).expect("modification.cast-cost.self-public.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "modification.cast-cost.self-public.v1", &n32).expect("dispatch"), Some(W8Bulk2947Spec::ModificationCastCostSelfPublicV1(ref d)) if d == &s32));
        let n33 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"legend_rule_exemption\", \"value\": {\"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": true, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller\"}}, \"handler_id\": \"ability.static.legend-rule-exemption.v1\", \"schema_version\": 1}");
        let s33 = parse_ability_static_legend_rule_exemption_v1_spec(6, &n33).expect("ability.static.legend-rule-exemption.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "ability.static.legend-rule-exemption.v1", &n33).expect("dispatch"), Some(W8Bulk2947Spec::AbilityStaticLegendRuleExemptionV1(ref d)) if d == &s33));
        let n34 = sample_payload("{\"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"discard\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$controller\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}");
        let s34 = parse_offer_optional_mana_payment_spec(6, &n34).expect("offer_optional_mana_payment");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "offer_optional_mana_payment", &n34).expect("dispatch"), Some(W8Bulk2947Spec::OfferOptionalManaPayment(ref d)) if d == &s34));
        let n35 = sample_payload("{\"ability_id\": \"spell:front\", \"active_zones\": [\"stack\"], \"capability_dependencies\": [\"casting.additional_cost.entwine_fixed_modes\", \"choice.modal.fixed_nonrepeating\", \"permanent.destroy.effect\", \"target.revalidate_resolution\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": {\"entwine\": {\"mana\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 3, \"R\": 1, \"U\": 0, \"W\": 0}, \"mode_ids\": [\"mode_1\", \"mode_2\"], \"schema_version\": 1}}, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"spell\", \"label\": \"Rain of Rust\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_1_target_1\", \"types_any\": [\"artifact\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"spell_resolution\", \"fixed-nonrepeating-modal\", \"destroy\", \"cr-115-targets\", \"fixed-entwine-mode-costs\"], \"destination\": \"graveyard\", \"event_condition\": null, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"6be5a40cbf577ca5804a4ae7d4532bfcd506ab6721e5eba28d3fafb0737073b9\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"2303c7e33c78bcff2bb9e207626d7d027fdf520d2f9edaa9635e91100c05047b\", \"source_oracle_hash\": \"ce4631fb19e74ea4a9e175ea9bbb168f96c2471e614d74dc4037d9740ce3e8ec\", \"source_rulings_hash\": \"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\", \"source_span\": {\"end\": 120, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-entwine-modal-926070dde54e7e0e-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-entwine-modal-926070dde54e7e0e-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"074e467e-f574-4b44-b5a3-798b592a5a87:spell:front\", \"source_span\": {\"end\": 120, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 2, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_1_target_1\", \"types_any\": [\"artifact\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\"]}, \"mode_2\": {\"effects\": [{\"card\": \"$target.0\", \"op\": \"destroy\"}], \"groups\": [{\"categories\": [\"permanent\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}], \"mechanics\": [\"destroy\", \"cr-115-targets\"]}}}, \"timing_permissions\": {\"event\": \"resolve\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"6be5a40cbf577ca5804a4ae7d4532bfcd506ab6721e5eba28d3fafb0737073b9\", \"profile\": \"commander_review\", \"reachable\": [\"casting.additional_cost.entwine_fixed_modes\", \"choice.modal.fixed_nonrepeating\", \"permanent.destroy.effect\", \"target.revalidate_resolution\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"casting.additional_cost.entwine_fixed_modes\", \"choice.modal.fixed_nonrepeating\", \"permanent.destroy.effect\", \"target.revalidate_resolution\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s35 = parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(6, &n35).expect("fixed-entwine-modal-926070dde54e7e0e-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "fixed-entwine-modal-926070dde54e7e0e-v1", &n35).expect("dispatch"), Some(W8Bulk2947Spec::FixedEntwineModal926070dde54e7e0eV1(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"battlefield_controller\": \"actor\", \"battlefield_tapped\": false, \"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"reanimate_targets\", \"schema_version\": 1}");
        let s36 = parse_reanimate_targets_spec(6, &n36).expect("reanimate_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "reanimate_targets", &n36).expect("dispatch"), Some(W8Bulk2947Spec::ReanimateTargets(ref d)) if d == &s36));
        let n37 = sample_payload("{\"ability_id\": \"static:front:intrinsic-entry-lore\", \"active_zones\": [\"all\"], \"capability_dependencies\": [\"counter.producer.saga_lore\", \"state_based.saga_final_chapter\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"static\", \"label\": \"Battle at the Helvault \u{2014} intrinsic lore entry counters\", \"linked_ability_ids\": [], \"modes\": [], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_card_form_rule\", \"intrinsic_entry_counter\", \"saga_entry_counter\"], \"destination\": null, \"event_condition\": {\"card_form_rule\": {\"amount\": 1, \"counter_name\": \"lore\", \"kind\": \"intrinsic_entry_counter\", \"required_type\": \"saga\", \"rule_id\": \"714.3a\"}}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"card-form-rule-compiler-v3\", \"capability_closure_fingerprint\": \"b9a56f1b75d27b9a33c7f0092923ec9f21823f1f0689674a96a7983965e4d353\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"card_form_descriptor\": {\"amount\": 1, \"counter_name\": \"lore\", \"kind\": \"intrinsic_entry_counter\", \"required_type\": \"saga\", \"rule_id\": \"714.3a\"}, \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"source_kind\": \"type_line\", \"source_oracle_hash\": \"9d216ffccf6c34c06bf1b89aa9af3028a3d3324dea45d5cee817eda8fa2f8bb3\", \"source_rulings_hash\": \"6424066e9231f8e0b49f5bfe9768022d9c01e35593502e92eb236a340dbb2e0d\", \"source_span\": {\"end\": 18, \"line\": 1, \"start\": 0}, \"template_id\": \"intrinsic_entry_counter\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"card_form_rule:intrinsic_entry_counter\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"076584c8-ec58-4711-8f59-4839a4fa88ad:static:front:intrinsic-entry-lore\", \"source_span\": {\"end\": 18, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": null, \"timing_permissions\": {\"event\": \"intrinsic_entry\"}, \"triggers\": [], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"b9a56f1b75d27b9a33c7f0092923ec9f21823f1f0689674a96a7983965e4d353\", \"profile\": \"commander_review\", \"reachable\": [\"counter.placement.quantity_replacement\", \"counter.producer.saga_lore\", \"state_based.saga_final_chapter\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"counter.producer.saga_lore\", \"state_based.saga_final_chapter\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s37 = parse_intrinsic_entry_counter_spec(6, &n37).expect("intrinsic_entry_counter");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "intrinsic_entry_counter", &n37).expect("dispatch"), Some(W8Bulk2947Spec::IntrinsicEntryCounter(ref d)) if d == &s37));
        let n38 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"toughness\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}");
        let s38 = parse_modify_stats_until_end_of_turn_spec(6, &n38).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "modify_stats_until_end_of_turn", &n38).expect("dispatch"), Some(W8Bulk2947Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s38));
        let n39 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s39 = parse_draw_0767fb65_spec(6, &n39).expect("draw__0767fb65");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "draw__0767fb65", &n39).expect("dispatch"), Some(W8Bulk2947Spec::Draw0767fb65(ref d)) if d == &s39));
        let n40 = sample_payload("{\"card\": \"$target.0\", \"graveyard_return_subtype_draw\": {\"schema_version\": 115, \"subtype\": \"zombie\"}, \"op\": \"return_graveyard_card_to_owner_hand\"}");
        let s40 = parse_return_graveyard_card_to_owner_hand_spec(6, &n40).expect("return_graveyard_card_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "return_graveyard_card_to_owner_hand", &n40).expect("dispatch"), Some(W8Bulk2947Spec::ReturnGraveyardCardToOwnerHand(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"amount\": 3, \"op\": \"damage_each_opponent\", \"source\": \"$source\"}");
        let s41 = parse_damage_each_opponent_spec(6, &n41).expect("damage_each_opponent");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "damage_each_opponent", &n41).expect("dispatch"), Some(W8Bulk2947Spec::DamageEachOpponent(ref d)) if d == &s41));
        let n42 = sample_payload("{\"decline\": null, \"op\": \"exile_fixed_library_tops_and_cast\", \"player\": \"$controller\", \"schema_version\": 1, \"scope\": \"each_library\", \"supplier\": null}");
        let s42 = parse_exile_fixed_library_tops_and_cast_spec(6, &n42).expect("exile_fixed_library_tops_and_cast");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "exile_fixed_library_tops_and_cast", &n42).expect("dispatch"), Some(W8Bulk2947Spec::ExileFixedLibraryTopsAndCast(ref d)) if d == &s42));
        let n43 = sample_payload("{\"amount\": 1, \"groups\": [{\"controller_relation\": \"opponents\", \"kind\": \"permanents\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}");
        let s43 = parse_damage_fixed_set_079ac521_spec(6, &n43).expect("damage_fixed_set__079ac521");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "damage_fixed_set__079ac521", &n43).expect("dispatch"), Some(W8Bulk2947Spec::DamageFixedSet079ac521(ref d)) if d == &s43));
        let n44 = sample_payload("{\"look_count\": {\"binding_id\": \"front:front:n1:x:4bb7d6aad632cf531b332b5b\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_basic_land_types\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"maximum\": 1, \"minimum\": 1, \"op\": \"variable_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [], \"public_reveal\": false, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"schema_version\": 1, \"selected_reveal\": false, \"selection_policy\": \"fixed_any\"}");
        let s44 = parse_variable_library_selection_spec(6, &n44).expect("variable_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "variable_library_selection", &n44).expect("dispatch"), Some(W8Bulk2947Spec::VariableLibrarySelection(ref d)) if d == &s44));
        let n45 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"ward\", \"value\": {\"generic_cost\": 2, \"schema_version\": 1}}, \"handler_id\": \"ability.trigger.ward.v1\", \"schema_version\": 1}");
        let s45 = parse_ability_trigger_ward_v1_spec(6, &n45).expect("ability.trigger.ward.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_47(6, "ability.trigger.ward.v1", &n45).expect("dispatch"), Some(W8Bulk2947Spec::AbilityTriggerWardV1(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.ascend.v1\", \"schema_version\": 1}");
        assert!(parse_ability_static_ascend_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_47(5, "ability.static.ascend.v1", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_ability_static_ascend_v1_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("event");
        assert!(parse_ability_static_ascend_v1_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_ability_static_ascend_v1_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_47(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
