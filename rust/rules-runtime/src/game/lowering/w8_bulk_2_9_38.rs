//! W8_HOOKLIST:
//! Additive Wave 8Z-10 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 38)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `e` or `f`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8z_10_bulk_2_9_38.json`).
//!
//! Covered families (45 total):
//!  1. `search` (`SearchSpec`) — Topiary Stomper (e3fc10d2-2733-4265-8275-112c285fd11a)
//!  2. `draw_each_player` (`DrawEachPlayerSpec`) — Bounty Board (e40c66cf-0a4a-4833-98bf-c685d35b9309)
//!  3. `offer_optional_effect` (`OfferOptionalEffectSpec`) — Loch Dragon (e40d47cf-6232-41ec-8865-d12a335dfcee)
//!  4. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) — Shiv's Embrace (e41162bf-1a4f-4e69-870a-faf9836c56d5)
//!  5. `apply_if_public_condition__e4125377` (`ApplyIfPublicConditionE4125377Spec`) — Approach of the Second Sun (e4125377-34c0-4b54-bdf8-4e88f5d24565)
//!  6. `place_counters_on_set` (`PlaceCountersOnSetSpec`) — Satsuki, the Living Lore (e41be9ad-3717-4f25-a8e0-c9947a2a0227)
//!  7. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) — Aquatic Incursion (e4212b05-d397-49fb-af8b-9e52a60e6d1e)
//!  8. `self_zone_move__e4275202` (`SelfZoneMoveE4275202Spec`) — Poxwalkers (e4275202-4960-4cde-b941-27be8163ad6e)
//!  9. `move_public_zone_set` (`MovePublicZoneSetSpec`) — Coastal Breach (e42b6bd7-8fdf-4452-85cc-9aed790ff682)
//! 10. `apply_source_characteristics_until_end_of_turn__e42cd4da` (`ApplySourceCharacteristicsUntilEndOfTurnE42cd4daSpec`) — Tandem Tactics (e42cd4da-f049-4304-a16f-911769985e6c)
//! 11. `lose_life__e42d087e` (`LoseLifeE42d087eSpec`) — Numbing Dose (e42d087e-c999-4f9a-bdc5-4327e8ce94b6)
//! 12. `life__e43055c7` (`LifeE43055c7Spec`) — Wall of Hope (e43055c7-2245-4544-b0b4-ee30dc1ebf14)
//! 13. `apply_source_characteristics_until_end_of_turn__e43400fe` (`ApplySourceCharacteristicsUntilEndOfTurnE43400feSpec`) — Jaded Analyst (e43400fe-3df5-4942-abc3-b9bba34fc7cd)
//! 14. `earthbend_land` (`EarthbendLandSpec`) — Earth Kingdom General (e43c31ee-1bac-4f96-8b74-334b3238ab73)
//! 15. `life__e43e06fb` (`LifeE43e06fbSpec`) — Phantom Nishoba (e43e06fb-52b7-4f38-8fac-f31973b043f7)
//! 16. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) — Temur Devotee (e444f072-ce24-4fd1-99eb-d20d12bc119a)
//! 17. `continuous.ability.hand-zone-cycling-grant.v1` (`ContinuousAbilityHandZoneCyclingGrantV1Spec`) — Rhet-Tomb Mystic (e445825a-e70e-4796-99be-4a7c4080b8cc)
//! 18. `apply_source_characteristics_until_end_of_turn__e447f7cc` (`ApplySourceCharacteristicsUntilEndOfTurnE447f7ccSpec`) — Ghosthelm Courier (e447f7cc-4cdc-4a79-8058-8c1f1224d357)
//! 19. `exile_permanent__e4508afd` (`ExilePermanentE4508afdSpec`) — Banish from Edoras (e4508afd-7cc3-4176-8291-cfc2c155ac11)
//! 20. `modify_all_matching_permanents_until_end_of_turn__e45a1626` (`ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626Spec`) — Kjeldoran War Cry (e45a1626-d659-4eda-bc6b-bd8119ce7386)
//! 21. `ascend__e45a1c99` (`AscendE45a1c99Spec`) — Pride of Conquerors (e45a1c99-a020-49ab-8971-35c6bcd096c8)
//! 22. `rage_extractor_phyrexian_cast_burn` (`RageExtractorPhyrexianCastBurnSpec`) — Rage Extractor (e45f0a12-e1ca-432f-a208-9359dd18513d)
//! 23. `apply_source_characteristics_until_end_of_turn__e461ef8d` (`ApplySourceCharacteristicsUntilEndOfTurnE461ef8dSpec`) — Bill the Pony (e461ef8d-59ca-440a-8773-da1de3b6b195)
//! 24. `permission.action.source-graveyard-permanent-types.v1` (`PermissionActionSourceGraveyardPermanentTypesV1Spec`) — Muldrotha, the Gravetide (e4625704-1d52-44e4-804f-2f45644d76ac)
//! 25. `ascend__e4648fa3` (`AscendE4648fa3Spec`) — Golden Demise (e4648fa3-0343-414b-b04d-07fe0d132145)
//! 26. `apply_if_public_condition__e46d0b57` (`ApplyIfPublicConditionE46d0b57Spec`) — Galadriel's Dismissal (e46d0b57-5eec-4ab6-b9a7-a5c5cc01cc34)
//! 27. `exchange_permanent_control` (`ExchangePermanentControlSpec`) — Confusion in the Ranks (e477abb9-9b99-48a8-8c09-07b120b72540)
//! 28. `modify_all_matching_permanents_until_end_of_turn__e47c340d` (`ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpec`) — Pah-Wraith (e47c340d-b20b-4103-955b-3f76424c43f8)
//! 29. `destroy` (`DestroySpec`) — Final Payment (e47d57dc-2e69-4939-8aec-077595f2ae05)
//! 30. `create_token__e47e3a40` (`CreateTokenE47e3a40Spec`) — Polyraptor (e47e3a40-f51f-41ed-8e7c-06200a2abc22)
//! 31. `exile_permanent__e48951ed` (`ExilePermanentE48951edSpec`) — Magus of the Bridge (e48951ed-1c32-449a-898e-e5b1c0d0ee73)
//! 32. `create_token__e48a8160` (`CreateTokenE48a8160Spec`) — Weapons Manufacturing (e48a8160-cffe-4e00-a3e9-a59d7fc7b3a2)
//! 33. `choose_option` (`ChooseOptionSpec`) — Midnight Pathlighter (e49228d6-6488-4cbc-aa53-303afd3a549b)
//! 34. `self_zone_move__e49771ab` (`SelfZoneMoveE49771abSpec`) — Coffin Puppets (e49771ab-cabb-4a5f-aef3-a0ac8147e6bf)
//! 35. `exile_public_graveyard_card` (`ExilePublicGraveyardCardSpec`) — Izzet Chemister (e4a3d6f3-36ba-4e6d-a254-351bc8886f20)
//! 36. `ability.static.declaration-restriction.v1` (`AbilityStaticDeclarationRestrictionV1Spec`) — Tome Anima (e4a68bb3-5a79-4764-8223-acddd16fb660)
//! 37. `regenerate` (`RegenerateSpec`) — Welding Jar (e4a6c421-bef1-4360-a2dc-ae9c61d86b2f)
//! 38. `lose_life__e4ab5ee4` (`LoseLifeE4ab5ee4Spec`) — Marchesa's Decree (e4ab5ee4-4683-4219-9e15-31975e69efbb)
//! 39. `damage` (`DamageSpec`) — Mardu Heart-Piercer (e4b15cba-9cd7-422d-9ca6-39243bf67dca)
//! 40. `fixed-typed-effect-tap-state-trigger-v1` (`FixedTypedEffectTapStateTriggerV1Spec`) — Scaretiller (e4b32e47-5484-4ee9-bac3-4ba37558a56a)
//! 41. `place_counters` (`PlaceCountersSpec`) — As Foretold (e4b3e0af-5caa-47c1-b5be-c56a875cbb15)
//! 42. `self_zone_move__e4b51c2d` (`SelfZoneMoveE4b51c2dSpec`) — Darklight Phoenix (e4b51c2d-7e56-435b-89d6-85e33df65879)
//! 43. `create_token__e4bacf1b` (`CreateTokenE4bacf1bSpec`) — Speaker of the Heavens (e4bacf1b-0a45-4c73-857d-dffadb7e6fa5)
//! 44. `draw` (`DrawSpec`) — Alpharael, Dreaming Acolyte (e4be4071-7910-460f-90f3-6c4d8cc9db65)
//! 45. `fixed_library_selection` (`FixedLibrarySelectionSpec`) — Bounty of Skemfar (e4bfe005-7c4e-4178-ae41-a28eb2352ad1)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_38;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_38_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_38::dispatch_w8_bulk_2_9_38`
//!      (or directly to `super::w8_bulk_2_9_38::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_38_SCHEMA_VERSION: u16 = 6;

