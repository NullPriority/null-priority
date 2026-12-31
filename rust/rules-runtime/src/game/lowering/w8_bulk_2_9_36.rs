//! W8_HOOKLIST:
//! Additive Wave 8Z-8 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 36)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `a` or `b`,
//! sorted by `oracle_id` ascending, slice `[180:225]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8z_08_bulk_2_9_36.json`).
//!
//! Covered families (45 total):
//!  1. `place_counters` (`PlaceCountersSpec`) - Domri's Ambush (a481f910-59a8-48b0-a8e4-c24675e1a67d)
//!  2. `move_public_zone_set` (`MovePublicZoneSetSpec`) - Stonespeaker Crystal (a494fcee-6885-434c-aad5-6f83640c4472)
//!  3. `damage` (`DamageSpec`) - Murderous Redcap (a498bc70-36e7-4454-bc44-906893df38b8)
//!  4. `delayed_trigger` (`DelayedTriggerSpec`) - Dual Strike (a498ca5f-7743-47b7-a57a-471efa1a99e8)
//!  5. `discover` (`DiscoverSpec`) - Hit the Mother Lode (a49900b3-cc34-428f-806d-71861dc8059d)
//!  6. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Pia, Determined Rebuilder (a49c0c64-ea87-44f4-9acf-e7181962aeb2)
//!  7. `continuous.basic_land_type.fixed-setting.v1` (`ContinuousBasicLandTypeFixedSettingV1Spec`) - Glaciers (a4a9c2bb-e6d0-4665-8b2f-e90c78784303)
//!  8. `lose_life` (`LoseLifeSpec`) - Liliana's Caress (a4aec0d6-13fa-4709-b1a9-2f483f032744)
//!  9. `apply_source_characteristics_until_end_of_turn` (`ApplySourceCharacteristicsUntilEndOfTurnSpec`) - Blitzball Stadium (a4b66fb3-16ea-4bf1-bce3-6df872e8883b)
//!  10. `life` (`LifeSpec`) - Sunhome Enforcer (a4c6f546-ad58-41ba-aadd-724958cd4611)
//!  11. `fixed_self_counter_keyword_action` (`FixedSelfCounterKeywordActionSpec`) - Aven Riftwatcher (a4d22abe-87c5-4f6b-ad14-4a7935883169)
//!  12. `continuous.attached.fixed-characteristics.v1` (`ContinuousAttachedFixedCharacteristicsV1Spec`) - Opaline Bracers (a4d6cb66-698d-4b76-b922-f799ad9d8805)
//!  13. `foul_tongue_shriek_attacking_drain` (`FoulTongueShriekAttackingDrainSpec`) - Foul-Tongue Shriek (a4dc1fea-427c-424c-99c8-af2e6d3ad2a9)
//!  14. `damage__a4ddd9e2` (`DamageA4ddd9e2Spec`) - Tyrant of Valakut (a4ddd9e2-ea59-4bba-bb2f-a655cabbb65c)
//!  15. `create_token` (`CreateTokenSpec`) - Gremlin Tamer (a4e34165-4e53-4c31-bf61-eb772bc3c054)
//!  16. `destroy_targets` (`DestroyTargetsSpec`) - Decimate (a4e5693f-12a0-451e-818d-d6efc7b4ed25)
//!  17. `connive` (`ConniveSpec`) - Psionic Snoop (a4e8d2ad-cce2-45de-b9a2-7ba3b1546efb)
//!  18. `replacement.zone.dynamic-self-entry-counter.v1` (`ReplacementZoneDynamicSelfEntryCounterV1Spec`) - Narnam Renegade (a4f99939-4b70-41ee-ad38-2dda56dbc9ce)
//!  19. `apply_source_characteristics_until_end_of_turn__a4faed58` (`ApplySourceCharacteristicsUntilEndOfTurnA4faed58Spec`) - The Blackstaff of Waterdeep (a4faed58-4b1b-4cab-8a12-4fcd20b320ab)
//!  20. `strata_scythe_imprint_etb` (`StrataScytheImprintEtbSpec`) - Strata Scythe (a500b724-bf28-47a3-b434-6efdebbcc04c)
//!  21. `continuous.control.attached-source.v1` (`ContinuousControlAttachedSourceV1Spec`) - Persuasion (a503d302-6b12-4d82-9ba6-73efbcb1b1a2)
//!  22. `choose_option` (`ChooseOptionSpec`) - Hidden Strings (a50737d7-dd2d-40da-817c-f913f76b5011)
//!  23. `choose_option__a50be01d` (`ChooseOptionA50be01dSpec`) - Toils of Night and Day (a50be01d-821f-4fdc-b12a-4a1a76432a21)
//!  24. `lose_life_each_opponent` (`LoseLifeEachOpponentSpec`) - Balemurk Leech (a511772c-3739-469d-a5a2-5827b7ce9b5c)
//!  25. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) - Mortipede (a5122d52-cebc-435b-a077-cc64376d7a86)
//!  26. `shuffle_into_library` (`ShuffleIntoLibrarySpec`) - Lightning Shrieker (a5196310-f449-4d5e-8ea8-901a83bad6ff)
//!  27. `place_counters__a51ec70d` (`PlaceCountersA51ec70dSpec`) - Predator Ooze (a51ec70d-1356-4403-a858-b99445bac54a)
//!  28. `damage_fixed_set` (`DamageFixedSetSpec`) - Magmaquake (a52037df-0be1-4c99-b9eb-b033157af203)
//!  29. `choose_damage_source` (`ChooseDamageSourceSpec`) - Samite Blessing (a524ae69-2594-467d-af0a-27b9984d4300)
//!  30. `create_token__a52a06aa` (`CreateTokenA52a06aaSpec`) - Timeless Witness (a52a06aa-56fc-4845-bbcd-a54f16369b34)
//!  31. `station` (`StationSpec`) - K'Vort-Class Raider (a52d7ab2-a750-4c3a-9f0c-999121aa81af)
//!  32. `offer_optional_mana_payment` (`OfferOptionalManaPaymentSpec`) - Niv-Mizzet, Ghost Counsel (a5350327-e84c-44b6-8359-87882e521048)
//!  33. `choose_option__a53baf90` (`ChooseOptionA53baf90Spec`) - Secret Door (a53baf90-8d0c-4900-9f24-893ad31628ec)
//!  34. `linked_exile_return` (`LinkedExileReturnSpec`) - The Best of Both Worlds (a53d9c36-a033-450b-a095-7645876c9ef3)
//!  35. `search` (`SearchSpec`) - Gamble (a54f0869-94c8-42af-9080-166efb9486a4)
//!  36. `life__a552edbe` (`LifeA552edbeSpec`) - Horned Cheetah (a552edbe-bd5d-4281-8d9f-d03f4b10815d)
//!  37. `ability.static.controller-player-target-protection.v1` (`AbilityStaticControllerPlayerTargetProtectionV1Spec`) - Keen-Eared Sentry (a5575201-0d73-43c4-9290-940bbaefc61b)
//!  38. `adjust_each_counter_kind_on_target` (`AdjustEachCounterKindOnTargetSpec`) - Quarry Hauler (a55bdb73-e17a-414d-b27f-dc53af2f345c)
//!  39. `exchange_text_boxes_duration` (`ExchangeTextBoxesDurationSpec`) - Exchange of Words (a55ef412-257b-4ecd-9440-4545521be938)
//!  40. `fixed_library_selection` (`FixedLibrarySelectionSpec`) - Explorer's Scope (a563ede9-b92f-4285-88f8-abcbdd017742)
//!  41. `continuous.characteristics.conditional-creature-type-removal.v1` (`ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec`) - Erebos, Bleak-Hearted (a5690dc9-f12e-4ecc-b528-f2f83c79c3c8)
//!  42. `mana` (`ManaSpec`) - Jaya Ballard (a56c5ca5-70eb-4d5f-8116-2acbe5f5a3cb)
//!  43. `offer_optional_mana_payment__a57d4a9d` (`OfferOptionalManaPaymentA57d4a9dSpec`) - Hasran Ogress (a57d4a9d-4ac5-4a68-adb9-a73754034d7c)
//!  44. `search__a5852994` (`SearchA5852994Spec`) - Final Parting (a5852994-d816-4e62-8a03-254223714544)
//!  45. `offer_optional_mana_payment__a5866d5e` (`OfferOptionalManaPaymentA5866d5eSpec`) - The Promise of Kahless (a5866d5e-ee03-4bca-9964-0d391eae9011)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_36;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_36_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_36::dispatch_w8_bulk_2_9_36`
//!      (or directly to `super::w8_bulk_2_9_36::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_36_SCHEMA_VERSION: u16 = 6;

const K01_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K02_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K03_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K04_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K05_DISCOVER_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K06_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K07_CONTINUOUS_BASIC_LAND_TYPE_FIXED_SETTING_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "setting"];
const K08_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["ability_fragments", "card", "exclude_source", "keywords", "op", "printed_only", "schema_version"];
const K10_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K11_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K12_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const K13_FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_EXACT_KEYS: &[&str] = &["op", "player", "version"];
const K14_DAMAGE_A4DDD9E2_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K15_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K16_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op", "target_roles"];
const K17_CONNIVE_EXACT_KEYS: &[&str] = &["card", "op", "player", "spec"];
const K18_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K19_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A4FAED58_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version", "while_source_remains_tapped"];
const K20_STRATA_SCYTHE_IMPRINT_ETB_EXACT_KEYS: &[&str] = &["op", "strata_scythe_version"];
const K21_CONTINUOUS_CONTROL_ATTACHED_SOURCE_V1_EXACT_KEYS: &[&str] = &["controller", "event", "handler_id", "schema_version"];
const K22_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "target", "then_by_choice"];
const K23_CHOOSE_OPTION_A50BE01D_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "target", "then_by_choice"];
const K24_LOSE_LIFE_EACH_OPPONENT_EXACT_KEYS: &[&str] = &["amount", "op"];
const K25_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K26_SHUFFLE_INTO_LIBRARY_EXACT_KEYS: &[&str] = &["end_step_source_owner_shuffle", "op"];
const K27_PLACE_COUNTERS_A51EC70D_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K28_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "groups", "op", "source"];
const K29_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K30_CREATE_TOKEN_A52A06AA_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K31_STATION_EXACT_KEYS: &[&str] = &["amount", "card", "op", "source"];
const K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version"];
const K33_CHOOSE_OPTION_A53BAF90_EXACT_KEYS: &[&str] = &["op", "player", "venture"];
const K34_LINKED_EXILE_RETURN_EXACT_KEYS: &[&str] = &["binding_id", "card", "linked_assimilation_chapter", "op"];
const K35_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K36_LIFE_A552EDBE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K37_ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "keyword", "schema_version"];
const K38_ADJUST_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];
const K39_EXCHANGE_TEXT_BOXES_DURATION_EXACT_KEYS: &[&str] = &["duration", "left", "mode", "op", "right", "schema_version"];
const K40_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["entry_tapped", "look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const K41_CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const K42_MANA_EXACT_KEYS: &[&str] = &["amount", "color", "op", "player", "source", "spend_restriction"];
const K43_OFFER_OPTIONAL_MANA_PAYMENT_A57D4A9D_EXACT_KEYS: &[&str] = &["cost", "declined_effects", "effects", "op", "payment", "player", "schema_version"];
const K44_SEARCH_A5852994_EXACT_KEYS: &[&str] = &["allocation", "count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const K45_OFFER_OPTIONAL_MANA_PAYMENT_A5866D5E_EXACT_KEYS: &[&str] = &["action", "op", "player", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
    pub target_seats: String,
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
pub struct DelayedTriggerSpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: i64,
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
pub struct DiscoverSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery {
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
pub struct ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery,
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
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeFixedSettingV1SpecSetting {
    pub basic_types: Vec<String>,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeFixedSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub setting: ContinuousBasicLandTypeFixedSettingV1SpecSetting,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpecAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub ability_fragments: Vec<ApplySourceCharacteristicsUntilEndOfTurnSpecAbilityFragmentsItem>,
    pub card: String,
    pub exclude_source: bool,
    pub keywords: Vec<Value>,
    pub op: String,
    pub printed_only: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecDelta {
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
pub struct LifeSpec {
    pub delta: LifeSpecDelta,
    pub op: String,
    pub player: String,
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
pub struct ContinuousAttachedFixedCharacteristicsV1SpecCondition {
    pub relation: String,
    pub types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1SpecModifierQuantity {
    pub counter_name: String,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: Option<Value>,
    pub schema_version: i64,
    pub scope: String,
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
    pub quantity: ContinuousAttachedFixedCharacteristicsV1SpecModifierQuantity,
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
pub struct FoulTongueShriekAttackingDrainSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageA4ddd9e2Spec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCharacteristics {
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
pub struct DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub target_roles: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpecSpec {
    pub count: i64,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub card: String,
    pub op: String,
    pub player: String,
    pub spec: ConniveSpecSpec,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnA4faed58SpecCharacteristics {
    pub base_power: i64,
    pub base_toughness: i64,
    pub card_types: Vec<String>,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnA4faed58Spec {
    pub card: String,
    pub characteristics: ApplySourceCharacteristicsUntilEndOfTurnA4faed58SpecCharacteristics,
    pub op: String,
    pub schema_version: i64,
    pub while_source_remains_tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StrataScytheImprintEtbSpec {
    pub op: String,
    pub strata_scythe_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousControlAttachedSourceV1Spec {
    pub controller: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceTapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceUntapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoice {
    pub decline: Vec<Value>,
    pub tap: Vec<ChooseOptionSpecThenByChoiceTapItem>,
    pub untap: Vec<ChooseOptionSpecThenByChoiceUntapItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub target: String,
    pub then_by_choice: ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA50be01dSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA50be01dSpecThenByChoiceTapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA50be01dSpecThenByChoiceUntapItem {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA50be01dSpecThenByChoice {
    pub decline: Vec<Value>,
    pub tap: Vec<ChooseOptionA50be01dSpecThenByChoiceTapItem>,
    pub untap: Vec<ChooseOptionA50be01dSpecThenByChoiceUntapItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA50be01dSpec {
    pub op: String,
    pub options: Vec<ChooseOptionA50be01dSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub target: String,
    pub then_by_choice: ChooseOptionA50be01dSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeEachOpponentSpec {
    pub amount: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub restriction: GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpec {
    pub end_step_source_owner_shuffle: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersA51ec70dSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpecGroupsItem {
    pub controller_relation: String,
    pub kind: String,
    pub query: Value,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: DamageFixedSetSpecAmount,
    pub groups: Vec<DamageFixedSetSpecGroupsItem>,
    pub op: String,
    pub source: String,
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
pub struct CreateTokenA52a06aaSpecCopySpecException {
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
pub struct CreateTokenA52a06aaSpecCopySpec {
    pub cleanup: String,
    pub exception: CreateTokenA52a06aaSpecCopySpecException,
    pub keyword_duration: String,
    pub origin: String,
    pub schema_version: i64,
    pub temporary_keywords: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA52a06aaSpec {
    pub controller: String,
    pub copy_spec: CreateTokenA52a06aaSpecCopySpec,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StationSpec {
    pub amount: String,
    pub card: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpecPayment {
    pub amount: String,
    pub kind: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA53baf90SpecVenture {
    pub mode: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionA53baf90Spec {
    pub op: String,
    pub player: String,
    pub venture: ChooseOptionA53baf90SpecVenture,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub card: String,
    pub linked_assimilation_chapter: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Map<String, Value>,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeA552edbeSpecDelta {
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
pub struct LifeA552edbeSpec {
    pub delta: LifeA552edbeSpecDelta,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticControllerPlayerTargetProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub keyword: String,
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
pub struct ExchangeTextBoxesDurationSpec {
    pub duration: String,
    pub left: String,
    pub mode: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceConditionQuantityQuery {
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
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceConditionQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<String>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceConditionQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: ContinuousCharacteristicsConditionalCreatureTypeRemovalV1SpecSourceConditionQuantity,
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
pub struct ManaSpec {
    pub amount: i64,
    pub color: String,
    pub op: String,
    pub player: String,
    pub source: String,
    pub spend_restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA57d4a9dSpecCost {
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
pub struct OfferOptionalManaPaymentA57d4a9dSpecDeclinedEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA57d4a9dSpecPaymentRequirements {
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
pub struct OfferOptionalManaPaymentA57d4a9dSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPaymentA57d4a9dSpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA57d4a9dSpec {
    pub cost: OfferOptionalManaPaymentA57d4a9dSpecCost,
    pub declined_effects: Vec<OfferOptionalManaPaymentA57d4a9dSpecDeclinedEffectsItem>,
    pub effects: Vec<Value>,
    pub op: String,
    pub payment: OfferOptionalManaPaymentA57d4a9dSpecPayment,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchA5852994SpecAllocation {
    pub first_count: i64,
    pub first_destination: String,
    pub first_tapped: bool,
    pub remainder_destination: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchA5852994SpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchA5852994Spec {
    pub allocation: SearchA5852994SpecAllocation,
    pub count: SearchA5852994SpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Map<String, Value>,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA5866d5eSpec {
    pub action: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Unified Enum
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2936Spec {
    PlaceCounters(PlaceCountersSpec),
    MovePublicZoneSet(MovePublicZoneSetSpec),
    Damage(DamageSpec),
    DelayedTrigger(DelayedTriggerSpec),
    Discover(DiscoverSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ContinuousBasicLandTypeFixedSettingV1(ContinuousBasicLandTypeFixedSettingV1Spec),
    LoseLife(LoseLifeSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    Life(LifeSpec),
    FixedSelfCounterKeywordAction(FixedSelfCounterKeywordActionSpec),
    ContinuousAttachedFixedCharacteristicsV1(ContinuousAttachedFixedCharacteristicsV1Spec),
    FoulTongueShriekAttackingDrain(FoulTongueShriekAttackingDrainSpec),
    DamageA4ddd9e2(DamageA4ddd9e2Spec),
    CreateToken(CreateTokenSpec),
    DestroyTargets(DestroyTargetsSpec),
    Connive(ConniveSpec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurnA4faed58(ApplySourceCharacteristicsUntilEndOfTurnA4faed58Spec),
    StrataScytheImprintEtb(StrataScytheImprintEtbSpec),
    ContinuousControlAttachedSourceV1(ContinuousControlAttachedSourceV1Spec),
    ChooseOption(ChooseOptionSpec),
    ChooseOptionA50be01d(ChooseOptionA50be01dSpec),
    LoseLifeEachOpponent(LoseLifeEachOpponentSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    ShuffleIntoLibrary(ShuffleIntoLibrarySpec),
    PlaceCountersA51ec70d(PlaceCountersA51ec70dSpec),
    DamageFixedSet(DamageFixedSetSpec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    CreateTokenA52a06aa(CreateTokenA52a06aaSpec),
    Station(StationSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ChooseOptionA53baf90(ChooseOptionA53baf90Spec),
    LinkedExileReturn(LinkedExileReturnSpec),
    Search(SearchSpec),
    LifeA552edbe(LifeA552edbeSpec),
    AbilityStaticControllerPlayerTargetProtectionV1(AbilityStaticControllerPlayerTargetProtectionV1Spec),
    AdjustEachCounterKindOnTarget(AdjustEachCounterKindOnTargetSpec),
    ExchangeTextBoxesDuration(ExchangeTextBoxesDurationSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec),
    Mana(ManaSpec),
    OfferOptionalManaPaymentA57d4a9d(OfferOptionalManaPaymentA57d4a9dSpec),
    SearchA5852994(SearchA5852994Spec),
    OfferOptionalManaPaymentA5866d5e(OfferOptionalManaPaymentA5866d5eSpec),
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (45)
// ---------------------------------------------------------------------------

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K01_PLACE_COUNTERS_EXACT_KEYS) {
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

pub fn parse_move_public_zone_set_spec(schema_version: u16, node: &Value) -> LoweringResult<MovePublicZoneSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "move_public_zone_set requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("move_public_zone_set spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K02_MOVE_PUBLIC_ZONE_SET_EXACT_KEYS) {
        return Err(LoweringError::native("move_public_zone_set spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("move_public_zone_set") => {}
        _ => {
            return Err(LoweringError::native("move_public_zone_set spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("move_public_zone_set spec deserialize failed: {err}")))
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K03_DAMAGE_EXACT_KEYS) {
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

pub fn parse_delayed_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<DelayedTriggerSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "delayed_trigger requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("delayed_trigger spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K04_DELAYED_TRIGGER_EXACT_KEYS) {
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

pub fn parse_discover_spec(schema_version: u16, node: &Value) -> LoweringResult<DiscoverSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "discover requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("discover spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K05_DISCOVER_EXACT_KEYS) {
        return Err(LoweringError::native("discover spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("discover") => {}
        _ => {
            return Err(LoweringError::native("discover spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("discover spec deserialize failed: {err}")))
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "modify_stats_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("modify_stats_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K06_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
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

pub fn parse_continuous_basic_land_type_fixed_setting_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousBasicLandTypeFixedSettingV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.basic_land_type.fixed-setting.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.basic_land_type.fixed-setting.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K07_CONTINUOUS_BASIC_LAND_TYPE_FIXED_SETTING_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.basic_land_type.fixed-setting.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.basic_land_type.fixed-setting.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.basic_land_type.fixed-setting.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.basic_land_type.fixed-setting.v1 spec deserialize failed: {err}")))
}

pub fn parse_lose_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "lose_life requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("lose_life spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K08_LOSE_LIFE_EXACT_KEYS) {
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

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_source_characteristics_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_source_characteristics_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K09_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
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

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "life requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("life spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K10_LIFE_EXACT_KEYS) {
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

pub fn parse_fixed_self_counter_keyword_action_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed_self_counter_keyword_action requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed_self_counter_keyword_action spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K11_FIXED_SELF_COUNTER_KEYWORD_ACTION_EXACT_KEYS) {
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

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.attached.fixed-characteristics.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.attached.fixed-characteristics.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K12_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_EXACT_KEYS) {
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

pub fn parse_foul_tongue_shriek_attacking_drain_spec(schema_version: u16, node: &Value) -> LoweringResult<FoulTongueShriekAttackingDrainSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "foul_tongue_shriek_attacking_drain requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("foul_tongue_shriek_attacking_drain spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K13_FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_EXACT_KEYS) {
        return Err(LoweringError::native("foul_tongue_shriek_attacking_drain spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("foul_tongue_shriek_attacking_drain") => {}
        _ => {
            return Err(LoweringError::native("foul_tongue_shriek_attacking_drain spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("foul_tongue_shriek_attacking_drain spec deserialize failed: {err}")))
}

pub fn parse_damage_a4ddd9e2_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageA4ddd9e2Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage__a4ddd9e2 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage__a4ddd9e2 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K14_DAMAGE_A4DDD9E2_EXACT_KEYS) {
        return Err(LoweringError::native("damage__a4ddd9e2 spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("damage") => {}
        _ => {
            return Err(LoweringError::native("damage__a4ddd9e2 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage__a4ddd9e2 spec deserialize failed: {err}")))
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "create_token requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("create_token spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K15_CREATE_TOKEN_EXACT_KEYS) {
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

pub fn parse_destroy_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "destroy_targets requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("destroy_targets spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K16_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native("destroy_targets spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("destroy_targets") => {}
        _ => {
            return Err(LoweringError::native("destroy_targets spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("destroy_targets spec deserialize failed: {err}")))
}

pub fn parse_connive_spec(schema_version: u16, node: &Value) -> LoweringResult<ConniveSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "connive requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("connive spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K17_CONNIVE_EXACT_KEYS) {
        return Err(LoweringError::native("connive spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("connive") => {}
        _ => {
            return Err(LoweringError::native("connive spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("connive spec deserialize failed: {err}")))
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "replacement.zone.dynamic-self-entry-counter.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("replacement.zone.dynamic-self-entry-counter.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K18_REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_EXACT_KEYS) {
        return Err(LoweringError::native("replacement.zone.dynamic-self-entry-counter.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("replacement.zone.dynamic-self-entry-counter.v1") => {}
        _ => {
            return Err(LoweringError::native("replacement.zone.dynamic-self-entry-counter.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("replacement.zone.dynamic-self-entry-counter.v1 spec deserialize failed: {err}")))
}

pub fn parse_apply_source_characteristics_until_end_of_turn_a4faed58_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnA4faed58Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "apply_source_characteristics_until_end_of_turn__a4faed58 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("apply_source_characteristics_until_end_of_turn__a4faed58 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K19_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A4FAED58_EXACT_KEYS) {
        return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn__a4faed58 spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("apply_source_characteristics_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("apply_source_characteristics_until_end_of_turn__a4faed58 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_source_characteristics_until_end_of_turn__a4faed58 spec deserialize failed: {err}")))
}

pub fn parse_strata_scythe_imprint_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<StrataScytheImprintEtbSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "strata_scythe_imprint_etb requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("strata_scythe_imprint_etb spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K20_STRATA_SCYTHE_IMPRINT_ETB_EXACT_KEYS) {
        return Err(LoweringError::native("strata_scythe_imprint_etb spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("strata_scythe_imprint_etb") => {}
        _ => {
            return Err(LoweringError::native("strata_scythe_imprint_etb spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("strata_scythe_imprint_etb spec deserialize failed: {err}")))
}

pub fn parse_continuous_control_attached_source_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousControlAttachedSourceV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.control.attached-source.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.control.attached-source.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K21_CONTINUOUS_CONTROL_ATTACHED_SOURCE_V1_EXACT_KEYS) {
        return Err(LoweringError::native("continuous.control.attached-source.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("continuous.control.attached-source.v1") => {}
        _ => {
            return Err(LoweringError::native("continuous.control.attached-source.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("continuous.control.attached-source.v1 spec deserialize failed: {err}")))
}

pub fn parse_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_option requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_option spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K22_CHOOSE_OPTION_EXACT_KEYS) {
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

pub fn parse_choose_option_a50be01d_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionA50be01dSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_option__a50be01d requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_option__a50be01d spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K23_CHOOSE_OPTION_A50BE01D_EXACT_KEYS) {
        return Err(LoweringError::native("choose_option__a50be01d spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_option") => {}
        _ => {
            return Err(LoweringError::native("choose_option__a50be01d spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_option__a50be01d spec deserialize failed: {err}")))
}

pub fn parse_lose_life_each_opponent_spec(schema_version: u16, node: &Value) -> LoweringResult<LoseLifeEachOpponentSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "lose_life_each_opponent requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("lose_life_each_opponent spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K24_LOSE_LIFE_EACH_OPPONENT_EXACT_KEYS) {
        return Err(LoweringError::native("lose_life_each_opponent spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("lose_life_each_opponent") => {}
        _ => {
            return Err(LoweringError::native("lose_life_each_opponent spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("lose_life_each_opponent spec deserialize failed: {err}")))
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "grant_declaration_restriction_until_end_of_turn requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("grant_declaration_restriction_until_end_of_turn spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K25_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("grant_declaration_restriction_until_end_of_turn spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("grant_declaration_restriction_until_end_of_turn") => {}
        _ => {
            return Err(LoweringError::native("grant_declaration_restriction_until_end_of_turn spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("grant_declaration_restriction_until_end_of_turn spec deserialize failed: {err}")))
}

pub fn parse_shuffle_into_library_spec(schema_version: u16, node: &Value) -> LoweringResult<ShuffleIntoLibrarySpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "shuffle_into_library requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("shuffle_into_library spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K26_SHUFFLE_INTO_LIBRARY_EXACT_KEYS) {
        return Err(LoweringError::native("shuffle_into_library spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("shuffle_into_library") => {}
        _ => {
            return Err(LoweringError::native("shuffle_into_library spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("shuffle_into_library spec deserialize failed: {err}")))
}

pub fn parse_place_counters_a51ec70d_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersA51ec70dSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "place_counters__a51ec70d requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("place_counters__a51ec70d spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K27_PLACE_COUNTERS_A51EC70D_EXACT_KEYS) {
        return Err(LoweringError::native("place_counters__a51ec70d spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("place_counters") => {}
        _ => {
            return Err(LoweringError::native("place_counters__a51ec70d spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("place_counters__a51ec70d spec deserialize failed: {err}")))
}

pub fn parse_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "damage_fixed_set requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("damage_fixed_set spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K28_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native("damage_fixed_set spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("damage_fixed_set") => {}
        _ => {
            return Err(LoweringError::native("damage_fixed_set spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage_fixed_set spec deserialize failed: {err}")))
}

pub fn parse_choose_damage_source_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseDamageSourceSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_damage_source requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_damage_source spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K29_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS) {
        return Err(LoweringError::native("choose_damage_source spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_damage_source") => {}
        _ => {
            return Err(LoweringError::native("choose_damage_source spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_damage_source spec deserialize failed: {err}")))
}

pub fn parse_create_token_a52a06aa_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenA52a06aaSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "create_token__a52a06aa requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("create_token__a52a06aa spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K30_CREATE_TOKEN_A52A06AA_EXACT_KEYS) {
        return Err(LoweringError::native("create_token__a52a06aa spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("create_token") => {}
        _ => {
            return Err(LoweringError::native("create_token__a52a06aa spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token__a52a06aa spec deserialize failed: {err}")))
}

pub fn parse_station_spec(schema_version: u16, node: &Value) -> LoweringResult<StationSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "station requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("station spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K31_STATION_EXACT_KEYS) {
        return Err(LoweringError::native("station spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("station") => {}
        _ => {
            return Err(LoweringError::native("station spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("station spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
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

pub fn parse_choose_option_a53baf90_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionA53baf90Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_option__a53baf90 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("choose_option__a53baf90 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K33_CHOOSE_OPTION_A53BAF90_EXACT_KEYS) {
        return Err(LoweringError::native("choose_option__a53baf90 spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("choose_option") => {}
        _ => {
            return Err(LoweringError::native("choose_option__a53baf90 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_option__a53baf90 spec deserialize failed: {err}")))
}

pub fn parse_linked_exile_return_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "linked_exile_return requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("linked_exile_return spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K34_LINKED_EXILE_RETURN_EXACT_KEYS) {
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

pub fn parse_search_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "search requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("search spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K35_SEARCH_EXACT_KEYS) {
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

pub fn parse_life_a552edbe_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeA552edbeSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "life__a552edbe requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("life__a552edbe spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K36_LIFE_A552EDBE_EXACT_KEYS) {
        return Err(LoweringError::native("life__a552edbe spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("life") => {}
        _ => {
            return Err(LoweringError::native("life__a552edbe spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("life__a552edbe spec deserialize failed: {err}")))
}

pub fn parse_ability_static_controller_player_target_protection_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticControllerPlayerTargetProtectionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "ability.static.controller-player-target-protection.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("ability.static.controller-player-target-protection.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K37_ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native("ability.static.controller-player-target-protection.v1 spec has missing or unexpected keys"));
    }
    match map.get("handler_id").and_then(Value::as_str) {
        Some("ability.static.controller-player-target-protection.v1") => {}
        _ => {
            return Err(LoweringError::native("ability.static.controller-player-target-protection.v1 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("ability.static.controller-player-target-protection.v1 spec deserialize failed: {err}")))
}

pub fn parse_adjust_each_counter_kind_on_target_spec(schema_version: u16, node: &Value) -> LoweringResult<AdjustEachCounterKindOnTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "adjust_each_counter_kind_on_target requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("adjust_each_counter_kind_on_target spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K38_ADJUST_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native("adjust_each_counter_kind_on_target spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("adjust_each_counter_kind_on_target") => {}
        _ => {
            return Err(LoweringError::native("adjust_each_counter_kind_on_target spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("adjust_each_counter_kind_on_target spec deserialize failed: {err}")))
}

pub fn parse_exchange_text_boxes_duration_spec(schema_version: u16, node: &Value) -> LoweringResult<ExchangeTextBoxesDurationSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "exchange_text_boxes_duration requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("exchange_text_boxes_duration spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K39_EXCHANGE_TEXT_BOXES_DURATION_EXACT_KEYS) {
        return Err(LoweringError::native("exchange_text_boxes_duration spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("exchange_text_boxes_duration") => {}
        _ => {
            return Err(LoweringError::native("exchange_text_boxes_duration spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("exchange_text_boxes_duration spec deserialize failed: {err}")))
}

pub fn parse_fixed_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "fixed_library_selection requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("fixed_library_selection spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K40_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native("fixed_library_selection spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("fixed_library_selection") => {}
        _ => {
            return Err(LoweringError::native("fixed_library_selection spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("fixed_library_selection spec deserialize failed: {err}")))
}

pub fn parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "continuous.characteristics.conditional-creature-type-removal.v1 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("continuous.characteristics.conditional-creature-type-removal.v1 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K41_CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_EXACT_KEYS) {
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

pub fn parse_mana_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "mana requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("mana spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K42_MANA_EXACT_KEYS) {
        return Err(LoweringError::native("mana spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("mana") => {}
        _ => {
            return Err(LoweringError::native("mana spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("mana spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_mana_payment_a57d4a9d_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentA57d4a9dSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment__a57d4a9d requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment__a57d4a9d spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K43_OFFER_OPTIONAL_MANA_PAYMENT_A57D4A9D_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment__a57d4a9d spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("offer_optional_mana_payment") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_mana_payment__a57d4a9d spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_mana_payment__a57d4a9d spec deserialize failed: {err}")))
}

pub fn parse_search_a5852994_spec(schema_version: u16, node: &Value) -> LoweringResult<SearchA5852994Spec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "search__a5852994 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("search__a5852994 spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K44_SEARCH_A5852994_EXACT_KEYS) {
        return Err(LoweringError::native("search__a5852994 spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("search") => {}
        _ => {
            return Err(LoweringError::native("search__a5852994 spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("search__a5852994 spec deserialize failed: {err}")))
}

pub fn parse_offer_optional_mana_payment_a5866d5e_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentA5866d5eSpec> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "offer_optional_mana_payment__a5866d5e requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("offer_optional_mana_payment__a5866d5e spec must be a JSON object")
    })?;
    if !has_exact_keys(map, K45_OFFER_OPTIONAL_MANA_PAYMENT_A5866D5E_EXACT_KEYS) {
        return Err(LoweringError::native("offer_optional_mana_payment__a5866d5e spec has missing or unexpected keys"));
    }
    match map.get("op").and_then(Value::as_str) {
        Some("offer_optional_mana_payment") => {}
        _ => {
            return Err(LoweringError::native("offer_optional_mana_payment__a5866d5e spec tag mismatch"));
        }
    }
    serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_mana_payment__a5866d5e spec deserialize failed: {err}")))
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_36(
    schema_version: u16,
    key: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2936Spec>> {
    if schema_version < MIN_W8_BULK_2_9_36_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_36 requires schema_version >= {} (got {})",
            MIN_W8_BULK_2_9_36_SCHEMA_VERSION,
            schema_version
        )));
    }
    match key {
        "place_counters" => Ok(Some(W8Bulk2936Spec::PlaceCounters(parse_place_counters_spec(schema_version, node)?))),
        "move_public_zone_set" => Ok(Some(W8Bulk2936Spec::MovePublicZoneSet(parse_move_public_zone_set_spec(schema_version, node)?))),
        "damage" => Ok(Some(W8Bulk2936Spec::Damage(parse_damage_spec(schema_version, node)?))),
        "delayed_trigger" => Ok(Some(W8Bulk2936Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, node)?))),
        "discover" => Ok(Some(W8Bulk2936Spec::Discover(parse_discover_spec(schema_version, node)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2936Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?))),
        "continuous.basic_land_type.fixed-setting.v1" => Ok(Some(W8Bulk2936Spec::ContinuousBasicLandTypeFixedSettingV1(parse_continuous_basic_land_type_fixed_setting_v1_spec(schema_version, node)?))),
        "lose_life" => Ok(Some(W8Bulk2936Spec::LoseLife(parse_lose_life_spec(schema_version, node)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2936Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?))),
        "life" => Ok(Some(W8Bulk2936Spec::Life(parse_life_spec(schema_version, node)?))),
        "fixed_self_counter_keyword_action" => Ok(Some(W8Bulk2936Spec::FixedSelfCounterKeywordAction(parse_fixed_self_counter_keyword_action_spec(schema_version, node)?))),
        "continuous.attached.fixed-characteristics.v1" => Ok(Some(W8Bulk2936Spec::ContinuousAttachedFixedCharacteristicsV1(parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?))),
        "foul_tongue_shriek_attacking_drain" => Ok(Some(W8Bulk2936Spec::FoulTongueShriekAttackingDrain(parse_foul_tongue_shriek_attacking_drain_spec(schema_version, node)?))),
        "damage__a4ddd9e2" => Ok(Some(W8Bulk2936Spec::DamageA4ddd9e2(parse_damage_a4ddd9e2_spec(schema_version, node)?))),
        "create_token" => Ok(Some(W8Bulk2936Spec::CreateToken(parse_create_token_spec(schema_version, node)?))),
        "destroy_targets" => Ok(Some(W8Bulk2936Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?))),
        "connive" => Ok(Some(W8Bulk2936Spec::Connive(parse_connive_spec(schema_version, node)?))),
        "replacement.zone.dynamic-self-entry-counter.v1" => Ok(Some(W8Bulk2936Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, node)?))),
        "apply_source_characteristics_until_end_of_turn__a4faed58" => Ok(Some(W8Bulk2936Spec::ApplySourceCharacteristicsUntilEndOfTurnA4faed58(parse_apply_source_characteristics_until_end_of_turn_a4faed58_spec(schema_version, node)?))),
        "strata_scythe_imprint_etb" => Ok(Some(W8Bulk2936Spec::StrataScytheImprintEtb(parse_strata_scythe_imprint_etb_spec(schema_version, node)?))),
        "continuous.control.attached-source.v1" => Ok(Some(W8Bulk2936Spec::ContinuousControlAttachedSourceV1(parse_continuous_control_attached_source_v1_spec(schema_version, node)?))),
        "choose_option" => Ok(Some(W8Bulk2936Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?))),
        "choose_option__a50be01d" => Ok(Some(W8Bulk2936Spec::ChooseOptionA50be01d(parse_choose_option_a50be01d_spec(schema_version, node)?))),
        "lose_life_each_opponent" => Ok(Some(W8Bulk2936Spec::LoseLifeEachOpponent(parse_lose_life_each_opponent_spec(schema_version, node)?))),
        "grant_declaration_restriction_until_end_of_turn" => Ok(Some(W8Bulk2936Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, node)?))),
        "shuffle_into_library" => Ok(Some(W8Bulk2936Spec::ShuffleIntoLibrary(parse_shuffle_into_library_spec(schema_version, node)?))),
        "place_counters__a51ec70d" => Ok(Some(W8Bulk2936Spec::PlaceCountersA51ec70d(parse_place_counters_a51ec70d_spec(schema_version, node)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2936Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, node)?))),
        "choose_damage_source" => Ok(Some(W8Bulk2936Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, node)?))),
        "create_token__a52a06aa" => Ok(Some(W8Bulk2936Spec::CreateTokenA52a06aa(parse_create_token_a52a06aa_spec(schema_version, node)?))),
        "station" => Ok(Some(W8Bulk2936Spec::Station(parse_station_spec(schema_version, node)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2936Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, node)?))),
        "choose_option__a53baf90" => Ok(Some(W8Bulk2936Spec::ChooseOptionA53baf90(parse_choose_option_a53baf90_spec(schema_version, node)?))),
        "linked_exile_return" => Ok(Some(W8Bulk2936Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, node)?))),
        "search" => Ok(Some(W8Bulk2936Spec::Search(parse_search_spec(schema_version, node)?))),
        "life__a552edbe" => Ok(Some(W8Bulk2936Spec::LifeA552edbe(parse_life_a552edbe_spec(schema_version, node)?))),
        "ability.static.controller-player-target-protection.v1" => Ok(Some(W8Bulk2936Spec::AbilityStaticControllerPlayerTargetProtectionV1(parse_ability_static_controller_player_target_protection_v1_spec(schema_version, node)?))),
        "adjust_each_counter_kind_on_target" => Ok(Some(W8Bulk2936Spec::AdjustEachCounterKindOnTarget(parse_adjust_each_counter_kind_on_target_spec(schema_version, node)?))),
        "exchange_text_boxes_duration" => Ok(Some(W8Bulk2936Spec::ExchangeTextBoxesDuration(parse_exchange_text_boxes_duration_spec(schema_version, node)?))),
        "fixed_library_selection" => Ok(Some(W8Bulk2936Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, node)?))),
        "continuous.characteristics.conditional-creature-type-removal.v1" => Ok(Some(W8Bulk2936Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version, node)?))),
        "mana" => Ok(Some(W8Bulk2936Spec::Mana(parse_mana_spec(schema_version, node)?))),
        "offer_optional_mana_payment__a57d4a9d" => Ok(Some(W8Bulk2936Spec::OfferOptionalManaPaymentA57d4a9d(parse_offer_optional_mana_payment_a57d4a9d_spec(schema_version, node)?))),
        "search__a5852994" => Ok(Some(W8Bulk2936Spec::SearchA5852994(parse_search_a5852994_spec(schema_version, node)?))),
        "offer_optional_mana_payment__a5866d5e" => Ok(Some(W8Bulk2936Spec::OfferOptionalManaPaymentA5866d5e(parse_offer_optional_mana_payment_a5866d5e_spec(schema_version, node)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 real corpus payloads + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_and_dispatches_group_01_to_05() {
        let n1: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s1 = parse_place_counters_spec(6, &n1).expect("place_counters");
        let d1 = dispatch_w8_bulk_2_9_36(6, "place_counters", &n1).expect("dispatch").expect("matched");
        assert_eq!(d1, W8Bulk2936Spec::PlaceCounters(s1));
        let n2: Value = serde_json::from_str("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"exile\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 1, \"seat_relation\": \"target_players\", \"target_seat\": null, \"target_seats\": \"$targets\"}, \"source\": \"$source\"}").expect("valid json");
        let s2 = parse_move_public_zone_set_spec(6, &n2).expect("move_public_zone_set");
        let d2 = dispatch_w8_bulk_2_9_36(6, "move_public_zone_set", &n2).expect("dispatch").expect("matched");
        assert_eq!(d2, W8Bulk2936Spec::MovePublicZoneSet(s2));
        let n3: Value = serde_json::from_str("{\"amount\": {\"binding_id\": null, \"characteristic\": \"power\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 1}, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s3 = parse_damage_spec(6, &n3).expect("damage");
        let d3 = dispatch_w8_bulk_2_9_36(6, "damage", &n3).expect("dispatch").expect("matched");
        assert_eq!(d3, W8Bulk2936Spec::Damage(s3));
        let n4: Value = serde_json::from_str("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": 4, \"schema_version\": 1, \"scope\": \"instant_or_sorcery\"}, \"op\": \"delayed_trigger\"}").expect("valid json");
        let s4 = parse_delayed_trigger_spec(6, &n4).expect("delayed_trigger");
        let d4 = dispatch_w8_bulk_2_9_36(6, "delayed_trigger", &n4).expect("dispatch").expect("matched");
        assert_eq!(d4, W8Bulk2936Spec::DelayedTrigger(s4));
        let n5: Value = serde_json::from_str("{\"amount\": 10, \"op\": \"discover\", \"player\": \"$controller\", \"schema_version\": 2}").expect("valid json");
        let s5 = parse_discover_spec(6, &n5).expect("discover");
        let d5 = dispatch_w8_bulk_2_9_36(6, "discover", &n5).expect("dispatch").expect("matched");
        assert_eq!(d5, W8Bulk2936Spec::Discover(s5));
    }

    #[test]
    fn parses_and_dispatches_group_06_to_10() {
        let n6: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}, \"toughness\": 0}").expect("valid json");
        let s6 = parse_modify_stats_until_end_of_turn_spec(6, &n6).expect("modify_stats_until_end_of_turn");
        let d6 = dispatch_w8_bulk_2_9_36(6, "modify_stats_until_end_of_turn", &n6).expect("dispatch").expect("matched");
        assert_eq!(d6, W8Bulk2936Spec::ModifyStatsUntilEndOfTurn(s6));
        let n7: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.basic_land_type.fixed-setting.v1\", \"schema_version\": 1, \"setting\": {\"basic_types\": [\"plains\"], \"scope\": \"all_mountains\"}}").expect("valid json");
        let s7 = parse_continuous_basic_land_type_fixed_setting_v1_spec(6, &n7).expect("continuous.basic_land_type.fixed-setting.v1");
        let d7 = dispatch_w8_bulk_2_9_36(6, "continuous.basic_land_type.fixed-setting.v1", &n7).expect("dispatch").expect("matched");
        assert_eq!(d7, W8Bulk2936Spec::ContinuousBasicLandTypeFixedSettingV1(s7));
        let n8: Value = serde_json::from_str("{\"amount\": 2, \"op\": \"lose_life\", \"player\": \"$context.previous_controller\"}").expect("valid json");
        let s8 = parse_lose_life_spec(6, &n8).expect("lose_life");
        let d8 = dispatch_w8_bulk_2_9_36(6, "lose_life", &n8).expect("dispatch").expect("matched");
        assert_eq!(d8, W8Bulk2936Spec::LoseLife(s8));
        let n9: Value = serde_json::from_str("{\"ability_fragments\": [{\"kind\": \"granted_triggered\", \"value\": {\"ability_id\": \"trigger:front:n2:granted\", \"event\": \"damage.dealt.self\", \"label\": \"Whenever this creature deals combat damage to a player, draw a card for each kind of counter on it\", \"schema_version\": 1, \"semantic_key\": \"a4b66fb3-16ea-4bf1-bce3-6df872e8883b:trigger:front:n2:granted\"}}], \"card\": \"$target.0\", \"exclude_source\": false, \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"printed_only\": false, \"schema_version\": 7}").expect("valid json");
        let s9 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n9).expect("apply_source_characteristics_until_end_of_turn");
        let d9 = dispatch_w8_bulk_2_9_36(6, "apply_source_characteristics_until_end_of_turn", &n9).expect("dispatch").expect("matched");
        assert_eq!(d9, W8Bulk2936Spec::ApplySourceCharacteristicsUntilEndOfTurn(s9));
        let n10: Value = serde_json::from_str("{\"delta\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s10 = parse_life_spec(6, &n10).expect("life");
        let d10 = dispatch_w8_bulk_2_9_36(6, "life", &n10).expect("dispatch").expect("matched");
        assert_eq!(d10, W8Bulk2936Spec::Life(s10));
    }

    #[test]
    fn parses_and_dispatches_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"action\": \"vanishing_upkeep\", \"amount\": 1, \"op\": \"fixed_self_counter_keyword_action\", \"source\": \"$source\"}").expect("valid json");
        let s11 = parse_fixed_self_counter_keyword_action_spec(6, &n11).expect("fixed_self_counter_keyword_action");
        let d11 = dispatch_w8_bulk_2_9_36(6, "fixed_self_counter_keyword_action", &n11).expect("dispatch").expect("matched");
        assert_eq!(d11, W8Bulk2936Spec::FixedSelfCounterKeywordAction(s11));
        let n12: Value = serde_json::from_str("{\"condition\": {\"relation\": \"source_attached_object\", \"types_all\": [\"creature\"]}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.attached.fixed-characteristics.v1\", \"modifier\": {\"add_abilities\": [], \"add_ability_fragments\": [], \"add_rules_text\": [], \"base_power\": null, \"base_toughness\": null, \"color_operations\": [], \"power\": 0, \"quantity\": {\"counter_name\": \"charge\", \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": null, \"schema_version\": 1, \"scope\": \"source_counter\"}, \"quantity_power\": 1, \"quantity_toughness\": 1, \"remove_abilities\": [], \"remove_all_abilities\": false, \"toughness\": 0, \"type_operations\": []}, \"schema_version\": 1}").expect("valid json");
        let s12 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n12).expect("continuous.attached.fixed-characteristics.v1");
        let d12 = dispatch_w8_bulk_2_9_36(6, "continuous.attached.fixed-characteristics.v1", &n12).expect("dispatch").expect("matched");
        assert_eq!(d12, W8Bulk2936Spec::ContinuousAttachedFixedCharacteristicsV1(s12));
        let n13: Value = serde_json::from_str("{\"op\": \"foul_tongue_shriek_attacking_drain\", \"player\": \"$controller\", \"version\": 1}").expect("valid json");
        let s13 = parse_foul_tongue_shriek_attacking_drain_spec(6, &n13).expect("foul_tongue_shriek_attacking_drain");
        let d13 = dispatch_w8_bulk_2_9_36(6, "foul_tongue_shriek_attacking_drain", &n13).expect("dispatch").expect("matched");
        assert_eq!(d13, W8Bulk2936Spec::FoulTongueShriekAttackingDrain(s13));
        let n14: Value = serde_json::from_str("{\"amount\": 3, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s14 = parse_damage_a4ddd9e2_spec(6, &n14).expect("damage__a4ddd9e2");
        let d14 = dispatch_w8_bulk_2_9_36(6, "damage__a4ddd9e2", &n14).expect("dispatch").expect("matched");
        assert_eq!(d14, W8Bulk2936Spec::DamageA4ddd9e2(s14));
        let n15: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"R\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Gremlin\"}, \"controller\": \"$controller\", \"name\": \"Gremlin Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s15 = parse_create_token_spec(6, &n15).expect("create_token");
        let d15 = dispatch_w8_bulk_2_9_36(6, "create_token", &n15).expect("dispatch").expect("matched");
        assert_eq!(d15, W8Bulk2936Spec::CreateToken(s15));
    }

    #[test]
    fn parses_and_dispatches_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 4, \"op\": \"destroy_targets\", \"target_roles\": true}").expect("valid json");
        let s16 = parse_destroy_targets_spec(6, &n16).expect("destroy_targets");
        let d16 = dispatch_w8_bulk_2_9_36(6, "destroy_targets", &n16).expect("dispatch").expect("matched");
        assert_eq!(d16, W8Bulk2936Spec::DestroyTargets(s16));
        let n17: Value = serde_json::from_str("{\"card\": \"$source\", \"op\": \"connive\", \"player\": \"$source.connive_controller\", \"spec\": {\"count\": 1, \"schema_version\": 1}}").expect("valid json");
        let s17 = parse_connive_spec(6, &n17).expect("connive");
        let d17 = dispatch_w8_bulk_2_9_36(6, "connive", &n17).expect("dispatch").expect("matched");
        assert_eq!(d17, W8Bulk2936Spec::Connive(s17));
        let n18: Value = serde_json::from_str("{\"amount_spec\": {\"calculation\": \"fixed_if_at_least\", \"coefficient\": 1, \"minimum\": 1, \"offset\": 0, \"quantity\": null, \"value_source\": \"controller_permanents_left\"}, \"counter_name\": \"+1/+1\", \"event\": \"zone.change\", \"handler_id\": \"replacement.zone.dynamic-self-entry-counter.v1\", \"rule_id\": \"614.1c\", \"schema_version\": 1}").expect("valid json");
        let s18 = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &n18).expect("replacement.zone.dynamic-self-entry-counter.v1");
        let d18 = dispatch_w8_bulk_2_9_36(6, "replacement.zone.dynamic-self-entry-counter.v1", &n18).expect("dispatch").expect("matched");
        assert_eq!(d18, W8Bulk2936Spec::ReplacementZoneDynamicSelfEntryCounterV1(s18));
        let n19: Value = serde_json::from_str("{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 4, \"base_toughness\": 4, \"card_types\": [\"Artifact\", \"Creature\"], \"colors\": null, \"creature_subtypes\": null, \"keywords\": [], \"remove_all_abilities\": false, \"retain_creature_subtypes\": false, \"retain_types\": true, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2, \"while_source_remains_tapped\": true}").expect("valid json");
        let s19 = parse_apply_source_characteristics_until_end_of_turn_a4faed58_spec(6, &n19).expect("apply_source_characteristics_until_end_of_turn__a4faed58");
        let d19 = dispatch_w8_bulk_2_9_36(6, "apply_source_characteristics_until_end_of_turn__a4faed58", &n19).expect("dispatch").expect("matched");
        assert_eq!(d19, W8Bulk2936Spec::ApplySourceCharacteristicsUntilEndOfTurnA4faed58(s19));
        let n20: Value = serde_json::from_str("{\"op\": \"strata_scythe_imprint_etb\", \"strata_scythe_version\": 1}").expect("valid json");
        let s20 = parse_strata_scythe_imprint_etb_spec(6, &n20).expect("strata_scythe_imprint_etb");
        let d20 = dispatch_w8_bulk_2_9_36(6, "strata_scythe_imprint_etb", &n20).expect("dispatch").expect("matched");
        assert_eq!(d20, W8Bulk2936Spec::StrataScytheImprintEtb(s20));
    }

    #[test]
    fn parses_and_dispatches_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"controller\": \"source_controller\", \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.control.attached-source.v1\", \"schema_version\": 1}").expect("valid json");
        let s21 = parse_continuous_control_attached_source_v1_spec(6, &n21).expect("continuous.control.attached-source.v1");
        let d21 = dispatch_w8_bulk_2_9_36(6, "continuous.control.attached-source.v1", &n21).expect("dispatch").expect("matched");
        assert_eq!(d21, W8Bulk2936Spec::ContinuousControlAttachedSourceV1(s21));
        let n22: Value = serde_json::from_str("{\"op\": \"choose_option\", \"options\": [{\"id\": \"tap\", \"label\": \"Tap\"}, {\"id\": \"untap\", \"label\": \"Untap\"}, {\"id\": \"decline\", \"label\": \"Leave unchanged\"}], \"player\": \"$controller\", \"prompt\": \"Tap, untap, or leave the target unchanged.\", \"target\": \"$target_group.clause_0.0\", \"then_by_choice\": {\"decline\": [], \"tap\": [{\"card\": \"$target_group.clause_0.0\", \"op\": \"tap\"}], \"untap\": [{\"card\": \"$target_group.clause_0.0\", \"op\": \"untap\"}]}}").expect("valid json");
        let s22 = parse_choose_option_spec(6, &n22).expect("choose_option");
        let d22 = dispatch_w8_bulk_2_9_36(6, "choose_option", &n22).expect("dispatch").expect("matched");
        assert_eq!(d22, W8Bulk2936Spec::ChooseOption(s22));
        let n23: Value = serde_json::from_str("{\"op\": \"choose_option\", \"options\": [{\"id\": \"tap\", \"label\": \"Tap\"}, {\"id\": \"untap\", \"label\": \"Untap\"}, {\"id\": \"decline\", \"label\": \"Leave unchanged\"}], \"player\": \"$controller\", \"prompt\": \"Tap, untap, or leave the target unchanged.\", \"target\": \"$target_group.clause_0.0\", \"then_by_choice\": {\"decline\": [], \"tap\": [{\"card\": \"$target_group.clause_0.0\", \"op\": \"tap\"}], \"untap\": [{\"card\": \"$target_group.clause_0.0\", \"op\": \"untap\"}]}}").expect("valid json");
        let s23 = parse_choose_option_a50be01d_spec(6, &n23).expect("choose_option__a50be01d");
        let d23 = dispatch_w8_bulk_2_9_36(6, "choose_option__a50be01d", &n23).expect("dispatch").expect("matched");
        assert_eq!(d23, W8Bulk2936Spec::ChooseOptionA50be01d(s23));
        let n24: Value = serde_json::from_str("{\"amount\": 1, \"op\": \"lose_life_each_opponent\"}").expect("valid json");
        let s24 = parse_lose_life_each_opponent_spec(6, &n24).expect("lose_life_each_opponent");
        let d24 = dispatch_w8_bulk_2_9_36(6, "lose_life_each_opponent", &n24).expect("dispatch").expect("matched");
        assert_eq!(d24, W8Bulk2936Spec::LoseLifeEachOpponent(s24));
        let n25: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": {\"kind\": \"all_able_blockers\", \"schema_version\": 1}}").expect("valid json");
        let s25 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n25).expect("grant_declaration_restriction_until_end_of_turn");
        let d25 = dispatch_w8_bulk_2_9_36(6, "grant_declaration_restriction_until_end_of_turn", &n25).expect("dispatch").expect("matched");
        assert_eq!(d25, W8Bulk2936Spec::GrantDeclarationRestrictionUntilEndOfTurn(s25));
    }

    #[test]
    fn parses_and_dispatches_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"end_step_source_owner_shuffle\": \"$context.end_step_source_owner_shuffle\", \"op\": \"shuffle_into_library\"}").expect("valid json");
        let s26 = parse_shuffle_into_library_spec(6, &n26).expect("shuffle_into_library");
        let d26 = dispatch_w8_bulk_2_9_36(6, "shuffle_into_library", &n26).expect("dispatch").expect("matched");
        assert_eq!(d26, W8Bulk2936Spec::ShuffleIntoLibrary(s26));
        let n27: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        let s27 = parse_place_counters_a51ec70d_spec(6, &n27).expect("place_counters__a51ec70d");
        let d27 = dispatch_w8_bulk_2_9_36(6, "place_counters__a51ec70d", &n27).expect("dispatch").expect("matched");
        assert_eq!(d27, W8Bulk2936Spec::PlaceCountersA51ec70d(s27));
        let n28: Value = serde_json::from_str("{\"amount\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"groups\": [{\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [\"flying\"], \"known_to_actor\": null, \"minimum_color_count\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, {\"controller_relation\": \"any\", \"kind\": \"permanents\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"planeswalker\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}], \"op\": \"damage_fixed_set\", \"source\": \"$source\"}").expect("valid json");
        let s28 = parse_damage_fixed_set_spec(6, &n28).expect("damage_fixed_set");
        let d28 = dispatch_w8_bulk_2_9_36(6, "damage_fixed_set", &n28).expect("dispatch").expect("matched");
        assert_eq!(d28, W8Bulk2936Spec::DamageFixedSet(s28));
        let n29: Value = serde_json::from_str("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"next_instance\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}").expect("valid json");
        let s29 = parse_choose_damage_source_spec(6, &n29).expect("choose_damage_source");
        let d29 = dispatch_w8_bulk_2_9_36(6, "choose_damage_source", &n29).expect("dispatch").expect("matched");
        assert_eq!(d29, W8Bulk2936Spec::ChooseDamageSource(s29));
        let n30: Value = serde_json::from_str("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [\"zombie\"], \"colors\": [\"B\"], \"creature_subtypes\": null, \"power\": 4, \"remove_legendary\": false, \"remove_mana_cost\": true, \"schema_version\": 2, \"toughness\": 4}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 1, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s30 = parse_create_token_a52a06aa_spec(6, &n30).expect("create_token__a52a06aa");
        let d30 = dispatch_w8_bulk_2_9_36(6, "create_token__a52a06aa", &n30).expect("dispatch").expect("matched");
        assert_eq!(d30, W8Bulk2936Spec::CreateTokenA52a06aa(s30));
    }

    #[test]
    fn parses_and_dispatches_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"amount\": \"$station.power\", \"card\": \"$source.zone_object\", \"op\": \"station\", \"source\": \"$source\"}").expect("valid json");
        let s31 = parse_station_spec(6, &n31).expect("station");
        let d31 = dispatch_w8_bulk_2_9_36(6, "station", &n31).expect("dispatch").expect("matched");
        assert_eq!(d31, W8Bulk2936Spec::Station(s31));
        let n32: Value = serde_json::from_str("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": \"$context.amount\", \"kind\": \"life_gain_equal_life_draw\"}, \"player\": \"$controller\", \"schema_version\": 20}").expect("valid json");
        let s32 = parse_offer_optional_mana_payment_spec(6, &n32).expect("offer_optional_mana_payment");
        let d32 = dispatch_w8_bulk_2_9_36(6, "offer_optional_mana_payment", &n32).expect("dispatch").expect("matched");
        assert_eq!(d32, W8Bulk2936Spec::OfferOptionalManaPayment(s32));
        let n33: Value = serde_json::from_str("{\"op\": \"choose_option\", \"player\": \"$controller\", \"venture\": {\"mode\": \"ordinary\", \"schema_version\": 1}}").expect("valid json");
        let s33 = parse_choose_option_a53baf90_spec(6, &n33).expect("choose_option__a53baf90");
        let d33 = dispatch_w8_bulk_2_9_36(6, "choose_option__a53baf90", &n33).expect("dispatch").expect("matched");
        assert_eq!(d33, W8Bulk2936Spec::ChooseOptionA53baf90(s33));
        let n34: Value = serde_json::from_str("{\"binding_id\": \"ability-exile:c1ff7b0bf9741f1856791080\", \"card\": \"$target.0\", \"linked_assimilation_chapter\": 1, \"op\": \"linked_exile_return\"}").expect("valid json");
        let s34 = parse_linked_exile_return_spec(6, &n34).expect("linked_exile_return");
        let d34 = dispatch_w8_bulk_2_9_36(6, "linked_exile_return", &n34).expect("dispatch").expect("matched");
        assert_eq!(d34, W8Bulk2936Spec::LinkedExileReturn(s34));
        let n35: Value = serde_json::from_str("{\"count\": {\"maximum\": 1, \"minimum\": 1}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": false, \"schema_version\": 20, \"selector\": {}, \"shuffle_after\": false, \"shuffle_before_placement\": false, \"zone\": \"library\"}").expect("valid json");
        let s35 = parse_search_spec(6, &n35).expect("search");
        let d35 = dispatch_w8_bulk_2_9_36(6, "search", &n35).expect("dispatch").expect("matched");
        assert_eq!(d35, W8Bulk2936Spec::Search(s35));
    }

    #[test]
    fn parses_and_dispatches_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"delta\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_event_amount\", \"schema_version\": 1}, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s36 = parse_life_a552edbe_spec(6, &n36).expect("life__a552edbe");
        let d36 = dispatch_w8_bulk_2_9_36(6, "life__a552edbe", &n36).expect("dispatch").expect("matched");
        assert_eq!(d36, W8Bulk2936Spec::LifeA552edbe(s36));
        let n37: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"ability.static.controller-player-target-protection.v1\", \"keyword\": \"hexproof\", \"schema_version\": 1}").expect("valid json");
        let s37 = parse_ability_static_controller_player_target_protection_v1_spec(6, &n37).expect("ability.static.controller-player-target-protection.v1");
        let d37 = dispatch_w8_bulk_2_9_36(6, "ability.static.controller-player-target-protection.v1", &n37).expect("dispatch").expect("matched");
        assert_eq!(d37, W8Bulk2936Spec::AbilityStaticControllerPlayerTargetProtectionV1(s37));
        let n38: Value = serde_json::from_str("{\"op\": \"adjust_each_counter_kind_on_target\", \"schema_version\": 1, \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s38 = parse_adjust_each_counter_kind_on_target_spec(6, &n38).expect("adjust_each_counter_kind_on_target");
        let d38 = dispatch_w8_bulk_2_9_36(6, "adjust_each_counter_kind_on_target", &n38).expect("dispatch").expect("matched");
        assert_eq!(d38, W8Bulk2936Spec::AdjustEachCounterKindOnTarget(s38));
        let n39: Value = serde_json::from_str("{\"duration\": \"until_source_battlefield_exit\", \"left\": \"$target.0\", \"mode\": \"exchange_boxes\", \"op\": \"exchange_text_boxes_duration\", \"right\": \"$target.1\", \"schema_version\": 1}").expect("valid json");
        let s39 = parse_exchange_text_boxes_duration_spec(6, &n39).expect("exchange_text_boxes_duration");
        let d39 = dispatch_w8_bulk_2_9_36(6, "exchange_text_boxes_duration", &n39).expect("dispatch").expect("matched");
        assert_eq!(d39, W8Bulk2936Spec::ExchangeTextBoxesDuration(s39));
        let n40: Value = serde_json::from_str("{\"entry_tapped\": true, \"look_count\": 1, \"maximum\": 1, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": false, \"remainder_destination\": \"keep_top\", \"remainder_order\": \"chosen\", \"schema_version\": 7, \"selected_destination\": \"battlefield\", \"selected_reveal\": false, \"selection_policy\": \"up_to_matching\"}").expect("valid json");
        let s40 = parse_fixed_library_selection_spec(6, &n40).expect("fixed_library_selection");
        let d40 = dispatch_w8_bulk_2_9_36(6, "fixed_library_selection", &n40).expect("dispatch").expect("matched");
        assert_eq!(d40, W8Bulk2936Spec::FixedLibrarySelection(s40));
    }

    #[test]
    fn parses_and_dispatches_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.conditional-creature-type-removal.v1\", \"schema_version\": 1, \"source_condition\": {\"amount\": 4, \"counter_name\": null, \"kind\": \"query_count_at_most\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [\"B\"], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"reduction\": \"devotion\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}}").expect("valid json");
        let s41 = parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(6, &n41).expect("continuous.characteristics.conditional-creature-type-removal.v1");
        let d41 = dispatch_w8_bulk_2_9_36(6, "continuous.characteristics.conditional-creature-type-removal.v1", &n41).expect("dispatch").expect("matched");
        assert_eq!(d41, W8Bulk2936Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(s41));
        let n42: Value = serde_json::from_str("{\"amount\": 3, \"color\": \"R\", \"op\": \"mana\", \"player\": \"$controller\", \"source\": \"$source\", \"spend_restriction\": \"mana-restriction-v1|spell.types_any=instant,sorcery\"}").expect("valid json");
        let s42 = parse_mana_spec(6, &n42).expect("mana");
        let d42 = dispatch_w8_bulk_2_9_36(6, "mana", &n42).expect("dispatch").expect("matched");
        assert_eq!(d42, W8Bulk2936Spec::Mana(s42));
        let n43: Value = serde_json::from_str("{\"cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"declined_effects\": [{\"amount\": 3, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$controller\"}], \"effects\": [], \"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 2, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 2}").expect("valid json");
        let s43 = parse_offer_optional_mana_payment_a57d4a9d_spec(6, &n43).expect("offer_optional_mana_payment__a57d4a9d");
        let d43 = dispatch_w8_bulk_2_9_36(6, "offer_optional_mana_payment__a57d4a9d", &n43).expect("dispatch").expect("matched");
        assert_eq!(d43, W8Bulk2936Spec::OfferOptionalManaPaymentA57d4a9d(s43));
        let n44: Value = serde_json::from_str("{\"allocation\": {\"first_count\": 1, \"first_destination\": \"hand\", \"first_tapped\": false, \"remainder_destination\": \"graveyard\"}, \"count\": {\"maximum\": 2, \"minimum\": 2}, \"destination\": \"hand\", \"op\": \"search\", \"reveal\": false, \"schema_version\": 5, \"selector\": {}, \"shuffle_after\": true, \"shuffle_before_placement\": false, \"zone\": \"library\"}").expect("valid json");
        let s44 = parse_search_a5852994_spec(6, &n44).expect("search__a5852994");
        let d44 = dispatch_w8_bulk_2_9_36(6, "search__a5852994", &n44).expect("dispatch").expect("matched");
        assert_eq!(d44, W8Bulk2936Spec::SearchA5852994(s44));
        let n45: Value = serde_json::from_str("{\"action\": \"sacrifice_subtype_return_others\", \"op\": \"offer_optional_mana_payment\", \"player\": \"$controller\", \"schema_version\": 65}").expect("valid json");
        let s45 = parse_offer_optional_mana_payment_a5866d5e_spec(6, &n45).expect("offer_optional_mana_payment__a5866d5e");
        let d45 = dispatch_w8_bulk_2_9_36(6, "offer_optional_mana_payment__a5866d5e", &n45).expect("dispatch").expect("matched");
        assert_eq!(d45, W8Bulk2936Spec::OfferOptionalManaPaymentA5866d5e(s45));
    }

    #[test]
    fn rejects_old_schema_unknown_keys_and_tag_mismatch() {
        let valid: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid json");
        assert!(parse_place_counters_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_36(5, "place_counters", &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_36(6, "__unregistered_key", &valid).expect("ok").is_none());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_place_counters_spec(6, &extra).is_err());
        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_place_counters_spec(6, &wrong_tag).is_err());
    }
}