const K01_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "enters_tapped_override", "op", "selector", "shuffle_after", "zone"];
const K02_DRAW_EACH_PLAYER_EXACT_KEYS: &[&str] = &["count", "op", "players", "private"];
const K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K04_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K05_APPLY_IF_PUBLIC_CONDITION_E4125377_EXACT_KEYS: &[&str] = &["named_cast_win", "op", "player"];
const K06_PLACE_COUNTERS_ON_SET_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "set", "source"];
const K07_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K08_SELF_ZONE_MOVE_E4275202_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped", "triggered_graveyard_battlefield_version"];
const K09_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E42CD4DA_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness"];
const K11_LOSE_LIFE_E42D087E_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K12_LIFE_E43055C7_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E43400FE_EXACT_KEYS: &[&str] = &["card", "keywords", "op", "power", "remove_keywords", "schema_version", "toughness"];
const K14_EARTHBEND_LAND_EXACT_KEYS: &[&str] = &["amount", "op", "target"];
const K15_LIFE_E43E06FB_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K16_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K17_CONTINUOUS_ABILITY_HAND_ZONE_CYCLING_GRANT_V1_EXACT_KEYS: &[&str] = &["cost_text", "event", "handler_id", "predicate", "schema_version"];
const K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E447F7CC_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "while_source_remains_tapped"];
const K19_EXILE_PERMANENT_E4508AFD_EXACT_KEYS: &[&str] = &["card", "op"];
const K20_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E45A1626_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K21_ASCEND_E45A1C99_EXACT_KEYS: &[&str] = &["op", "player"];
const K22_RAGE_EXTRACTOR_PHYREXIAN_CAST_BURN_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E461EF8D_EXACT_KEYS: &[&str] = &["card", "op", "permission", "schema_version"];
const K24_PERMISSION_ACTION_SOURCE_GRAVEYARD_PERMANENT_TYPES_V1_EXACT_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const K25_ASCEND_E4648FA3_EXACT_KEYS: &[&str] = &["op", "player"];
const K26_APPLY_IF_PUBLIC_CONDITION_E46D0B57_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "schema_version", "target_binding"];
const K27_EXCHANGE_PERMANENT_CONTROL_EXACT_KEYS: &[&str] = &["left", "op", "right", "schema_version", "scope"];
const K28_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E47C340D_EXACT_KEYS: &[&str] = &["op", "power", "predicate", "toughness"];
const K29_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K30_CREATE_TOKEN_E47E3A40_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K31_EXILE_PERMANENT_E48951ED_EXACT_KEYS: &[&str] = &["card", "op"];
const K32_CREATE_TOKEN_E48A8160_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K33_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "player", "venture"];
const K34_SELF_ZONE_MOVE_E49771AB_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const K35_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS: &[&str] = &["card", "op", "spell_pair"];
const K36_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K37_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K38_LOSE_LIFE_E4AB5EE4_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K39_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K40_FIXED_TYPED_EFFECT_TAP_STATE_TRIGGER_V1_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K41_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K42_SELF_ZONE_MOVE_E4B51C2D_EXACT_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped", "triggered_graveyard_battlefield_version"];
const K43_CREATE_TOKEN_E4BACF1B_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K44_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K45_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["hand_subtype", "look_count", "op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
    pub enters_tapped_override: bool,
    pub op: String,
    pub selector: SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawEachPlayerSpecPlayers {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawEachPlayerSpec {
    pub count: i64,
    pub op: String,
    pub players: DrawEachPlayerSpecPlayers,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub effects: Value,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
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
pub struct ModifyStatsUntilEndOfTurnSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: ModifyStatsUntilEndOfTurnSpecCard,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE4125377SpecNamedCastWin {
    pub name: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE4125377Spec {
    pub named_cast_win: ApplyIfPublicConditionE4125377SpecNamedCastWin,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpecSetQuery {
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
pub struct PlaceCountersOnSetSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: PlaceCountersOnSetSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub set: PlaceCountersOnSetSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveE4275202Spec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_battlefield_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<String>,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnE42cd4daSpec {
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
pub struct LoseLifeE42d087eSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeE43055c7SpecDelta {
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
pub struct LifeE43055c7Spec {
    pub delta: LifeE43055c7SpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE43400feSpec {
    pub card: String,
    pub keywords: Vec<String>,
    pub op: String,
    pub power: i64,
    pub remove_keywords: Vec<String>,
    pub schema_version: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EarthbendLandSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeE43e06fbSpecDelta {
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
pub struct LifeE43e06fbSpec {
    pub delta: LifeE43e06fbSpecDelta,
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
    pub activation_limit: String,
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
pub struct ContinuousAbilityHandZoneCyclingGrantV1SpecPredicate {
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
pub struct ContinuousAbilityHandZoneCyclingGrantV1Spec {
    pub cost_text: String,
    pub event: String,
    pub handler_id: String,
    pub predicate: ContinuousAbilityHandZoneCyclingGrantV1SpecPredicate,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE447f7ccSpec {
    pub cards: String,
    pub keywords: Vec<String>,
    pub maximum_targets: i64,
    pub op: String,
    pub power: i64,
    pub schema_version: i64,
    pub toughness: i64,
    pub while_source_remains_tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentE4508afdSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPowerQuantityQuery {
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
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub literal_name: String,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPowerQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPower {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPredicate {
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughnessQuantityQuery {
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
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub literal_name: String,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughnessQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughness {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626Spec {
    pub op: String,
    pub power: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPower,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecPredicate,
    pub toughness: ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626SpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AscendE45a1c99Spec {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RageExtractorPhyrexianCastBurnSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnE461ef8dSpec {
    pub card: String,
    pub op: String,
    pub permission: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionSourceGraveyardPermanentTypesV1SpecGrantPredicatesAnyItem {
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
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionSourceGraveyardPermanentTypesV1SpecGrant {
    pub allow_land_play: bool,
    pub origins: Vec<String>,
    pub predicates_any: Vec<PermissionActionSourceGraveyardPermanentTypesV1SpecGrantPredicatesAnyItem>,
    pub schema_version: i64,
    pub source_scope: String,
    pub without_mana_cost: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionSourceGraveyardPermanentTypesV1Spec {
    pub event: String,
    pub grant: PermissionActionSourceGraveyardPermanentTypesV1SpecGrant,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AscendE4648fa3Spec {
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecEffectsItem {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecOtherwiseEffectsItem {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecTargetBindingKicked {
    pub categories: Vec<String>,
    pub count: i64,
    pub player_relation: String,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecTargetBindingNormal {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57SpecTargetBinding {
    pub kicked: ApplyIfPublicConditionE46d0b57SpecTargetBindingKicked,
    pub normal: ApplyIfPublicConditionE46d0b57SpecTargetBindingNormal,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionE46d0b57Spec {
    pub cast_fact: String,
    pub condition: ApplyIfPublicConditionE46d0b57SpecCondition,
    pub effects: Vec<ApplyIfPublicConditionE46d0b57SpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<ApplyIfPublicConditionE46d0b57SpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub schema_version: i64,
    pub target_binding: ApplyIfPublicConditionE46d0b57SpecTargetBinding,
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPowerQuantityQuery {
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPowerQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPower {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPredicate {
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
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpec {
    pub op: String,
    pub power: ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPower,
    pub predicate: ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpecPredicate,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE47e3a40SpecCopySpecException {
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
pub struct CreateTokenE47e3a40SpecCopySpec {
    pub cleanup: String,
    pub exception: CreateTokenE47e3a40SpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE47e3a40Spec {
    pub controller: String,
    pub copy_spec: CreateTokenE47e3a40SpecCopySpec,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentE48951edSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE48a8160SpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE48a8160SpecCharacteristics {
    pub ability_fragments: Vec<CreateTokenE48a8160SpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<Value>,
    pub keywords: Vec<Value>,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE48a8160Spec {
    pub characteristics: CreateTokenE48a8160SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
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
pub struct SelfZoneMoveE49771abSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardSpec {
    pub card: String,
    pub op: String,
    pub spell_pair: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub schema_version: i64,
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
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeE4ab5ee4SpecPlayer {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeE4ab5ee4Spec {
    pub amount: i64,
    pub op: String,
    pub player: LoseLifeE4ab5ee4SpecPlayer,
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
pub struct FixedTypedEffectTapStateTriggerV1SpecModesItem {
    pub definition: Value,
    pub mode_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecRuntimeEventCondition {
    pub field: String,
    pub op: String,
    pub value: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecRuntimeProvenance {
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
    pub source_span: FixedTypedEffectTapStateTriggerV1SpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: FixedTypedEffectTapStateTriggerV1SpecRuntimeEventCondition,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: FixedTypedEffectTapStateTriggerV1SpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode1EffectsItem {
    pub op: String,
    pub player: String,
    pub query: Value,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode1 {
    pub effects: Vec<FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode1EffectsItem>,
    pub groups: Vec<Value>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2EffectsItem {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2GroupsItem {
    pub categories: Vec<String>,
    pub count: i64,
    pub id: String,
    pub owner_relation: String,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2 {
    pub effects: Vec<FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2EffectsItem>,
    pub groups: Vec<FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2GroupsItem>,
    pub mechanics: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargetsModes {
    pub mode_1: FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode1,
    pub mode_2: FixedTypedEffectTapStateTriggerV1SpecTargetsModesMode2,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTargets {
    pub max_modes: i64,
    pub min_modes: i64,
    pub mode_count: i64,
    pub modes: FixedTypedEffectTapStateTriggerV1SpecTargetsModes,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTriggersItem {
    pub condition: Value,
    pub effect_nodes: Vec<Value>,
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectTapStateTriggerV1SpecTrustClosure {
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
pub struct FixedTypedEffectTapStateTriggerV1Spec {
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
    pub modes: Vec<FixedTypedEffectTapStateTriggerV1SpecModesItem>,
    pub prevention_effects: Vec<Value>,
    pub replacement_effects: Vec<Value>,
    pub residual_ids: Vec<Value>,
    pub runtime: FixedTypedEffectTapStateTriggerV1SpecRuntime,
    pub semantic_key: String,
    pub source_span: FixedTypedEffectTapStateTriggerV1SpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: FixedTypedEffectTapStateTriggerV1SpecTargets,
    pub timing_permissions: FixedTypedEffectTapStateTriggerV1SpecTimingPermissions,
    pub triggers: Vec<FixedTypedEffectTapStateTriggerV1SpecTriggersItem>,
    pub trust_closure: FixedTypedEffectTapStateTriggerV1SpecTrustClosure,
    pub zone_permissions: Vec<Value>,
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
pub struct SelfZoneMoveE4b51c2dSpec {
    pub destination: String,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
    pub triggered_graveyard_battlefield_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE4bacf1bSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE4bacf1bSpec {
    pub characteristics: CreateTokenE4bacf1bSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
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
pub struct FixedLibrarySelectionSpec {
    pub hand_subtype: String,
    pub look_count: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::search: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::search: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::search: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_SEARCH_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::search: missing string op"))?;
    if tag_value != "search" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::search: expected op search, got {tag_value}"
        )));
    }
    serde_json::from_value::<SearchSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::search: invalid spec: {err}"))
    })
}

pub fn parse_draw_each_player_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawEachPlayerSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw_each_player: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::draw_each_player: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_DRAW_EACH_PLAYER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw_each_player: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_DRAW_EACH_PLAYER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::draw_each_player: missing string op"))?;
    if tag_value != "draw_each_player" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw_each_player: expected op draw_each_player, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawEachPlayerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::draw_each_player: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_e4125377_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionE4125377Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e4125377: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_if_public_condition__e4125377: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_APPLY_IF_PUBLIC_CONDITION_E4125377_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e4125377: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_APPLY_IF_PUBLIC_CONDITION_E4125377_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_if_public_condition__e4125377: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e4125377: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionE4125377Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_if_public_condition__e4125377: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_on_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersOnSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters_on_set: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::place_counters_on_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_PLACE_COUNTERS_ON_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters_on_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_PLACE_COUNTERS_ON_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::place_counters_on_set: missing string op"))?;
    if tag_value != "place_counters_on_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters_on_set: expected op place_counters_on_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersOnSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::place_counters_on_set: invalid spec: {err}"))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: missing string op"))?;
    if tag_value != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: expected op grant_declaration_restriction_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantDeclarationRestrictionUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::grant_declaration_restriction_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_self_zone_move_e4275202_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveE4275202Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4275202: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::self_zone_move__e4275202: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_SELF_ZONE_MOVE_E4275202_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4275202: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_SELF_ZONE_MOVE_E4275202_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::self_zone_move__e4275202: missing string op"))?;
    if tag_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4275202: expected op self_zone_move, got {tag_value}"
        )));
    }
    serde_json::from_value::<SelfZoneMoveE4275202Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::self_zone_move__e4275202: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::move_public_zone_set: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::move_public_zone_set: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::move_public_zone_set: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::move_public_zone_set: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::move_public_zone_set: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::move_public_zone_set: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e42cd4da_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE42cd4daSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E42CD4DA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E42CD4DA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE42cd4daSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e42cd4da: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_e42d087e_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeE42d087eSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e42d087e: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::lose_life__e42d087e: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_LOSE_LIFE_E42D087E_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e42d087e: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_LOSE_LIFE_E42D087E_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::lose_life__e42d087e: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e42d087e: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeE42d087eSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::lose_life__e42d087e: invalid spec: {err}"))
    })
}

pub fn parse_life_e43055c7_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeE43055c7Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43055c7: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::life__e43055c7: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_LIFE_E43055C7_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43055c7: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_LIFE_E43055C7_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::life__e43055c7: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43055c7: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeE43055c7Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::life__e43055c7: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e43400fe_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE43400feSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E43400FE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E43400FE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE43400feSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e43400fe: invalid spec: {err}"))
    })
}

pub fn parse_earthbend_land_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EarthbendLandSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::earthbend_land: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::earthbend_land: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_EARTHBEND_LAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::earthbend_land: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_EARTHBEND_LAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::earthbend_land: missing string op"))?;
    if tag_value != "earthbend_land" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::earthbend_land: expected op earthbend_land, got {tag_value}"
        )));
    }
    serde_json::from_value::<EarthbendLandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::earthbend_land: invalid spec: {err}"))
    })
}

pub fn parse_life_e43e06fb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeE43e06fbSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43e06fb: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::life__e43e06fb: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_LIFE_E43E06FB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43e06fb: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_LIFE_E43E06FB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::life__e43e06fb: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::life__e43e06fb: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeE43e06fbSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::life__e43e06fb: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_continuous_ability_hand_zone_cycling_grant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousAbilityHandZoneCyclingGrantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CONTINUOUS_ABILITY_HAND_ZONE_CYCLING_GRANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CONTINUOUS_ABILITY_HAND_ZONE_CYCLING_GRANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: missing string handler_id"))?;
    if tag_value != "continuous.ability.hand-zone-cycling-grant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: expected handler_id continuous.ability.hand-zone-cycling-grant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<ContinuousAbilityHandZoneCyclingGrantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::continuous.ability.hand-zone-cycling-grant.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e447f7cc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE447f7ccSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E447F7CC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E447F7CC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE447f7ccSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e447f7cc: invalid spec: {err}"))
    })
}

pub fn parse_exile_permanent_e4508afd_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePermanentE4508afdSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e4508afd: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::exile_permanent__e4508afd: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_EXILE_PERMANENT_E4508AFD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e4508afd: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_EXILE_PERMANENT_E4508AFD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::exile_permanent__e4508afd: missing string op"))?;
    if tag_value != "exile_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e4508afd: expected op exile_permanent, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExilePermanentE4508afdSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::exile_permanent__e4508afd: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_e45a1626_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E45A1626_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E45A1626_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: missing string op"))?;
    if tag_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: expected op modify_all_matching_permanents_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e45a1626: invalid spec: {err}"))
    })
}

pub fn parse_ascend_e45a1c99_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AscendE45a1c99Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e45a1c99: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::ascend__e45a1c99: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_ASCEND_E45A1C99_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e45a1c99: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_ASCEND_E45A1C99_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::ascend__e45a1c99: missing string op"))?;
    if tag_value != "ascend" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e45a1c99: expected op ascend, got {tag_value}"
        )));
    }
    serde_json::from_value::<AscendE45a1c99Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::ascend__e45a1c99: invalid spec: {err}"))
    })
}

pub fn parse_rage_extractor_phyrexian_cast_burn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RageExtractorPhyrexianCastBurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_RAGE_EXTRACTOR_PHYREXIAN_CAST_BURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_RAGE_EXTRACTOR_PHYREXIAN_CAST_BURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: missing string op"))?;
    if tag_value != "rage_extractor_phyrexian_cast_burn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: expected op rage_extractor_phyrexian_cast_burn, got {tag_value}"
        )));
    }
    serde_json::from_value::<RageExtractorPhyrexianCastBurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::rage_extractor_phyrexian_cast_burn: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_e461ef8d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnE461ef8dSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E461EF8D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_E461EF8D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnE461ef8dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_source_characteristics_until_end_of_turn__e461ef8d: invalid spec: {err}"))
    })
}

pub fn parse_permission_action_source_graveyard_permanent_types_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PermissionActionSourceGraveyardPermanentTypesV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_PERMISSION_ACTION_SOURCE_GRAVEYARD_PERMANENT_TYPES_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_PERMISSION_ACTION_SOURCE_GRAVEYARD_PERMANENT_TYPES_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: missing string handler_id"))?;
    if tag_value != "permission.action.source-graveyard-permanent-types.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: expected handler_id permission.action.source-graveyard-permanent-types.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<PermissionActionSourceGraveyardPermanentTypesV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::permission.action.source-graveyard-permanent-types.v1: invalid spec: {err}"))
    })
}

pub fn parse_ascend_e4648fa3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AscendE4648fa3Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e4648fa3: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::ascend__e4648fa3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_ASCEND_E4648FA3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e4648fa3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_ASCEND_E4648FA3_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::ascend__e4648fa3: missing string op"))?;
    if tag_value != "ascend" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ascend__e4648fa3: expected op ascend, got {tag_value}"
        )));
    }
    serde_json::from_value::<AscendE4648fa3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::ascend__e4648fa3: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_e46d0b57_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionE46d0b57Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_APPLY_IF_PUBLIC_CONDITION_E46D0B57_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_APPLY_IF_PUBLIC_CONDITION_E46D0B57_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionE46d0b57Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::apply_if_public_condition__e46d0b57: invalid spec: {err}"))
    })
}

pub fn parse_exchange_permanent_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExchangePermanentControlSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exchange_permanent_control: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::exchange_permanent_control: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_EXCHANGE_PERMANENT_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exchange_permanent_control: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_EXCHANGE_PERMANENT_CONTROL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::exchange_permanent_control: missing string op"))?;
    if tag_value != "exchange_permanent_control" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exchange_permanent_control: expected op exchange_permanent_control, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExchangePermanentControlSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::exchange_permanent_control: invalid spec: {err}"))
    })
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_e47c340d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E47C340D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_MODIFY_ALL_MATCHING_PERMANENTS_UNTIL_END_OF_TURN_E47C340D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: missing string op"))?;
    if tag_value != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: expected op modify_all_matching_permanents_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::modify_all_matching_permanents_until_end_of_turn__e47c340d: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::destroy: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::destroy: invalid spec: {err}"))
    })
}

pub fn parse_create_token_e47e3a40_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenE47e3a40Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e47e3a40: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::create_token__e47e3a40: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_CREATE_TOKEN_E47E3A40_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e47e3a40: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_CREATE_TOKEN_E47E3A40_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::create_token__e47e3a40: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e47e3a40: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenE47e3a40Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::create_token__e47e3a40: invalid spec: {err}"))
    })
}

pub fn parse_exile_permanent_e48951ed_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePermanentE48951edSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e48951ed: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::exile_permanent__e48951ed: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_EXILE_PERMANENT_E48951ED_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e48951ed: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_EXILE_PERMANENT_E48951ED_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::exile_permanent__e48951ed: missing string op"))?;
    if tag_value != "exile_permanent" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_permanent__e48951ed: expected op exile_permanent, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExilePermanentE48951edSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::exile_permanent__e48951ed: invalid spec: {err}"))
    })
}

pub fn parse_create_token_e48a8160_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenE48a8160Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e48a8160: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::create_token__e48a8160: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_CREATE_TOKEN_E48A8160_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e48a8160: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_CREATE_TOKEN_E48A8160_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::create_token__e48a8160: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e48a8160: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenE48a8160Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::create_token__e48a8160: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_self_zone_move_e49771ab_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveE49771abSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e49771ab: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::self_zone_move__e49771ab: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_SELF_ZONE_MOVE_E49771AB_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e49771ab: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_SELF_ZONE_MOVE_E49771AB_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::self_zone_move__e49771ab: missing string op"))?;
    if tag_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e49771ab: expected op self_zone_move, got {tag_value}"
        )));
    }
    serde_json::from_value::<SelfZoneMoveE49771abSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::self_zone_move__e49771ab: invalid spec: {err}"))
    })
}

pub fn parse_exile_public_graveyard_card_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ExilePublicGraveyardCardSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_public_graveyard_card: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::exile_public_graveyard_card: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_public_graveyard_card: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_EXILE_PUBLIC_GRAVEYARD_CARD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::exile_public_graveyard_card: missing string op"))?;
    if tag_value != "exile_public_graveyard_card" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::exile_public_graveyard_card: expected op exile_public_graveyard_card, got {tag_value}"
        )));
    }
    serde_json::from_value::<ExilePublicGraveyardCardSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::exile_public_graveyard_card: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.static.declaration-restriction.v1: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::ability.static.declaration-restriction.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.static.declaration-restriction.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::ability.static.declaration-restriction.v1: missing string handler_id"))?;
    if tag_value != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::ability.static.declaration-restriction.v1: expected handler_id ability.static.declaration-restriction.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::ability.static.declaration-restriction.v1: invalid spec: {err}"))
    })
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RegenerateSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::regenerate: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::regenerate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::regenerate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_REGENERATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::regenerate: missing string op"))?;
    if tag_value != "regenerate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::regenerate: expected op regenerate, got {tag_value}"
        )));
    }
    serde_json::from_value::<RegenerateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::regenerate: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_e4ab5ee4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeE4ab5ee4Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e4ab5ee4: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::lose_life__e4ab5ee4: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_LOSE_LIFE_E4AB5EE4_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e4ab5ee4: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_LOSE_LIFE_E4AB5EE4_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::lose_life__e4ab5ee4: missing string op"))?;
    if tag_value != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::lose_life__e4ab5ee4: expected op lose_life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LoseLifeE4ab5ee4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::lose_life__e4ab5ee4: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::damage: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::damage: invalid spec: {err}"))
    })
}

pub fn parse_fixed_typed_effect_tap_state_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedTypedEffectTapStateTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_FIXED_TYPED_EFFECT_TAP_STATE_TRIGGER_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_FIXED_TYPED_EFFECT_TAP_STATE_TRIGGER_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("ability_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: missing string ability_id"))?;
    if tag_value != "trigger:front:n1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: expected ability_id trigger:front:n1, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedTypedEffectTapStateTriggerV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::fixed-typed-effect-tap-state-trigger-v1: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::place_counters: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::place_counters: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_self_zone_move_e4b51c2d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfZoneMoveE4b51c2dSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4b51c2d: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::self_zone_move__e4b51c2d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_SELF_ZONE_MOVE_E4B51C2D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4b51c2d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_SELF_ZONE_MOVE_E4B51C2D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::self_zone_move__e4b51c2d: missing string op"))?;
    if tag_value != "self_zone_move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::self_zone_move__e4b51c2d: expected op self_zone_move, got {tag_value}"
        )));
    }
    serde_json::from_value::<SelfZoneMoveE4b51c2dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::self_zone_move__e4b51c2d: invalid spec: {err}"))
    })
}

pub fn parse_create_token_e4bacf1b_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenE4bacf1bSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e4bacf1b: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::create_token__e4bacf1b: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_CREATE_TOKEN_E4BACF1B_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e4bacf1b: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_CREATE_TOKEN_E4BACF1B_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::create_token__e4bacf1b: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::create_token__e4bacf1b: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenE4bacf1bSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::create_token__e4bacf1b: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_DRAW_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::draw: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::draw: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::draw: invalid spec: {err}"))
    })
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed_library_selection: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_38::fixed_library_selection: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed_library_selection: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_38::fixed_library_selection: missing string op"))?;
    if tag_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::fixed_library_selection: expected op fixed_library_selection, got {tag_value}"
        )));
    }
    serde_json::from_value::<FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_38::fixed_library_selection: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2938Spec {
    Search(SearchSpec),
    DrawEachPlayer(DrawEachPlayerSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ApplyIfPublicConditionE4125377(ApplyIfPublicConditionE4125377Spec),
    PlaceCountersOnSet(PlaceCountersOnSetSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    SelfZoneMoveE4275202(SelfZoneMoveE4275202Spec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    ApplySourceCharacteristicsUntilEndOfTurnE42cd4da(ApplySourceCharacteristicsUntilEndOfTurnE42cd4daSpec),
    LoseLifeE42d087e(LoseLifeE42d087eSpec),
    LifeE43055c7(LifeE43055c7Spec),
    ApplySourceCharacteristicsUntilEndOfTurnE43400fe(ApplySourceCharacteristicsUntilEndOfTurnE43400feSpec),
    EarthbendLand(EarthbendLandSpec),
    LifeE43e06fb(LifeE43e06fbSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ContinuousAbilityHandZoneCyclingGrantV1(ContinuousAbilityHandZoneCyclingGrantV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurnE447f7cc(ApplySourceCharacteristicsUntilEndOfTurnE447f7ccSpec),
    ExilePermanentE4508afd(ExilePermanentE4508afdSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626(ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626Spec),
    AscendE45a1c99(AscendE45a1c99Spec),
    RageExtractorPhyrexianCastBurn(RageExtractorPhyrexianCastBurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurnE461ef8d(ApplySourceCharacteristicsUntilEndOfTurnE461ef8dSpec),
    PermissionActionSourceGraveyardPermanentTypesV1(PermissionActionSourceGraveyardPermanentTypesV1Spec),
    AscendE4648fa3(AscendE4648fa3Spec),
    ApplyIfPublicConditionE46d0b57(ApplyIfPublicConditionE46d0b57Spec),
    ExchangePermanentControl(ExchangePermanentControlSpec),
    ModifyAllMatchingPermanentsUntilEndOfTurnE47c340d(ModifyAllMatchingPermanentsUntilEndOfTurnE47c340dSpec),
    Destroy(DestroySpec),
    CreateTokenE47e3a40(CreateTokenE47e3a40Spec),
    ExilePermanentE48951ed(ExilePermanentE48951edSpec),
    CreateTokenE48a8160(CreateTokenE48a8160Spec),
    ChooseOption(ChooseOptionSpec),
    SelfZoneMoveE49771ab(SelfZoneMoveE49771abSpec),
    ExilePublicGraveyardCard(ExilePublicGraveyardCardSpec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    Regenerate(RegenerateSpec),
    LoseLifeE4ab5ee4(LoseLifeE4ab5ee4Spec),
    Damage(DamageSpec),
    FixedTypedEffectTapStateTriggerV1(FixedTypedEffectTapStateTriggerV1Spec),
    PlaceCounters(PlaceCountersSpec),
    SelfZoneMoveE4b51c2d(SelfZoneMoveE4b51c2dSpec),
    CreateTokenE4bacf1b(CreateTokenE4bacf1bSpec),
    Draw(DrawSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
}

pub fn dispatch_w8_bulk_2_9_38(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2938Spec>> {
    if schema_version < MIN_W8_BULK_2_9_38_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_38::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_38_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "search" => W8Bulk2938Spec::Search(parse_search_spec(schema_version, node)?),
        "draw_each_player" => W8Bulk2938Spec::DrawEachPlayer(parse_draw_each_player_spec(schema_version, node)?),
        "offer_optional_effect" => W8Bulk2938Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?),
        "modify_stats_until_end_of_turn" => W8Bulk2938Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?),
        "apply_if_public_condition__e4125377" => W8Bulk2938Spec::ApplyIfPublicConditionE4125377(parse_apply_if_public_condition_e4125377_spec(schema_version, node)?),
        "place_counters_on_set" => W8Bulk2938Spec::PlaceCountersOnSet(parse_place_counters_on_set_spec(schema_version, node)?),
        "grant_declaration_restriction_until_end_of_turn" => W8Bulk2938Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, node)?),
        "self_zone_move__e4275202" => W8Bulk2938Spec::SelfZoneMoveE4275202(parse_self_zone_move_e4275202_spec(schema_version, node)?),
        "move_public_zone_set" => W8Bulk2938Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e42cd4da" => W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE42cd4da(parse_apply_source_characteristics_until_end_of_turn_e42cd4da_spec(schema_version, node)?),
        "lose_life__e42d087e" => W8Bulk2938Spec::LoseLifeE42d087e(parse_lose_life_e42d087e_spec(schema_version, node)?),
        "life__e43055c7" => W8Bulk2938Spec::LifeE43055c7(parse_life_e43055c7_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e43400fe" => W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE43400fe(parse_apply_source_characteristics_until_end_of_turn_e43400fe_spec(schema_version, node)?),
        "earthbend_land" => W8Bulk2938Spec::EarthbendLand(parse_earthbend_land_spec(schema_version, node)?),
        "life__e43e06fb" => W8Bulk2938Spec::LifeE43e06fb(parse_life_e43e06fb_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2938Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?),
        "continuous.ability.hand-zone-cycling-grant.v1" => W8Bulk2938Spec::ContinuousAbilityHandZoneCyclingGrantV1(parse_continuous_ability_hand_zone_cycling_grant_v1_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e447f7cc" => W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE447f7cc(parse_apply_source_characteristics_until_end_of_turn_e447f7cc_spec(schema_version, node)?),
        "exile_permanent__e4508afd" => W8Bulk2938Spec::ExilePermanentE4508afd(parse_exile_permanent_e4508afd_spec(schema_version, node)?),
        "modify_all_matching_permanents_until_end_of_turn__e45a1626" => W8Bulk2938Spec::ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626(parse_modify_all_matching_permanents_until_end_of_turn_e45a1626_spec(schema_version, node)?),
        "ascend__e45a1c99" => W8Bulk2938Spec::AscendE45a1c99(parse_ascend_e45a1c99_spec(schema_version, node)?),
        "rage_extractor_phyrexian_cast_burn" => W8Bulk2938Spec::RageExtractorPhyrexianCastBurn(parse_rage_extractor_phyrexian_cast_burn_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__e461ef8d" => W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE461ef8d(parse_apply_source_characteristics_until_end_of_turn_e461ef8d_spec(schema_version, node)?),
        "permission.action.source-graveyard-permanent-types.v1" => W8Bulk2938Spec::PermissionActionSourceGraveyardPermanentTypesV1(parse_permission_action_source_graveyard_permanent_types_v1_spec(schema_version, node)?),
        "ascend__e4648fa3" => W8Bulk2938Spec::AscendE4648fa3(parse_ascend_e4648fa3_spec(schema_version, node)?),
        "apply_if_public_condition__e46d0b57" => W8Bulk2938Spec::ApplyIfPublicConditionE46d0b57(parse_apply_if_public_condition_e46d0b57_spec(schema_version, node)?),
        "exchange_permanent_control" => W8Bulk2938Spec::ExchangePermanentControl(parse_exchange_permanent_control_spec(schema_version, node)?),
        "modify_all_matching_permanents_until_end_of_turn__e47c340d" => W8Bulk2938Spec::ModifyAllMatchingPermanentsUntilEndOfTurnE47c340d(parse_modify_all_matching_permanents_until_end_of_turn_e47c340d_spec(schema_version, node)?),
        "destroy" => W8Bulk2938Spec::Destroy(parse_destroy_spec(schema_version, node)?),
        "create_token__e47e3a40" => W8Bulk2938Spec::CreateTokenE47e3a40(parse_create_token_e47e3a40_spec(schema_version, node)?),
        "exile_permanent__e48951ed" => W8Bulk2938Spec::ExilePermanentE48951ed(parse_exile_permanent_e48951ed_spec(schema_version, node)?),
        "create_token__e48a8160" => W8Bulk2938Spec::CreateTokenE48a8160(parse_create_token_e48a8160_spec(schema_version, node)?),
        "choose_option" => W8Bulk2938Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?),
        "self_zone_move__e49771ab" => W8Bulk2938Spec::SelfZoneMoveE49771ab(parse_self_zone_move_e49771ab_spec(schema_version, node)?),
        "exile_public_graveyard_card" => W8Bulk2938Spec::ExilePublicGraveyardCard(parse_exile_public_graveyard_card_spec(schema_version, node)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2938Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, node)?),
        "regenerate" => W8Bulk2938Spec::Regenerate(parse_regenerate_spec(schema_version, node)?),
        "lose_life__e4ab5ee4" => W8Bulk2938Spec::LoseLifeE4ab5ee4(parse_lose_life_e4ab5ee4_spec(schema_version, node)?),
        "damage" => W8Bulk2938Spec::Damage(parse_damage_spec(schema_version, node)?),
        "fixed-typed-effect-tap-state-trigger-v1" => W8Bulk2938Spec::FixedTypedEffectTapStateTriggerV1(parse_fixed_typed_effect_tap_state_trigger_v1_spec(schema_version, node)?),
        "place_counters" => W8Bulk2938Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?),
        "self_zone_move__e4b51c2d" => W8Bulk2938Spec::SelfZoneMoveE4b51c2d(parse_self_zone_move_e4b51c2d_spec(schema_version, node)?),
        "create_token__e4bacf1b" => W8Bulk2938Spec::CreateTokenE4bacf1b(parse_create_token_e4bacf1b_spec(schema_version, node)?),
        "draw" => W8Bulk2938Spec::Draw(parse_draw_spec(schema_version, node)?),
        "fixed_library_selection" => W8Bulk2938Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, node)?),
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
        let n01 = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"battlefield\", \"enters_tapped_override\": true, \"op\": \"search\", \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        let s01 = parse_search_spec(6, &n01).expect("search");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "search", &n01).expect("dispatch"), Some(W8Bulk2938Spec::Search(ref d)) if d == &s01));
        let n02 = sample_payload("{\"count\": 1, \"op\": \"draw_each_player\", \"players\": {\"kind\": \"death_controller_opponents\", \"schema_version\": 1}, \"private\": true}");
        let s02 = parse_draw_each_player_spec(6, &n02).expect("draw_each_player");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "draw_each_player", &n02).expect("dispatch"), Some(W8Bulk2938Spec::DrawEachPlayer(ref d)) if d == &s02));
        let n03 = sample_payload("{\"effects\": [{\"effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"discard\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": \"$controller\", \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"requirements\": null, \"schema_version\": 8}, \"player\": \"$controller\", \"schema_version\": 2}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}");
        let s03 = parse_offer_optional_effect_spec(6, &n03).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "offer_optional_effect", &n03).expect("dispatch"), Some(W8Bulk2938Spec::OfferOptionalEffect(ref d)) if d == &s03));
        let n04 = sample_payload("{\"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"permanent\", \"schema_version\": 2}, \"op\": \"modify_stats_until_end_of_turn\", \"power\": 1, \"toughness\": 0}");
        let s04 = parse_modify_stats_until_end_of_turn_spec(6, &n04).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "modify_stats_until_end_of_turn", &n04).expect("dispatch"), Some(W8Bulk2938Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s04));
        let n05 = sample_payload("{\"named_cast_win\": {\"name\": \"Approach of the Second Sun\", \"schema_version\": 1}, \"op\": \"apply_if_public_condition\", \"player\": \"$controller\"}");
        let s05 = parse_apply_if_public_condition_e4125377_spec(6, &n05).expect("apply_if_public_condition__e4125377");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_if_public_condition__e4125377", &n05).expect("dispatch"), Some(W8Bulk2938Spec::ApplyIfPublicConditionE4125377(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"amount\": 1, \"counter\": \"lore\", \"op\": \"place_counters_on_set\", \"set\": {\"controller_relation\": \"actor\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"saga\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}");
        let s06 = parse_place_counters_on_set_spec(6, &n06).expect("place_counters_on_set");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "place_counters_on_set", &n06).expect("dispatch"), Some(W8Bulk2938Spec::PlaceCountersOnSet(ref d)) if d == &s06));
        let n07 = sample_payload("{\"card\": \"$target.0\", \"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": \"unblockable\"}");
        let s07 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n07).expect("grant_declaration_restriction_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "grant_declaration_restriction_until_end_of_turn", &n07).expect("dispatch"), Some(W8Bulk2938Spec::GrantDeclarationRestrictionUntilEndOfTurn(ref d)) if d == &s07));
        let n08 = sample_payload("{\"destination\": \"battlefield\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": true, \"triggered_graveyard_battlefield_version\": 1}");
        let s08 = parse_self_zone_move_e4275202_spec(6, &n08).expect("self_zone_move__e4275202");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "self_zone_move__e4275202", &n08).expect("dispatch"), Some(W8Bulk2938Spec::SelfZoneMoveE4275202(ref d)) if d == &s08));
        let n09 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"battlefield\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"relation_axis\": \"controller\", \"schema_version\": 1, \"seat_relation\": \"any\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s09 = parse_move_public_zone_set_spec(6, &n09).expect("move_public_zone_set");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "move_public_zone_set", &n09).expect("dispatch"), Some(W8Bulk2938Spec::MovePublicZoneSet(ref d)) if d == &s09));
        let n10 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [], \"maximum_targets\": 2, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 1, \"schema_version\": 6, \"toughness\": 2}");
        let s10 = parse_apply_source_characteristics_until_end_of_turn_e42cd4da_spec(6, &n10).expect("apply_source_characteristics_until_end_of_turn__e42cd4da");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_source_characteristics_until_end_of_turn__e42cd4da", &n10).expect("dispatch"), Some(W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE42cd4da(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"amount\": 1, \"op\": \"lose_life\", \"player\": \"$context.player\"}");
        let s11 = parse_lose_life_e42d087e_spec(6, &n11).expect("lose_life__e42d087e");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "lose_life__e42d087e", &n11).expect("dispatch"), Some(W8Bulk2938Spec::LoseLifeE42d087e(ref d)) if d == &s11));
        let n12 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s12 = parse_life_e43055c7_spec(6, &n12).expect("life__e43055c7");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "life__e43055c7", &n12).expect("dispatch"), Some(W8Bulk2938Spec::LifeE43055c7(ref d)) if d == &s12));
        let n13 = sample_payload("{\"card\": \"$source.zone_object\", \"keywords\": [\"Vigilance\"], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 0, \"remove_keywords\": [\"Defender\"], \"schema_version\": 11, \"toughness\": 0}");
        let s13 = parse_apply_source_characteristics_until_end_of_turn_e43400fe_spec(6, &n13).expect("apply_source_characteristics_until_end_of_turn__e43400fe");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_source_characteristics_until_end_of_turn__e43400fe", &n13).expect("dispatch"), Some(W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE43400fe(ref d)) if d == &s13));
        let n14 = sample_payload("{\"amount\": 2, \"op\": \"earthbend_land\", \"target\": \"$target.0\"}");
        let s14 = parse_earthbend_land_spec(6, &n14).expect("earthbend_land");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "earthbend_land", &n14).expect("dispatch"), Some(W8Bulk2938Spec::EarthbendLand(ref d)) if d == &s14));
        let n15 = sample_payload("{\"delta\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}");
        let s15 = parse_life_e43e06fb_spec(6, &n15).expect("life__e43e06fb");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "life__e43e06fb", &n15).expect("dispatch"), Some(W8Bulk2938Spec::LifeE43e06fb(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"ability\": {\"ability_id\": \"ab2\", \"activation_limit\": \"once_per_turn\", \"cost_text\": \"{1}\", \"effect_text\": \"Add {G}, {U}, or {R}. Activate only once each turn.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{1}: Add {G}, {U}, or {R}. Activate only once each turn.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s16 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n16).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "ability.activated.mana.fixed-output.v1", &n16).expect("dispatch"), Some(W8Bulk2938Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s16));
        let n17 = sample_payload("{\"cost_text\": \"{1}{U}\", \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.ability.hand-zone-cycling-grant.v1\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"schema_version\": 1}");
        let s17 = parse_continuous_ability_hand_zone_cycling_grant_v1_spec(6, &n17).expect("continuous.ability.hand-zone-cycling-grant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "continuous.ability.hand-zone-cycling-grant.v1", &n17).expect("dispatch"), Some(W8Bulk2938Spec::ContinuousAbilityHandZoneCyclingGrantV1(ref d)) if d == &s17));
        let n18 = sample_payload("{\"cards\": \"$targets\", \"keywords\": [\"Shroud\"], \"maximum_targets\": 1, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 2, \"schema_version\": 6, \"toughness\": 2, \"while_source_remains_tapped\": true}");
        let s18 = parse_apply_source_characteristics_until_end_of_turn_e447f7cc_spec(6, &n18).expect("apply_source_characteristics_until_end_of_turn__e447f7cc");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_source_characteristics_until_end_of_turn__e447f7cc", &n18).expect("dispatch"), Some(W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE447f7cc(ref d)) if d == &s18));
        let n19 = sample_payload("{\"card\": \"$target.0\", \"op\": \"exile_permanent\"}");
        let s19 = parse_exile_permanent_e4508afd_spec(6, &n19).expect("exile_permanent__e4508afd");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "exile_permanent__e4508afd", &n19).expect("dispatch"), Some(W8Bulk2938Spec::ExilePermanentE4508afd(ref d)) if d == &s19));
        let n20 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": {\"binding_id\": \"front:front:n1:x:62729daa345eb8a2634e7bd5\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"literal_name\": \"Kjeldoran War Cry\", \"mana_colors\": [], \"multiplier\": 1, \"offset\": 1, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"reduction\": \"object_count\", \"schema_version\": 7, \"scope\": \"all_zones\"}, \"schema_version\": 2}, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": {\"binding_id\": \"front:front:n1:x:62729daa345eb8a2634e7bd5\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"literal_name\": \"Kjeldoran War Cry\", \"mana_colors\": [], \"multiplier\": 1, \"offset\": 1, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"reduction\": \"object_count\", \"schema_version\": 7, \"scope\": \"all_zones\"}, \"schema_version\": 2}}");
        let s20 = parse_modify_all_matching_permanents_until_end_of_turn_e45a1626_spec(6, &n20).expect("modify_all_matching_permanents_until_end_of_turn__e45a1626");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "modify_all_matching_permanents_until_end_of_turn__e45a1626", &n20).expect("dispatch"), Some(W8Bulk2938Spec::ModifyAllMatchingPermanentsUntilEndOfTurnE45a1626(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"op\": \"ascend\", \"player\": \"$controller\"}");
        let s21 = parse_ascend_e45a1c99_spec(6, &n21).expect("ascend__e45a1c99");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "ascend__e45a1c99", &n21).expect("dispatch"), Some(W8Bulk2938Spec::AscendE45a1c99(ref d)) if d == &s21));
        let n22 = sample_payload("{\"op\": \"rage_extractor_phyrexian_cast_burn\", \"player\": \"$controller\", \"version\": 1}");
        let s22 = parse_rage_extractor_phyrexian_cast_burn_spec(6, &n22).expect("rage_extractor_phyrexian_cast_burn");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "rage_extractor_phyrexian_cast_burn", &n22).expect("dispatch"), Some(W8Bulk2938Spec::RageExtractorPhyrexianCastBurn(ref d)) if d == &s22));
        let n23 = sample_payload("{\"card\": \"$target.0\", \"op\": \"apply_source_characteristics_until_end_of_turn\", \"permission\": \"use_toughness\", \"schema_version\": 5}");
        let s23 = parse_apply_source_characteristics_until_end_of_turn_e461ef8d_spec(6, &n23).expect("apply_source_characteristics_until_end_of_turn__e461ef8d");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_source_characteristics_until_end_of_turn__e461ef8d", &n23).expect("dispatch"), Some(W8Bulk2938Spec::ApplySourceCharacteristicsUntilEndOfTurnE461ef8d(ref d)) if d == &s23));
        let n24 = sample_payload("{\"event\": \"cast.cost\", \"grant\": {\"allow_land_play\": true, \"origins\": [\"graveyard\"], \"predicates_any\": [{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"artifact\", \"battle\", \"creature\", \"enchantment\", \"planeswalker\"], \"zones\": []}], \"schema_version\": 5, \"source_scope\": \"per_permanent_type_on_own_turn\", \"without_mana_cost\": false}, \"handler_id\": \"permission.action.source-graveyard-permanent-types.v1\", \"requires_complete_card_program\": true, \"schema_version\": 1}");
        let s24 = parse_permission_action_source_graveyard_permanent_types_v1_spec(6, &n24).expect("permission.action.source-graveyard-permanent-types.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "permission.action.source-graveyard-permanent-types.v1", &n24).expect("dispatch"), Some(W8Bulk2938Spec::PermissionActionSourceGraveyardPermanentTypesV1(ref d)) if d == &s24));
        let n25 = sample_payload("{\"op\": \"ascend\", \"player\": \"$controller\"}");
        let s25 = parse_ascend_e4648fa3_spec(6, &n25).expect("ascend__e4648fa3");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "ascend__e4648fa3", &n25).expect("dispatch"), Some(W8Bulk2938Spec::AscendE4648fa3(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"cast_fact\": \"$context.kicked\", \"condition\": {\"kind\": \"kicked_cast\", \"schema_version\": 1}, \"effects\": [{\"op\": \"phase_out_permanent\", \"player\": \"$target.0\", \"schema_version\": 13, \"subject\": \"target_player_creature_set\"}], \"mechanic_ids\": [\"fixed-phase-out\", \"cr-115-targets\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"card\": \"$target.0\", \"op\": \"phase_out_permanent\", \"schema_version\": 1, \"subject\": \"target\"}], \"otherwise_mechanic_ids\": [\"fixed-phase-out\", \"cr-115-targets\"], \"player\": \"$controller\", \"schema_version\": 11, \"target_binding\": {\"kicked\": {\"categories\": [\"player\"], \"count\": 1, \"player_relation\": \"any\", \"zones\": [\"player\"]}, \"normal\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"schema_version\": 1}}");
        let s26 = parse_apply_if_public_condition_e46d0b57_spec(6, &n26).expect("apply_if_public_condition__e46d0b57");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "apply_if_public_condition__e46d0b57", &n26).expect("dispatch"), Some(W8Bulk2938Spec::ApplyIfPublicConditionE46d0b57(ref d)) if d == &s26));
        let n27 = sample_payload("{\"left\": \"$event.entry_object\", \"op\": \"exchange_permanent_control\", \"right\": \"$target.0\", \"schema_version\": 1, \"scope\": \"entry_shared_type\"}");
        let s27 = parse_exchange_permanent_control_spec(6, &n27).expect("exchange_permanent_control");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "exchange_permanent_control", &n27).expect("dispatch"), Some(W8Bulk2938Spec::ExchangePermanentControl(ref d)) if d == &s27));
        let n28 = sample_payload("{\"op\": \"modify_all_matching_permanents_until_end_of_turn\", \"power\": {\"binding_id\": \"front:front:n2:x:079ef92001a06de49b2664cc\", \"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"distinct_public_names\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"toughness\": 0}");
        let s28 = parse_modify_all_matching_permanents_until_end_of_turn_e47c340d_spec(6, &n28).expect("modify_all_matching_permanents_until_end_of_turn__e47c340d");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "modify_all_matching_permanents_until_end_of_turn__e47c340d", &n28).expect("dispatch"), Some(W8Bulk2938Spec::ModifyAllMatchingPermanentsUntilEndOfTurnE47c340d(ref d)) if d == &s28));
        let n29 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s29 = parse_destroy_spec(6, &n29).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "destroy", &n29).expect("dispatch"), Some(W8Bulk2938Spec::Destroy(ref d)) if d == &s29));
        let n30 = sample_payload("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [], \"colors\": null, \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"schema_version\": 1, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}");
        let s30 = parse_create_token_e47e3a40_spec(6, &n30).expect("create_token__e47e3a40");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "create_token__e47e3a40", &n30).expect("dispatch"), Some(W8Bulk2938Spec::CreateTokenE47e3a40(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"exile_permanent\"}");
        let s31 = parse_exile_permanent_e48951ed_spec(6, &n31).expect("exile_permanent__e48951ed");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "exile_permanent__e48951ed", &n31).expect("dispatch"), Some(W8Bulk2938Spec::ExilePermanentE48951ed(ref d)) if d == &s31));
        let n32 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n1:granted:token:1\", \"event\": \"permanent.leave.self\", \"label\": \"When this token leaves the battlefield, it deals 2 damage to any target.\", \"schema_version\": 1, \"semantic_key\": \"e48a8160-cffe-4e00-a3e9-a59d7fc7b3a2:trigger:front:n1:granted:token:1\"}}], \"colors\": [], \"keywords\": [], \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact\"}, \"controller\": \"$controller\", \"name\": \"Munitions\", \"op\": \"create_token\", \"quantity\": 1}");
        let s32 = parse_create_token_e48a8160_spec(6, &n32).expect("create_token__e48a8160");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "create_token__e48a8160", &n32).expect("dispatch"), Some(W8Bulk2938Spec::CreateTokenE48a8160(ref d)) if d == &s32));
        let n33 = sample_payload("{\"op\": \"choose_option\", \"player\": \"$controller\", \"venture\": {\"mode\": \"ordinary\", \"schema_version\": 1}}");
        let s33 = parse_choose_option_spec(6, &n33).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "choose_option", &n33).expect("dispatch"), Some(W8Bulk2938Spec::ChooseOption(ref d)) if d == &s33));
        let n34 = sample_payload("{\"destination\": \"battlefield\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false}");
        let s34 = parse_self_zone_move_e49771ab_spec(6, &n34).expect("self_zone_move__e49771ab");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "self_zone_move__e49771ab", &n34).expect("dispatch"), Some(W8Bulk2938Spec::SelfZoneMoveE49771ab(ref d)) if d == &s34));
        let n35 = sample_payload("{\"card\": \"$target.0\", \"op\": \"exile_public_graveyard_card\", \"spell_pair\": \"graveyard-instant-sorcery:linked-free-casts-v1\"}");
        let s35 = parse_exile_public_graveyard_card_spec(6, &n35).expect("exile_public_graveyard_card");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "exile_public_graveyard_card", &n35).expect("dispatch"), Some(W8Bulk2938Spec::ExilePublicGraveyardCard(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": {\"amount\": 2, \"counter_name\": null, \"kind\": \"controller_draw_count_at_least\", \"schema_version\": 1}, \"count\": 0, \"declarations\": [\"block\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"prohibit\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"source_option\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-public-state-evasion-as-long-as-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}");
        let s36 = parse_ability_static_declaration_restriction_v1_spec(6, &n36).expect("ability.static.declaration-restriction.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "ability.static.declaration-restriction.v1", &n36).expect("dispatch"), Some(W8Bulk2938Spec::AbilityStaticDeclarationRestrictionV1(ref d)) if d == &s36));
        let n37 = sample_payload("{\"card\": \"$target.0\", \"op\": \"regenerate\"}");
        let s37 = parse_regenerate_spec(6, &n37).expect("regenerate");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "regenerate", &n37).expect("dispatch"), Some(W8Bulk2938Spec::Regenerate(ref d)) if d == &s37));
        let n38 = sample_payload("{\"amount\": 1, \"op\": \"lose_life\", \"player\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}");
        let s38 = parse_lose_life_e4ab5ee4_spec(6, &n38).expect("lose_life__e4ab5ee4");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "lose_life__e4ab5ee4", &n38).expect("dispatch"), Some(W8Bulk2938Spec::LoseLifeE4ab5ee4(ref d)) if d == &s38));
        let n39 = sample_payload("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}");
        let s39 = parse_damage_spec(6, &n39).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "damage", &n39).expect("dispatch"), Some(W8Bulk2938Spec::Damage(ref d)) if d == &s39));
        let n40 = sample_payload("{\"ability_id\": \"trigger:front:n1\", \"active_zones\": [\"battlefield\"], \"capability_dependencies\": [\"choice.modal.fixed_nonrepeating\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\", \"zone.move.fixed_private_hand_choice\", \"zone.reanimate.fixed_target\"], \"choices\": [], \"continuous_effects\": [], \"copy_behavior\": [], \"costs\": null, \"delayed_effects\": [], \"durations\": [], \"effect_nodes\": [], \"face_id\": \"front\", \"kind\": \"triggered\", \"label\": \"Scaretiller \u{2014} Whenever this creature becomes tapped, choose one \u{2014}\\n\u{2022} You may put a land card from your hand onto the battlefield tapped.\\n\u{2022} Return target land card from your graveyard to the battlefield tapped.\", \"linked_ability_ids\": [], \"modes\": [{\"definition\": {\"effects\": [{\"op\": \"put_card_from_hand\", \"player\": \"$controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"tapped\": true}], \"groups\": [], \"mechanics\": [\"fixed-private-hand-entry\", \"fixed-public-zone-move\"]}, \"mode_id\": \"mode_1\"}, {\"definition\": {\"effects\": [{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": true}], \"groups\": [{\"categories\": [\"card\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"owner_relation\": \"you\", \"types_any\": [\"land\"], \"zones\": [\"graveyard\"]}], \"mechanics\": [\"fixed-target-reanimation\", \"cr-115-targets\"]}, \"mode_id\": \"mode_2\"}], \"prevention_effects\": [], \"replacement_effects\": [], \"residual_ids\": [], \"runtime\": {\"coverage\": [\"generated_oracle_ir\", \"triggered_ability\", \"current_ability_fragment_required\", \"cr-603-handling-triggered-abilities\", \"fixed-typed-event-effect-trigger\", \"trigger-event-normalized-public-action\", \"fixed-nonrepeating-modal\", \"fixed-private-hand-entry\", \"fixed-public-zone-move\", \"fixed-target-reanimation\", \"cr-115-targets\"], \"destination\": null, \"event_condition\": {\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}, \"handlers\": [], \"notes\": \"\", \"provenance\": {\"authored_by\": \"oracle-ir-v1301\", \"capability_closure_fingerprint\": \"f8e5105efef5cf4a7cbbbd5d0b4484c4bbcda55b9279c57ddfa4f360e83714e3\", \"capability_profile\": \"commander_review\", \"capability_registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"dependency_trust\": \"capability_closure_verified\", \"face_id\": \"front\", \"review_status\": \"capability_closure_verified\", \"semantic_hash\": \"6912ef6f9230b90bac33fe1cc7c91c4f360e0fd1757b63c0fab733206b89b173\", \"source_oracle_hash\": \"24c4b666c8ce97801832ab81ee18c480e6268777c0a9bcd93846219353285751\", \"source_rulings_hash\": \"a69b0f6aa3bd1e32d575ba725eefa8a15da9c6635bc8c80eead90d9beafb4046\", \"source_span\": {\"end\": 194, \"line\": 1, \"start\": 0}, \"template_id\": \"fixed-typed-effect-tap-state-trigger-v1\"}, \"requires_arbiter\": false, \"semantic_schema_version\": 3, \"tests\": [\"oracle_template:fixed-typed-effect-tap-state-trigger-v1\"], \"trust_level\": \"trusted\", \"version\": 1}, \"semantic_key\": \"e4b32e47-5484-4ee9-bac3-4ba37558a56a:trigger:front:n1\", \"source_span\": {\"end\": 194, \"line\": 1, \"start\": 0}, \"static_effects\": [], \"targets\": {\"max_modes\": 1, \"min_modes\": 1, \"mode_count\": 1, \"modes\": {\"mode_1\": {\"effects\": [{\"op\": \"put_card_from_hand\", \"player\": \"$controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"tapped\": true}], \"groups\": [], \"mechanics\": [\"fixed-private-hand-entry\", \"fixed-public-zone-move\"]}, \"mode_2\": {\"effects\": [{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": true}], \"groups\": [{\"categories\": [\"card\"], \"count\": 1, \"id\": \"mode_2_target_1\", \"owner_relation\": \"you\", \"types_any\": [\"land\"], \"zones\": [\"graveyard\"]}], \"mechanics\": [\"fixed-target-reanimation\", \"cr-115-targets\"]}}}, \"timing_permissions\": {\"event\": \"permanent.tap\"}, \"triggers\": [{\"condition\": {\"field\": \"card\", \"op\": \"eq\", \"value\": \"$source.ref\"}, \"effect_nodes\": [], \"event\": \"permanent.tap\"}], \"trust_closure\": {\"blockers\": [], \"evidence_fingerprint\": \"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\", \"fingerprint\": \"f8e5105efef5cf4a7cbbbd5d0b4484c4bbcda55b9279c57ddfa4f360e83714e3\", \"profile\": \"commander_review\", \"reachable\": [\"attachment.aura.simple_object\", \"attachment.aura.typed_restriction\", \"choice.modal.fixed_nonrepeating\", \"target.revalidate_resolution\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\", \"zone.move.fixed_private_hand_choice\", \"zone.reanimate.fixed_target\"], \"registry_fingerprint\": \"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\", \"requested\": [\"choice.modal.fixed_nonrepeating\", \"trigger.effect.fixed_event\", \"trigger.event.normalized_public_action\", \"trigger.placement.apnap\", \"zone.change.destination_replacement\", \"zone.move.fixed_private_hand_choice\", \"zone.reanimate.fixed_target\"], \"trusted\": true}, \"zone_permissions\": []}");
        let s40 = parse_fixed_typed_effect_tap_state_trigger_v1_spec(6, &n40).expect("fixed-typed-effect-tap-state-trigger-v1");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "fixed-typed-effect-tap-state-trigger-v1", &n40).expect("dispatch"), Some(W8Bulk2938Spec::FixedTypedEffectTapStateTriggerV1(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"time\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s41 = parse_place_counters_spec(6, &n41).expect("place_counters");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "place_counters", &n41).expect("dispatch"), Some(W8Bulk2938Spec::PlaceCounters(ref d)) if d == &s41));
        let n42 = sample_payload("{\"destination\": \"battlefield\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_battlefield_version\": 1}");
        let s42 = parse_self_zone_move_e4b51c2d_spec(6, &n42).expect("self_zone_move__e4b51c2d");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "self_zone_move__e4b51c2d", &n42).expect("dispatch"), Some(W8Bulk2938Spec::SelfZoneMoveE4b51c2d(ref d)) if d == &s42));
        let n43 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"4\", \"toughness\": \"4\", \"type_line\": \"Token Creature \u{2014} Angel\"}, \"controller\": \"$controller\", \"name\": \"Angel Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s43 = parse_create_token_e4bacf1b_spec(6, &n43).expect("create_token__e4bacf1b");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "create_token__e4bacf1b", &n43).expect("dispatch"), Some(W8Bulk2938Spec::CreateTokenE4bacf1b(ref d)) if d == &s43));
        let n44 = sample_payload("{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s44 = parse_draw_spec(6, &n44).expect("draw");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "draw", &n44).expect("dispatch"), Some(W8Bulk2938Spec::Draw(ref d)) if d == &s44));
        let n45 = sample_payload("{\"hand_subtype\": \"elf\", \"look_count\": 6, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"schema_version\": 47}");
        let s45 = parse_fixed_library_selection_spec(6, &n45).expect("fixed_library_selection");
        assert!(matches!(dispatch_w8_bulk_2_9_38(6, "fixed_library_selection", &n45).expect("dispatch"), Some(W8Bulk2938Spec::FixedLibrarySelection(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"battlefield\", \"enters_tapped_override\": true, \"op\": \"search\", \"selector\": {\"supertypes\": [\"basic\"], \"types\": [\"land\"]}, \"shuffle_after\": true, \"zone\": \"library\"}");
        assert!(parse_search_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_38(5, "search", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_search_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("count");
        assert!(parse_search_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_search_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_38(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
