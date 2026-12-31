//! W8_HOOKLIST:
//! Additive Wave 9A-10 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 44)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (excluding
//! `p2_*` and `card_level_only`) whose `oracle_id` begins with hex `a` or `b`,
//! sorted by `oracle_id` ascending, slice `[225:270]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_10_bulk_2_9_44.json`).
//!
//! Covered families (45 total):
//!  1. `offer_optional_mana_payment__a5e54d2b` (`OfferOptionalManaPaymentA5e54d2bSpec`) - The Gitrog Monster (a5e54d2b-aad8-4ddd-af4b-13668913762b)
//!  2. `ability.static.enchant.v1` (`AbilityStaticEnchantV1Spec`) - Witness Protection (a5f5e71e-83a7-468d-829a-6392b764c76e)
//!  3. `destroy_all` (`DestroyAllSpec`) - Celestial Kirin (a5f7967e-d357-4ab6-96ac-77262864f280)
//!  4. `create_token__a5fdc358` (`CreateTokenA5fdc358Spec`) - Hungry Lynx (a5fdc358-25de-4a5b-b965-53a01df6019c)
//!  5. `draw__a60348fa` (`DrawA60348faSpec`) - Choking Tethers (a60348fa-b182-4667-9e38-15bdf3511f82)
//!  6. `damage` (`DamageSpec`) - Psychic Venom (a60422e8-f2f4-4c37-a0f4-eedad27eb08c)
//!  7. `discard_whole_hands` (`DiscardWholeHandsSpec`) - Blood for the Blood God! (a6079dff-9479-4665-aba5-2cddefb9a2bc)
//!  8. `tap` (`TapSpec`) - Encase in Ice (a61277d6-a27d-45d1-ba2a-7afe1b8f5ce1)
//!  9. `place_counters_on_targets` (`PlaceCountersOnTargetsSpec`) - Ajani, Mentor of Heroes (a612bd38-069f-4bdc-9aa6-c172435e3841)
//!  10. `reanimate` (`ReanimateSpec`) - Ironsoul Enforcer (a613b00e-d6e8-4470-a7dc-5eab5e48dce0)
//!  11. `choose_cards_apnap__a61ceda1` (`ChooseCardsApnapA61ceda1Spec`) - Tainted Aether (a61ceda1-5993-479e-945f-15753eeb7049)
//!  12. `put_card_from_hand` (`PutCardFromHandSpec`) - Loam Dweller (a61f7653-4c55-472f-b37c-617b94d0fecd)
//!  13. `grant_declaration_restriction_until_end_of_turn` (`GrantDeclarationRestrictionUntilEndOfTurnSpec`) - Departed Deckhand (a620a765-97ba-4687-acfd-4dec7da75d9f)
//!  14. `ability.activated.mana.fixed-output.v1` (`AbilityActivatedManaFixedOutputV1Spec`) - Reckless Barbarian (a621ae15-122a-4e11-bfcf-11dfc09784c0)
//!  15. `linked_exile_return__a628186d` (`LinkedExileReturnA628186dSpec`) - Worldgorger Dragon (a628186d-b7d9-40a5-9ae2-fbc9d2a14c7c)
//!  16. `modify_stats_until_end_of_turn` (`ModifyStatsUntilEndOfTurnSpec`) - Death Wind (a636b62a-340b-444d-9161-f6d3367b745c)
//!  17. `cast_targeted_graveyard_spell` (`CastTargetedGraveyardSpellSpec`) - Torrential Gearhulk (a6395447-677d-4c39-8eda-2d57e527c94e)
//!  18. `apply_if_public_condition` (`ApplyIfPublicConditionSpec`) - Accumulate Wisdom (a63eb744-71c4-447d-9372-c3a734f022c5)
//!  19. `move_public_zone_set__a6436330` (`MovePublicZoneSetA6436330Spec`) - Calamity's Wake (a6436330-f35a-4d31-9230-03e0c62f9e7e)
//!  20. `create_damage_prevention_shield` (`CreateDamagePreventionShieldSpec`) - Kitsune Bonesetter (a64684bc-61b2-4261-8749-fc8cae9e2fd5)
//!  21. `choose_option` (`ChooseOptionSpec`) - Breaking Point (a648b9ed-810a-41db-af40-3b5b4658db90)
//!  22. `ability.activated.mana.selected-cost.v3` (`AbilityActivatedManaSelectedCostV3Spec`) - Master of Dark Rites (a65250f6-55e2-47ed-a355-d690047db6f2)
//!  23. `offer_optional_mana_payment__a6543f71` (`OfferOptionalManaPaymentA6543f71Spec`) - Gateway Plaza (a6543f71-0326-4e1f-b58f-9ce325d5d036)
//!  24. `create_token__a659c29f` (`CreateTokenA659c29fSpec`) - Rocky Roads (a659c29f-aaca-44c5-8426-cdafcb195f86)
//!  25. `grant_keyword_until_end_of_turn` (`GrantKeywordUntilEndOfTurnSpec`) - Helium Squirter (a65ba9bd-1bc6-41c1-a2a4-04b97a5e9541)
//!  26. `apply_source_characteristics_until_end_of_turn__a6605c50` (`ApplySourceCharacteristicsUntilEndOfTurnA6605c50Spec`) - Cerulean Wisps (a6605c50-558e-417c-8c75-6c45b06d6e13)
//!  27. `create_token__a66f8b44` (`CreateTokenA66f8b44Spec`) - Malcolm, Keen-Eyed Navigator (a66f8b44-0163-4456-b152-4acefab896a4)
//!  28. `apply_source_characteristics_until_end_of_turn__a671f8ca` (`ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpec`) - Veteran's Armaments (a671f8ca-1177-4511-9d51-ca4ff12a5104)
//!  29. `place_counters__a6763205` (`PlaceCountersA6763205Spec`) - Mephidross Vampire (a6763205-47c7-4d7f-be8c-2f69e8321048)
//!  30. `destroy_targets` (`DestroyTargetsSpec`) - Reckless Spite (a684df3a-5441-4daa-86d1-c47a91b35e6a)
//!  31. `place_counters__a6861402` (`PlaceCountersA6861402Spec`) - Ordeal of Heliod (a6861402-4819-4d85-8b60-677471f40d7d)
//!  32. `draw__a6872d7a` (`DrawA6872d7aSpec`) - Symbiotic Deployment (a6872d7a-b647-4baf-bd1e-06707ccbb71a)
//!  33. `move` (`MoveSpec`) - Banishing Stroke (a6898364-c29e-4b97-a500-344efa3ec24a)
//!  34. `return_graveyard_card_to_owner_hand` (`ReturnGraveyardCardToOwnerHandSpec`) - Despondency (a68ac1ba-f51e-446c-abf0-7a2bd4d65a8c)
//!  35. `move_public_zone_set__a69a24d0` (`MovePublicZoneSetA69a24d0Spec`) - Raise the Past (a69a24d0-ca58-4a44-8af1-a3bd1608d2f9)
//!  36. `offer_optional_effect` (`OfferOptionalEffectSpec`) - Superior Foes of Spider-Man (a6a7af21-e52c-4f7f-a57f-bd365d075966)
//!  37. `linked_exile_return__a6a7bf77` (`LinkedExileReturnA6a7bf77Spec`) - Y'shtola Rhul (a6a7bf77-0560-4572-a826-3bc9df1f78d1)
//!  38. `station` (`StationSpec`) - The Seriema (a6bcec1f-f515-4e63-9e84-8eb04cc582ff)
//!  39. `choose_cards_apnap__a6c05941` (`ChooseCardsApnapA6c05941Spec`) - Liliana Vess (a6c05941-2cfb-4dac-a7c0-ab808187eb7c)
//!  40. `add_types_until_end_of_turn` (`AddTypesUntilEndOfTurnSpec`) - Rolling Hamsphere (a6c3aa17-8338-4daa-889e-d36dc715e546)
//!  41. `opponent_choose_lone_blocker` (`OpponentChooseLoneBlockerSpec`) - Goblin War Cry (a6c8c660-2b06-4395-8c86-dd540760d9ae)
//!  42. `destroy` (`DestroySpec`) - Assassin's Ink (a6d95d26-48d8-4a97-9a42-f492a61300c9)
//!  43. `create_token__a6eb06dc` (`CreateTokenA6eb06dcSpec`) - Usher of the Fallen (a6eb06dc-a62d-4fdb-b336-e304d8d68c92)
//!  44. `ability.static.counter-prohibition.v1` (`AbilityStaticCounterProhibitionV1Spec`) - Melira, Sylvok Outcast (a6f72f15-d103-49fb-a808-054b278d00a8)
//!  45. `life` (`LifeSpec`) - Skullcrack (a6fc0b0c-9ba2-47f2-ab92-26fd20d0f86d)
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_44;`
//! 2. `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!      When `ctx.schema_version >= MIN_W8_BULK_2_9_44_SCHEMA_VERSION`, route
//!      each family key above through `super::w8_bulk_2_9_44::dispatch_w8_bulk_2_9_44`
//!      (or directly to `super::w8_bulk_2_9_44::parse_<family>_spec`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_44_SCHEMA_VERSION: u16 = 6;

const K01_OFFER_OPTIONAL_MANA_PAYMENT_A5E54D2B_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K02_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K03_DESTROY_ALL_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K04_CREATE_TOKEN_A5FDC358_EXACT_KEYS: &[&str] = &["characteristics", "name", "op", "quantity", "target"];
const K05_DRAW_A60348FA_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K06_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K07_DISCARD_WHOLE_HANDS_EXACT_KEYS: &[&str] = &["actor", "op", "players"];
const K08_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K09_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "schema_version", "source"];
const K10_REANIMATE_EXACT_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K11_CHOOSE_CARDS_APNAP_A61CEDA1_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K12_PUT_CARD_FROM_HAND_EXACT_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const K13_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "restriction"];
const K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K15_LINKED_EXILE_RETURN_A628186D_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K16_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K17_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "owned_entry_instant_cast_version", "owner_relation", "player"];
const K18_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K19_MOVE_PUBLIC_ZONE_SET_A6436330_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K20_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS: &[&str] = &["amount", "duration", "mode", "op", "source", "subject"];
const K21_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["collective_source_damage", "op", "options", "player", "prompt", "result"];
const K22_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K23_OFFER_OPTIONAL_MANA_PAYMENT_A6543F71_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K24_CREATE_TOKEN_A659C29F_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K25_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "keyword", "op"];
const K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A6605C50_EXACT_KEYS: &[&str] = &["card", "color_mode", "colors", "duration", "op", "schema_version"];
const K27_CREATE_TOKEN_A66F8B44_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A671F8CA_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K29_PLACE_COUNTERS_A6763205_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K30_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K31_PLACE_COUNTERS_A6861402_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K32_DRAW_A6872D7A_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K33_MOVE_EXACT_KEYS: &[&str] = &["card", "destination", "op", "position"];
const K34_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "expected_zone_change_counter", "op", "schema_version"];
const K35_MOVE_PUBLIC_ZONE_SET_A69A24D0_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K36_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "optional_latest_cast_exile_version", "player"];
const K37_LINKED_EXILE_RETURN_A6A7BF77_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K38_STATION_EXACT_KEYS: &[&str] = &["amount", "card", "op", "source"];
const K39_CHOOSE_CARDS_APNAP_A6C05941_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const K40_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "types"];
const K41_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS: &[&str] = &["op", "opponent_choose_lone_blocker_version", "player", "restriction"];
const K42_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K43_CREATE_TOKEN_A6EB06DC_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K44_ABILITY_STATIC_COUNTER_PROHIBITION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K45_LIFE_EXACT_KEYS: &[&str] = &["op", "source", "temporary_life_gain_prohibition"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA5e54d2bSpecPaymentPredicate {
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
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA5e54d2bSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: OfferOptionalManaPaymentA5e54d2bSpecPaymentPredicate,
    pub requirements: Option<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA5e54d2bSpec {
    pub op: String,
    pub payment: OfferOptionalManaPaymentA5e54d2bSpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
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
pub struct DestroyAllSpecSetManaValueFilterValue {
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
    pub types_all: Vec<Value>,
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
pub struct CreateTokenA5fdc358SpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA5fdc358Spec {
    pub characteristics: CreateTokenA5fdc358SpecCharacteristics,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawA60348faSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpecTarget {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: DamageSpecTarget,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardWholeHandsSpec {
    pub actor: String,
    pub op: String,
    pub players: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: TapSpecCard,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpecAmount {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: PlaceCountersOnTargetsSpecAmount,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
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
pub struct ChooseCardsApnapA61ceda1SpecPredicate {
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
pub struct ChooseCardsApnapA61ceda1Spec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapA61ceda1SpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpecQuery {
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
pub struct PutCardFromHandSpec {
    pub op: String,
    pub player: String,
    pub query: PutCardFromHandSpecQuery,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurnSpecRestriction {
    pub except_matching: bool,
    pub kind: String,
    pub quality: String,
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle {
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
pub struct AbilityActivatedManaFixedOutputV1SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaFixedOutputV1SpecAbilityModesItemBundle,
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
pub struct LinkedExileReturnA628186dSpecSpec {
    pub batch_departure_scope: String,
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: i64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnA628186dSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturnA628186dSpecSpec,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: String,
    pub toughness: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub owned_entry_instant_cast_version: i64,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionQuantityQuery {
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
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecConditionQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: ApplyIfPublicConditionSpecConditionQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecCondition {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: ApplyIfPublicConditionSpecConditionQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpecEffectsItem {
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
pub struct ApplyIfPublicConditionSpecOtherwiseEffectsItem {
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
pub struct MovePublicZoneSetA6436330SpecSetQuery {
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
pub struct MovePublicZoneSetA6436330SpecSet {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MovePublicZoneSetA6436330SpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetA6436330Spec {
    pub op: String,
    pub set: MovePublicZoneSetA6436330SpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpec {
    pub amount: i64,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub source: String,
    pub subject: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecCollectiveSourceDamage {
    pub amount: i64,
    pub audience: String,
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
pub struct ChooseOptionSpecResultSetQuery {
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
pub struct ChooseOptionSpecResultSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: ChooseOptionSpecResultSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecResult {
    pub op: String,
    pub regeneration_prohibited: bool,
    pub set: ChooseOptionSpecResultSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub collective_source_damage: ChooseOptionSpecCollectiveSourceDamage,
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub player: String,
    pub prompt: String,
    pub result: ChooseOptionSpecResult,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItemPredicate {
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
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItemPredicate,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityManaCost {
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityModesItemBundle {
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityModesItem {
    pub bundle: AbilityActivatedManaSelectedCostV3SpecAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3SpecAbility {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSelectedCostV3SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaSelectedCostV3SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3Spec {
    pub ability: AbilityActivatedManaSelectedCostV3SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA6543f71SpecPaymentRequirements {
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
pub struct OfferOptionalManaPaymentA6543f71SpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPaymentA6543f71SpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentA6543f71Spec {
    pub op: String,
    pub payment: OfferOptionalManaPaymentA6543f71SpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA659c29fSpecCharacteristicsAbilityFragmentsItemValue {
    pub amount: i64,
    pub saddle_mounts: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA659c29fSpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: CreateTokenA659c29fSpecCharacteristicsAbilityFragmentsItemValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA659c29fSpecCharacteristics {
    pub ability_fragments: Vec<CreateTokenA659c29fSpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<Value>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA659c29fSpec {
    pub characteristics: CreateTokenA659c29fSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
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
pub struct ApplySourceCharacteristicsUntilEndOfTurnA6605c50Spec {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA66f8b44SpecCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA66f8b44Spec {
    pub characteristics: CreateTokenA66f8b44SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPowerQuantityQuery {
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPowerQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughnessQuantityQuery {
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
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughnessQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Vec<Value>,
    pub op: String,
    pub power: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecPower,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersA6763205Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersA6861402Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawA6872d7aSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub expected_zone_change_counter: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetA69a24d0SpecSetQuery {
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
    pub mana_value_max: i64,
    pub minimum_color_count: Option<Value>,
    pub numeric_characteristic: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub subtypes_any: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetA69a24d0SpecSet {
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MovePublicZoneSetA69a24d0SpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetA69a24d0Spec {
    pub op: String,
    pub set: MovePublicZoneSetA69a24d0SpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpecEffectsItem {
    pub op: String,
    pub play_until_next_exile_by_actor: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Vec<OfferOptionalEffectSpecEffectsItem>,
    pub op: String,
    pub optional_latest_cast_exile_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnA6a7bf77SpecSpec {
    pub controller: String,
    pub entry_counters: Vec<Value>,
    pub keywords: Vec<Value>,
    pub schema_version: i64,
    pub tapped: bool,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnA6a7bf77Spec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: LinkedExileReturnA6a7bf77SpecSpec,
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
pub struct ChooseCardsApnapA6c05941SpecPredicate {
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
pub struct ChooseCardsApnapA6c05941Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: ChooseCardsApnapA6c05941SpecPredicate,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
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
pub struct OpponentChooseLoneBlockerSpec {
    pub op: String,
    pub opponent_choose_lone_blocker_version: i64,
    pub player: String,
    pub restriction: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA6eb06dcSpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenA6eb06dcSpec {
    pub characteristics: CreateTokenA6eb06dcSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCounterProhibitionV1SpecFragmentValue {
    pub counter_name: String,
    pub relation: String,
    pub schema_version: i64,
    pub target_kind: String,
    pub types_any: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCounterProhibitionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticCounterProhibitionV1SpecFragmentValue,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCounterProhibitionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticCounterProhibitionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpecTemporaryLifeGainProhibition {
    pub affected_player_relation: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub op: String,
    pub source: String,
    pub temporary_life_gain_prohibition: LifeSpecTemporaryLifeGainProhibition,
}

// ---------------------------------------------------------------------------
// Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_offer_optional_mana_payment_a5e54d2b_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentA5e54d2bSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_OFFER_OPTIONAL_MANA_PAYMENT_A5E54D2B_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_OFFER_OPTIONAL_MANA_PAYMENT_A5E54D2B_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentA5e54d2bSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::offer_optional_mana_payment__a5e54d2b: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.enchant.v1: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::ability.static.enchant.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.enchant.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_ABILITY_STATIC_ENCHANT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::ability.static.enchant.v1: missing string handler_id"))?;
    if tag_value != "ability.static.enchant.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.enchant.v1: expected handler_id ability.static.enchant.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticEnchantV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::ability.static.enchant.v1: invalid spec: {err}"))
    })
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_all: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::destroy_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_DESTROY_ALL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::destroy_all: missing string op"))?;
    if tag_value != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_all: expected op destroy_all, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::destroy_all: invalid spec: {err}"))
    })
}

pub fn parse_create_token_a5fdc358_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenA5fdc358Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a5fdc358: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::create_token__a5fdc358: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_CREATE_TOKEN_A5FDC358_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a5fdc358: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_CREATE_TOKEN_A5FDC358_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::create_token__a5fdc358: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a5fdc358: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenA5fdc358Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::create_token__a5fdc358: invalid spec: {err}"))
    })
}

pub fn parse_draw_a60348fa_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawA60348faSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a60348fa: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::draw__a60348fa: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_DRAW_A60348FA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a60348fa: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_DRAW_A60348FA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::draw__a60348fa: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a60348fa: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawA60348faSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::draw__a60348fa: invalid spec: {err}"))
    })
}

pub fn parse_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::damage: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_DAMAGE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::damage: missing string op"))?;
    if tag_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::damage: expected op damage, got {tag_value}"
        )));
    }
    serde_json::from_value::<DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::damage: invalid spec: {err}"))
    })
}

pub fn parse_discard_whole_hands_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardWholeHandsSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::discard_whole_hands: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::discard_whole_hands: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_DISCARD_WHOLE_HANDS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::discard_whole_hands: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_DISCARD_WHOLE_HANDS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::discard_whole_hands: missing string op"))?;
    if tag_value != "discard_whole_hands" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::discard_whole_hands: expected op discard_whole_hands, got {tag_value}"
        )));
    }
    serde_json::from_value::<DiscardWholeHandsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::discard_whole_hands: invalid spec: {err}"))
    })
}

pub fn parse_tap_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::tap: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::tap: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_TAP_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::tap: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_TAP_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::tap: missing string op"))?;
    if tag_value != "tap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::tap: expected op tap, got {tag_value}"
        )));
    }
    serde_json::from_value::<TapSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::tap: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters_on_targets: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::place_counters_on_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters_on_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_PLACE_COUNTERS_ON_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::place_counters_on_targets: missing string op"))?;
    if tag_value != "place_counters_on_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters_on_targets: expected op place_counters_on_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersOnTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::place_counters_on_targets: invalid spec: {err}"))
    })
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::reanimate: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::reanimate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_REANIMATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::reanimate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_REANIMATE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::reanimate: missing string op"))?;
    if tag_value != "reanimate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::reanimate: expected op reanimate, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReanimateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::reanimate: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_a61ceda1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapA61ceda1Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_CHOOSE_CARDS_APNAP_A61CEDA1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_CHOOSE_CARDS_APNAP_A61CEDA1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapA61ceda1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::choose_cards_apnap__a61ceda1: invalid spec: {err}"))
    })
}

pub fn parse_put_card_from_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PutCardFromHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::put_card_from_hand: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::put_card_from_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_PUT_CARD_FROM_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::put_card_from_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_PUT_CARD_FROM_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::put_card_from_hand: missing string op"))?;
    if tag_value != "put_card_from_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::put_card_from_hand: expected op put_card_from_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<PutCardFromHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::put_card_from_hand: invalid spec: {err}"))
    })
}

pub fn parse_grant_declaration_restriction_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: missing string op"))?;
    if tag_value != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: expected op grant_declaration_restriction_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantDeclarationRestrictionUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::grant_declaration_restriction_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: expected handler_id ability.activated.mana.fixed-output.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaFixedOutputV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::ability.activated.mana.fixed-output.v1: invalid spec: {err}"))
    })
}

pub fn parse_linked_exile_return_a628186d_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LinkedExileReturnA628186dSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a628186d: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::linked_exile_return__a628186d: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_LINKED_EXILE_RETURN_A628186D_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a628186d: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_LINKED_EXILE_RETURN_A628186D_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::linked_exile_return__a628186d: missing string op"))?;
    if tag_value != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a628186d: expected op linked_exile_return, got {tag_value}"
        )));
    }
    serde_json::from_value::<LinkedExileReturnA628186dSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::linked_exile_return__a628186d: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::modify_stats_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::modify_stats_until_end_of_turn: missing string op"))?;
    if tag_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_cast_targeted_graveyard_spell_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::cast_targeted_graveyard_spell: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::cast_targeted_graveyard_spell: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::cast_targeted_graveyard_spell: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_CAST_TARGETED_GRAVEYARD_SPELL_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::cast_targeted_graveyard_spell: missing string op"))?;
    if tag_value != "cast_targeted_graveyard_spell" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::cast_targeted_graveyard_spell: expected op cast_targeted_graveyard_spell, got {tag_value}"
        )));
    }
    serde_json::from_value::<CastTargetedGraveyardSpellSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::cast_targeted_graveyard_spell: invalid spec: {err}"))
    })
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_if_public_condition: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::apply_if_public_condition: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_if_public_condition: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::apply_if_public_condition: missing string op"))?;
    if tag_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_if_public_condition: expected op apply_if_public_condition, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::apply_if_public_condition: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_a6436330_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetA6436330Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a6436330: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::move_public_zone_set__a6436330: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_MOVE_PUBLIC_ZONE_SET_A6436330_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a6436330: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_MOVE_PUBLIC_ZONE_SET_A6436330_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::move_public_zone_set__a6436330: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a6436330: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetA6436330Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::move_public_zone_set__a6436330: invalid spec: {err}"))
    })
}

pub fn parse_create_damage_prevention_shield_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateDamagePreventionShieldSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_damage_prevention_shield: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::create_damage_prevention_shield: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_damage_prevention_shield: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::create_damage_prevention_shield: missing string op"))?;
    if tag_value != "create_damage_prevention_shield" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_damage_prevention_shield: expected op create_damage_prevention_shield, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateDamagePreventionShieldSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::create_damage_prevention_shield: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_option: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::choose_option: missing string op"))?;
    if tag_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_option: expected op choose_option, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: missing string handler_id"))?;
    if tag_value != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: expected handler_id ability.activated.mana.selected-cost.v3, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::ability.activated.mana.selected-cost.v3: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_a6543f71_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentA6543f71Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_OFFER_OPTIONAL_MANA_PAYMENT_A6543F71_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_OFFER_OPTIONAL_MANA_PAYMENT_A6543F71_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: missing string op"))?;
    if tag_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: expected op offer_optional_mana_payment, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentA6543f71Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::offer_optional_mana_payment__a6543f71: invalid spec: {err}"))
    })
}

pub fn parse_create_token_a659c29f_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenA659c29fSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a659c29f: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::create_token__a659c29f: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_CREATE_TOKEN_A659C29F_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a659c29f: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_CREATE_TOKEN_A659C29F_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::create_token__a659c29f: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a659c29f: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenA659c29fSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::create_token__a659c29f: invalid spec: {err}"))
    })
}

pub fn parse_grant_keyword_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<GrantKeywordUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_keyword_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::grant_keyword_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_keyword_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_GRANT_KEYWORD_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::grant_keyword_until_end_of_turn: missing string op"))?;
    if tag_value != "grant_keyword_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::grant_keyword_until_end_of_turn: expected op grant_keyword_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<GrantKeywordUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::grant_keyword_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_a6605c50_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnA6605c50Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A6605C50_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A6605C50_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnA6605c50Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a6605c50: invalid spec: {err}"))
    })
}

pub fn parse_create_token_a66f8b44_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenA66f8b44Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a66f8b44: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::create_token__a66f8b44: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_CREATE_TOKEN_A66F8B44_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a66f8b44: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_CREATE_TOKEN_A66F8B44_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::create_token__a66f8b44: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a66f8b44: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenA66f8b44Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::create_token__a66f8b44: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_a671f8ca_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A671F8CA_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_A671F8CA_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: missing string op"))?;
    if tag_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: expected op apply_source_characteristics_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::apply_source_characteristics_until_end_of_turn__a671f8ca: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_a6763205_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersA6763205Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6763205: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::place_counters__a6763205: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_PLACE_COUNTERS_A6763205_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6763205: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_PLACE_COUNTERS_A6763205_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::place_counters__a6763205: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6763205: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersA6763205Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::place_counters__a6763205: invalid spec: {err}"))
    })
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_targets: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::destroy_targets: missing string op"))?;
    if tag_value != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy_targets: expected op destroy_targets, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_a6861402_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersA6861402Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6861402: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::place_counters__a6861402: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_PLACE_COUNTERS_A6861402_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6861402: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_PLACE_COUNTERS_A6861402_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::place_counters__a6861402: missing string op"))?;
    if tag_value != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::place_counters__a6861402: expected op place_counters, got {tag_value}"
        )));
    }
    serde_json::from_value::<PlaceCountersA6861402Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::place_counters__a6861402: invalid spec: {err}"))
    })
}

pub fn parse_draw_a6872d7a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawA6872d7aSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a6872d7a: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::draw__a6872d7a: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_DRAW_A6872D7A_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a6872d7a: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_DRAW_A6872D7A_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::draw__a6872d7a: missing string op"))?;
    if tag_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::draw__a6872d7a: expected op draw, got {tag_value}"
        )));
    }
    serde_json::from_value::<DrawA6872d7aSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::draw__a6872d7a: invalid spec: {err}"))
    })
}

pub fn parse_move_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::move: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_MOVE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::move: missing string op"))?;
    if tag_value != "move" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move: expected op move, got {tag_value}"
        )));
    }
    serde_json::from_value::<MoveSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::move: invalid spec: {err}"))
    })
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: missing string op"))?;
    if tag_value != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {tag_value}"
        )));
    }
    serde_json::from_value::<ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_move_public_zone_set_a69a24d0_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MovePublicZoneSetA69a24d0Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a69a24d0: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::move_public_zone_set__a69a24d0: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_MOVE_PUBLIC_ZONE_SET_A69A24D0_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a69a24d0: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_MOVE_PUBLIC_ZONE_SET_A69A24D0_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::move_public_zone_set__a69a24d0: missing string op"))?;
    if tag_value != "move_public_zone_set" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::move_public_zone_set__a69a24d0: expected op move_public_zone_set, got {tag_value}"
        )));
    }
    serde_json::from_value::<MovePublicZoneSetA69a24d0Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::move_public_zone_set__a69a24d0: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_effect: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::offer_optional_effect: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_effect: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::offer_optional_effect: missing string op"))?;
    if tag_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::offer_optional_effect: expected op offer_optional_effect, got {tag_value}"
        )));
    }
    serde_json::from_value::<OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::offer_optional_effect: invalid spec: {err}"))
    })
}

pub fn parse_linked_exile_return_a6a7bf77_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LinkedExileReturnA6a7bf77Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a6a7bf77: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::linked_exile_return__a6a7bf77: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_LINKED_EXILE_RETURN_A6A7BF77_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a6a7bf77: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_LINKED_EXILE_RETURN_A6A7BF77_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::linked_exile_return__a6a7bf77: missing string op"))?;
    if tag_value != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::linked_exile_return__a6a7bf77: expected op linked_exile_return, got {tag_value}"
        )));
    }
    serde_json::from_value::<LinkedExileReturnA6a7bf77Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::linked_exile_return__a6a7bf77: invalid spec: {err}"))
    })
}

pub fn parse_station_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<StationSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::station: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::station: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_STATION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::station: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_STATION_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::station: missing string op"))?;
    if tag_value != "station" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::station: expected op station, got {tag_value}"
        )));
    }
    serde_json::from_value::<StationSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::station: invalid spec: {err}"))
    })
}

pub fn parse_choose_cards_apnap_a6c05941_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseCardsApnapA6c05941Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a6c05941: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::choose_cards_apnap__a6c05941: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_CHOOSE_CARDS_APNAP_A6C05941_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a6c05941: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_CHOOSE_CARDS_APNAP_A6C05941_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::choose_cards_apnap__a6c05941: missing string op"))?;
    if tag_value != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::choose_cards_apnap__a6c05941: expected op choose_cards_apnap, got {tag_value}"
        )));
    }
    serde_json::from_value::<ChooseCardsApnapA6c05941Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::choose_cards_apnap__a6c05941: invalid spec: {err}"))
    })
}

pub fn parse_add_types_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AddTypesUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::add_types_until_end_of_turn: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::add_types_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::add_types_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::add_types_until_end_of_turn: missing string op"))?;
    if tag_value != "add_types_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::add_types_until_end_of_turn: expected op add_types_until_end_of_turn, got {tag_value}"
        )));
    }
    serde_json::from_value::<AddTypesUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::add_types_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_opponent_choose_lone_blocker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OpponentChooseLoneBlockerSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::opponent_choose_lone_blocker: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::opponent_choose_lone_blocker: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::opponent_choose_lone_blocker: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_OPPONENT_CHOOSE_LONE_BLOCKER_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::opponent_choose_lone_blocker: missing string op"))?;
    if tag_value != "opponent_choose_lone_blocker" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::opponent_choose_lone_blocker: expected op opponent_choose_lone_blocker, got {tag_value}"
        )));
    }
    serde_json::from_value::<OpponentChooseLoneBlockerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::opponent_choose_lone_blocker: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_DESTROY_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::destroy: missing string op"))?;
    if tag_value != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::destroy: expected op destroy, got {tag_value}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::destroy: invalid spec: {err}"))
    })
}

pub fn parse_create_token_a6eb06dc_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenA6eb06dcSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a6eb06dc: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::create_token__a6eb06dc: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_CREATE_TOKEN_A6EB06DC_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a6eb06dc: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_CREATE_TOKEN_A6EB06DC_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::create_token__a6eb06dc: missing string op"))?;
    if tag_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::create_token__a6eb06dc: expected op create_token, got {tag_value}"
        )));
    }
    serde_json::from_value::<CreateTokenA6eb06dcSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::create_token__a6eb06dc: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_counter_prohibition_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticCounterProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.counter-prohibition.v1: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::ability.static.counter-prohibition.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_ABILITY_STATIC_COUNTER_PROHIBITION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.counter-prohibition.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_ABILITY_STATIC_COUNTER_PROHIBITION_V1_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::ability.static.counter-prohibition.v1: missing string handler_id"))?;
    if tag_value != "ability.static.counter-prohibition.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::ability.static.counter-prohibition.v1: expected handler_id ability.static.counter-prohibition.v1, got {tag_value}"
        )));
    }
    serde_json::from_value::<AbilityStaticCounterProhibitionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::ability.static.counter-prohibition.v1: invalid spec: {err}"))
    })
}

pub fn parse_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::life: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_44::life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_LIFE_EXACT_KEYS
        )));
    }
    let tag_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_44::life: missing string op"))?;
    if tag_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::life: expected op life, got {tag_value}"
        )));
    }
    serde_json::from_value::<LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_44::life: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Typed Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2944Spec {
    OfferOptionalManaPaymentA5e54d2b(OfferOptionalManaPaymentA5e54d2bSpec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    DestroyAll(DestroyAllSpec),
    CreateTokenA5fdc358(CreateTokenA5fdc358Spec),
    DrawA60348fa(DrawA60348faSpec),
    Damage(DamageSpec),
    DiscardWholeHands(DiscardWholeHandsSpec),
    Tap(TapSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    Reanimate(ReanimateSpec),
    ChooseCardsApnapA61ceda1(ChooseCardsApnapA61ceda1Spec),
    PutCardFromHand(PutCardFromHandSpec),
    GrantDeclarationRestrictionUntilEndOfTurn(GrantDeclarationRestrictionUntilEndOfTurnSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    LinkedExileReturnA628186d(LinkedExileReturnA628186dSpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    CastTargetedGraveyardSpell(CastTargetedGraveyardSpellSpec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    MovePublicZoneSetA6436330(MovePublicZoneSetA6436330Spec),
    CreateDamagePreventionShield(CreateDamagePreventionShieldSpec),
    ChooseOption(ChooseOptionSpec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    OfferOptionalManaPaymentA6543f71(OfferOptionalManaPaymentA6543f71Spec),
    CreateTokenA659c29f(CreateTokenA659c29fSpec),
    GrantKeywordUntilEndOfTurn(GrantKeywordUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurnA6605c50(ApplySourceCharacteristicsUntilEndOfTurnA6605c50Spec),
    CreateTokenA66f8b44(CreateTokenA66f8b44Spec),
    ApplySourceCharacteristicsUntilEndOfTurnA671f8ca(ApplySourceCharacteristicsUntilEndOfTurnA671f8caSpec),
    PlaceCountersA6763205(PlaceCountersA6763205Spec),
    DestroyTargets(DestroyTargetsSpec),
    PlaceCountersA6861402(PlaceCountersA6861402Spec),
    DrawA6872d7a(DrawA6872d7aSpec),
    Move(MoveSpec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    MovePublicZoneSetA69a24d0(MovePublicZoneSetA69a24d0Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    LinkedExileReturnA6a7bf77(LinkedExileReturnA6a7bf77Spec),
    Station(StationSpec),
    ChooseCardsApnapA6c05941(ChooseCardsApnapA6c05941Spec),
    AddTypesUntilEndOfTurn(AddTypesUntilEndOfTurnSpec),
    OpponentChooseLoneBlocker(OpponentChooseLoneBlockerSpec),
    Destroy(DestroySpec),
    CreateTokenA6eb06dc(CreateTokenA6eb06dcSpec),
    AbilityStaticCounterProhibitionV1(AbilityStaticCounterProhibitionV1Spec),
    Life(LifeSpec),
}

pub fn dispatch_w8_bulk_2_9_44(
    schema_version: u16,
    family: &str,
    node: &Value,
) -> LoweringResult<Option<W8Bulk2944Spec>> {
    if schema_version < MIN_W8_BULK_2_9_44_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_44::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_44_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = match family {
        "offer_optional_mana_payment__a5e54d2b" => W8Bulk2944Spec::OfferOptionalManaPaymentA5e54d2b(parse_offer_optional_mana_payment_a5e54d2b_spec(schema_version, node)?),
        "ability.static.enchant.v1" => W8Bulk2944Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, node)?),
        "destroy_all" => W8Bulk2944Spec::DestroyAll(parse_destroy_all_spec(schema_version, node)?),
        "create_token__a5fdc358" => W8Bulk2944Spec::CreateTokenA5fdc358(parse_create_token_a5fdc358_spec(schema_version, node)?),
        "draw__a60348fa" => W8Bulk2944Spec::DrawA60348fa(parse_draw_a60348fa_spec(schema_version, node)?),
        "damage" => W8Bulk2944Spec::Damage(parse_damage_spec(schema_version, node)?),
        "discard_whole_hands" => W8Bulk2944Spec::DiscardWholeHands(parse_discard_whole_hands_spec(schema_version, node)?),
        "tap" => W8Bulk2944Spec::Tap(parse_tap_spec(schema_version, node)?),
        "place_counters_on_targets" => W8Bulk2944Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, node)?),
        "reanimate" => W8Bulk2944Spec::Reanimate(parse_reanimate_spec(schema_version, node)?),
        "choose_cards_apnap__a61ceda1" => W8Bulk2944Spec::ChooseCardsApnapA61ceda1(parse_choose_cards_apnap_a61ceda1_spec(schema_version, node)?),
        "put_card_from_hand" => W8Bulk2944Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, node)?),
        "grant_declaration_restriction_until_end_of_turn" => W8Bulk2944Spec::GrantDeclarationRestrictionUntilEndOfTurn(parse_grant_declaration_restriction_until_end_of_turn_spec(schema_version, node)?),
        "ability.activated.mana.fixed-output.v1" => W8Bulk2944Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, node)?),
        "linked_exile_return__a628186d" => W8Bulk2944Spec::LinkedExileReturnA628186d(parse_linked_exile_return_a628186d_spec(schema_version, node)?),
        "modify_stats_until_end_of_turn" => W8Bulk2944Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, node)?),
        "cast_targeted_graveyard_spell" => W8Bulk2944Spec::CastTargetedGraveyardSpell(parse_cast_targeted_graveyard_spell_spec(schema_version, node)?),
        "apply_if_public_condition" => W8Bulk2944Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, node)?),
        "move_public_zone_set__a6436330" => W8Bulk2944Spec::MovePublicZoneSetA6436330(parse_move_public_zone_set_a6436330_spec(schema_version, node)?),
        "create_damage_prevention_shield" => W8Bulk2944Spec::CreateDamagePreventionShield(parse_create_damage_prevention_shield_spec(schema_version, node)?),
        "choose_option" => W8Bulk2944Spec::ChooseOption(parse_choose_option_spec(schema_version, node)?),
        "ability.activated.mana.selected-cost.v3" => W8Bulk2944Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, node)?),
        "offer_optional_mana_payment__a6543f71" => W8Bulk2944Spec::OfferOptionalManaPaymentA6543f71(parse_offer_optional_mana_payment_a6543f71_spec(schema_version, node)?),
        "create_token__a659c29f" => W8Bulk2944Spec::CreateTokenA659c29f(parse_create_token_a659c29f_spec(schema_version, node)?),
        "grant_keyword_until_end_of_turn" => W8Bulk2944Spec::GrantKeywordUntilEndOfTurn(parse_grant_keyword_until_end_of_turn_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__a6605c50" => W8Bulk2944Spec::ApplySourceCharacteristicsUntilEndOfTurnA6605c50(parse_apply_source_characteristics_until_end_of_turn_a6605c50_spec(schema_version, node)?),
        "create_token__a66f8b44" => W8Bulk2944Spec::CreateTokenA66f8b44(parse_create_token_a66f8b44_spec(schema_version, node)?),
        "apply_source_characteristics_until_end_of_turn__a671f8ca" => W8Bulk2944Spec::ApplySourceCharacteristicsUntilEndOfTurnA671f8ca(parse_apply_source_characteristics_until_end_of_turn_a671f8ca_spec(schema_version, node)?),
        "place_counters__a6763205" => W8Bulk2944Spec::PlaceCountersA6763205(parse_place_counters_a6763205_spec(schema_version, node)?),
        "destroy_targets" => W8Bulk2944Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, node)?),
        "place_counters__a6861402" => W8Bulk2944Spec::PlaceCountersA6861402(parse_place_counters_a6861402_spec(schema_version, node)?),
        "draw__a6872d7a" => W8Bulk2944Spec::DrawA6872d7a(parse_draw_a6872d7a_spec(schema_version, node)?),
        "move" => W8Bulk2944Spec::Move(parse_move_spec(schema_version, node)?),
        "return_graveyard_card_to_owner_hand" => W8Bulk2944Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, node)?),
        "move_public_zone_set__a69a24d0" => W8Bulk2944Spec::MovePublicZoneSetA69a24d0(parse_move_public_zone_set_a69a24d0_spec(schema_version, node)?),
        "offer_optional_effect" => W8Bulk2944Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, node)?),
        "linked_exile_return__a6a7bf77" => W8Bulk2944Spec::LinkedExileReturnA6a7bf77(parse_linked_exile_return_a6a7bf77_spec(schema_version, node)?),
        "station" => W8Bulk2944Spec::Station(parse_station_spec(schema_version, node)?),
        "choose_cards_apnap__a6c05941" => W8Bulk2944Spec::ChooseCardsApnapA6c05941(parse_choose_cards_apnap_a6c05941_spec(schema_version, node)?),
        "add_types_until_end_of_turn" => W8Bulk2944Spec::AddTypesUntilEndOfTurn(parse_add_types_until_end_of_turn_spec(schema_version, node)?),
        "opponent_choose_lone_blocker" => W8Bulk2944Spec::OpponentChooseLoneBlocker(parse_opponent_choose_lone_blocker_spec(schema_version, node)?),
        "destroy" => W8Bulk2944Spec::Destroy(parse_destroy_spec(schema_version, node)?),
        "create_token__a6eb06dc" => W8Bulk2944Spec::CreateTokenA6eb06dc(parse_create_token_a6eb06dc_spec(schema_version, node)?),
        "ability.static.counter-prohibition.v1" => W8Bulk2944Spec::AbilityStaticCounterProhibitionV1(parse_ability_static_counter_prohibition_v1_spec(schema_version, node)?),
        "life" => W8Bulk2944Spec::Life(parse_life_spec(schema_version, node)?),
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
        let n01 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"sacrifice\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}");
        let s01 = parse_offer_optional_mana_payment_a5e54d2b_spec(6, &n01).expect("offer_optional_mana_payment__a5e54d2b");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "offer_optional_mana_payment__a5e54d2b", &n01).expect("dispatch"), Some(W8Bulk2944Spec::OfferOptionalManaPaymentA5e54d2b(ref d)) if d == &s01));
        let n02 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"enchant\", \"value\": {\"controller_relation\": \"any\", \"object_kind\": \"creature\", \"schema_version\": 1}}, \"handler_id\": \"ability.static.enchant.v1\", \"schema_version\": 1}");
        let s02 = parse_ability_static_enchant_v1_spec(6, &n02).expect("ability.static.enchant.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "ability.static.enchant.v1", &n02).expect("dispatch"), Some(W8Bulk2944Spec::AbilityStaticEnchantV1(ref d)) if d == &s02));
        let n03 = sample_payload("{\"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"mana_value_filter\": {\"comparison\": \"equal\", \"schema_version\": 1, \"value\": {\"binding_id\": null, \"characteristic\": \"mana_value\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"committed_cast_spell_mana_value\", \"schema_version\": 8}}, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}");
        let s03 = parse_destroy_all_spec(6, &n03).expect("destroy_all");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "destroy_all", &n03).expect("dispatch"), Some(W8Bulk2944Spec::DestroyAll(ref d)) if d == &s03));
        let n04 = sample_payload("{\"characteristics\": {\"colors\": [\"B\"], \"keywords\": [\"Deathtouch\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Rat\"}, \"name\": \"Rat Token\", \"op\": \"create_token\", \"quantity\": 1, \"target\": \"$target.0\"}");
        let s04 = parse_create_token_a5fdc358_spec(6, &n04).expect("create_token__a5fdc358");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "create_token__a5fdc358", &n04).expect("dispatch"), Some(W8Bulk2944Spec::CreateTokenA5fdc358(ref d)) if d == &s04));
        let n05 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s05 = parse_draw_a60348fa_spec(6, &n05).expect("draw__a60348fa");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "draw__a60348fa", &n05).expect("dispatch"), Some(W8Bulk2944Spec::DrawA60348fa(ref d)) if d == &s05));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06 = sample_payload("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}");
        let s06 = parse_damage_spec(6, &n06).expect("damage");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "damage", &n06).expect("dispatch"), Some(W8Bulk2944Spec::Damage(ref d)) if d == &s06));
        let n07 = sample_payload("{\"actor\": \"$controller\", \"op\": \"discard_whole_hands\", \"players\": [\"$controller\"]}");
        let s07 = parse_discard_whole_hands_spec(6, &n07).expect("discard_whole_hands");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "discard_whole_hands", &n07).expect("dispatch"), Some(W8Bulk2944Spec::DiscardWholeHands(ref d)) if d == &s07));
        let n08 = sample_payload("{\"card\": {\"kind\": \"source_attachment\", \"relation\": \"enchanted_object\", \"required_card_type\": \"creature\", \"schema_version\": 1}, \"op\": \"tap\"}");
        let s08 = parse_tap_spec(6, &n08).expect("tap");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "tap", &n08).expect("dispatch"), Some(W8Bulk2944Spec::Tap(ref d)) if d == &s08));
        let n09 = sample_payload("{\"amount\": {\"kind\": \"announced_three_counter_target_allocation\", \"schema_version\": 1}, \"cards\": \"$targets\", \"counter\": \"+1/+1\", \"maximum_targets\": 3, \"op\": \"place_counters_on_targets\", \"schema_version\": 2, \"source\": \"$source\"}");
        let s09 = parse_place_counters_on_targets_spec(6, &n09).expect("place_counters_on_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "place_counters_on_targets", &n09).expect("dispatch"), Some(W8Bulk2944Spec::PlaceCountersOnTargets(ref d)) if d == &s09));
        let n10 = sample_payload("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"op\": \"reanimate\", \"tapped\": false}");
        let s10 = parse_reanimate_spec(6, &n10).expect("reanimate");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "reanimate", &n10).expect("dispatch"), Some(W8Bulk2944Spec::Reanimate(ref d)) if d == &s10));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"op\": \"choose_cards_apnap\", \"players\": [\"$context.controller\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\", \"land\"], \"zones\": [\"battlefield\"]}, \"prompt\": \"Choose the required permanent(s) to sacrifice.\", \"then\": \"sacrifice\", \"zone\": \"battlefield\"}");
        let s11 = parse_choose_cards_apnap_a61ceda1_spec(6, &n11).expect("choose_cards_apnap__a61ceda1");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "choose_cards_apnap__a61ceda1", &n11).expect("dispatch"), Some(W8Bulk2944Spec::ChooseCardsApnapA61ceda1(ref d)) if d == &s11));
        let n12 = sample_payload("{\"op\": \"put_card_from_hand\", \"player\": \"$controller\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"hand\"]}, \"tapped\": true}");
        let s12 = parse_put_card_from_hand_spec(6, &n12).expect("put_card_from_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "put_card_from_hand", &n12).expect("dispatch"), Some(W8Bulk2944Spec::PutCardFromHand(ref d)) if d == &s12));
        let n13 = sample_payload("{\"card\": \"$target.0\", \"op\": \"grant_declaration_restriction_until_end_of_turn\", \"restriction\": {\"except_matching\": true, \"kind\": \"subtype\", \"quality\": \"spirit\", \"schema_version\": 1}}");
        let s13 = parse_grant_declaration_restriction_until_end_of_turn_spec(6, &n13).expect("grant_declaration_restriction_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "grant_declaration_restriction_until_end_of_turn", &n13).expect("dispatch"), Some(W8Bulk2944Spec::GrantDeclarationRestrictionUntilEndOfTurn(ref d)) if d == &s13));
        let n14 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"cost_text\": \"Sacrifice this creature\", \"effect_text\": \"Add {R}{R}.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 2, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Sacrifice this creature: Add {R}{R}.\", \"sacrifice_source\": true, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.fixed-output.v1\", \"schema_version\": 1}");
        let s14 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n14).expect("ability.activated.mana.fixed-output.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "ability.activated.mana.fixed-output.v1", &n14).expect("dispatch"), Some(W8Bulk2944Spec::AbilityActivatedManaFixedOutputV1(ref d)) if d == &s14));
        let n15 = sample_payload("{\"binding_id\": \"ability-exile:e73c53ae51505900ad663062\", \"cards\": \"$targets\", \"op\": \"linked_exile_return\", \"phase\": \"exile\", \"spec\": {\"batch_departure_scope\": \"other_controlled_permanents\", \"controller\": \"owner\", \"entry_counters\": [], \"keywords\": [], \"schema_version\": 7, \"tapped\": false, \"timing\": \"linked_ability\"}}");
        let s15 = parse_linked_exile_return_a628186d_spec(6, &n15).expect("linked_exile_return__a628186d");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "linked_exile_return__a628186d", &n15).expect("dispatch"), Some(W8Bulk2944Spec::LinkedExileReturnA628186d(ref d)) if d == &s15));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16 = sample_payload("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": \"$neg_x\", \"toughness\": \"$neg_x\"}");
        let s16 = parse_modify_stats_until_end_of_turn_spec(6, &n16).expect("modify_stats_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "modify_stats_until_end_of_turn", &n16).expect("dispatch"), Some(W8Bulk2944Spec::ModifyStatsUntilEndOfTurn(ref d)) if d == &s16));
        let n17 = sample_payload("{\"card\": \"$target.0\", \"exile_on_graveyard\": true, \"op\": \"cast_targeted_graveyard_spell\", \"owned_entry_instant_cast_version\": 1, \"owner_relation\": \"you\", \"player\": \"$controller\"}");
        let s17 = parse_cast_targeted_graveyard_spell_spec(6, &n17).expect("cast_targeted_graveyard_spell");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "cast_targeted_graveyard_spell", &n17).expect("dispatch"), Some(W8Bulk2944Spec::CastTargetedGraveyardSpell(ref d)) if d == &s17));
        let n18 = sample_payload("{\"condition\": {\"amount\": 3, \"counter_name\": null, \"kind\": \"query_count_at_least\", \"predicate\": null, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"mana_colors\": [], \"multiplier\": 1, \"offset\": 0, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"lesson\"], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"reduction\": \"object_count\", \"schema_version\": 2, \"scope\": \"controller_zone\"}, \"schema_version\": 2}, \"effects\": [{\"look_count\": 3, \"maximum\": 3, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": false, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"selected_reveal\": false, \"selection_policy\": \"all_matching\"}], \"mechanic_ids\": [\"fixed-library-selection\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"look_count\": 3, \"maximum\": 1, \"minimum\": 1, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [], \"public_reveal\": false, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"selected_reveal\": false, \"selection_policy\": \"fixed_any\"}], \"otherwise_mechanic_ids\": [\"fixed-library-selection\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 3}");
        let s18 = parse_apply_if_public_condition_spec(6, &n18).expect("apply_if_public_condition");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "apply_if_public_condition", &n18).expect("dispatch"), Some(W8Bulk2944Spec::ApplyIfPublicCondition(ref d)) if d == &s18));
        let n19 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"destination\": \"exile\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 1, \"seat_relation\": \"any\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s19 = parse_move_public_zone_set_a6436330_spec(6, &n19).expect("move_public_zone_set__a6436330");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "move_public_zone_set__a6436330", &n19).expect("dispatch"), Some(W8Bulk2944Spec::MovePublicZoneSetA6436330(ref d)) if d == &s19));
        let n20 = sample_payload("{\"amount\": 3, \"duration\": \"until_end_of_turn\", \"mode\": \"amount\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"$target.0\"}");
        let s20 = parse_create_damage_prevention_shield_spec(6, &n20).expect("create_damage_prevention_shield");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "create_damage_prevention_shield", &n20).expect("dispatch"), Some(W8Bulk2944Spec::CreateDamagePreventionShield(ref d)) if d == &s20));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21 = sample_payload("{\"collective_source_damage\": {\"amount\": 6, \"audience\": \"players\", \"schema_version\": 1}, \"op\": \"choose_option\", \"options\": [{\"id\": \"accept_damage\", \"label\": \"Allow 6 damage\"}, {\"id\": \"decline_damage\", \"label\": \"Decline damage\"}], \"player\": \"$controller\", \"prompt\": \"Allow this source to deal damage to you?\", \"result\": {\"op\": \"destroy_all\", \"regeneration_prohibited\": true, \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}}");
        let s21 = parse_choose_option_spec(6, &n21).expect("choose_option");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "choose_option", &n21).expect("dispatch"), Some(W8Bulk2944Spec::ChooseOption(ref d)) if d == &s21));
        let n22 = sample_payload("{\"ability\": {\"ability_id\": \"ab1\", \"choices\": [{\"another\": true, \"card_type\": null, \"count\": 1, \"kind\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"cost_text\": \"{T}, Sacrifice another creature\", \"effect_text\": \"Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 3, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Sacrifice another creature: Add {B}{B}{B}. Spend this mana only to cast Vampire, Cleric, and/or Demon spells.\", \"sacrifice_source\": false, \"spend_restriction\": \"mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire\", \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}");
        let s22 = parse_ability_activated_mana_selected_cost_v3_spec(6, &n22).expect("ability.activated.mana.selected-cost.v3");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "ability.activated.mana.selected-cost.v3", &n22).expect("dispatch"), Some(W8Bulk2944Spec::AbilityActivatedManaSelectedCostV3(ref d)) if d == &s22));
        let n23 = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 1, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}");
        let s23 = parse_offer_optional_mana_payment_a6543f71_spec(6, &n23).expect("offer_optional_mana_payment__a6543f71");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "offer_optional_mana_payment__a6543f71", &n23).expect("dispatch"), Some(W8Bulk2944Spec::OfferOptionalManaPaymentA6543f71(ref d)) if d == &s23));
        let n24 = sample_payload("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"crew_power_bonus\", \"value\": {\"amount\": 2, \"saddle_mounts\": true, \"schema_version\": 2}}], \"colors\": [], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Pilot\"}, \"controller\": \"$controller\", \"name\": \"Pilot Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s24 = parse_create_token_a659c29f_spec(6, &n24).expect("create_token__a659c29f");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "create_token__a659c29f", &n24).expect("dispatch"), Some(W8Bulk2944Spec::CreateTokenA659c29f(ref d)) if d == &s24));
        let n25 = sample_payload("{\"card\": \"$target.0\", \"keyword\": \"Flying\", \"op\": \"grant_keyword_until_end_of_turn\"}");
        let s25 = parse_grant_keyword_until_end_of_turn_spec(6, &n25).expect("grant_keyword_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "grant_keyword_until_end_of_turn", &n25).expect("dispatch"), Some(W8Bulk2944Spec::GrantKeywordUntilEndOfTurn(ref d)) if d == &s25));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26 = sample_payload("{\"card\": \"$target.0\", \"color_mode\": \"set\", \"colors\": [\"U\"], \"duration\": \"until_end_of_turn\", \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 22}");
        let s26 = parse_apply_source_characteristics_until_end_of_turn_a6605c50_spec(6, &n26).expect("apply_source_characteristics_until_end_of_turn__a6605c50");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "apply_source_characteristics_until_end_of_turn__a6605c50", &n26).expect("dispatch"), Some(W8Bulk2944Spec::ApplySourceCharacteristicsUntilEndOfTurnA6605c50(ref d)) if d == &s26));
        let n27 = sample_payload("{\"characteristics\": {\"activated_ability_profile\": \"tap_sac_any_color_mana_v1\", \"display_text\": \"{T}, Sacrifice this token: Add one mana of any color.\", \"literal_token_name_version\": 1, \"type_line\": \"Token Artifact \u{2014} Treasure\"}, \"controller\": \"$controller\", \"name\": \"Treasure Token\", \"op\": \"create_token\", \"quantity\": \"$context.amount\"}");
        let s27 = parse_create_token_a66f8b44_spec(6, &n27).expect("create_token__a66f8b44");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "create_token__a66f8b44", &n27).expect("dispatch"), Some(W8Bulk2944Spec::CreateTokenA66f8b44(ref d)) if d == &s27));
        let n28 = sample_payload("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"all_zones\"}, \"schema_version\": 1}, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": {\"coefficient\": 1, \"kind\": \"public_query_effect_amount\", \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": {\"attacking\": true, \"blocking\": null, \"counter_name\": null, \"enchanted\": null, \"entered_this_turn\": false, \"equipped\": null, \"minimum_counter_count\": null, \"modified\": null, \"monstrous\": null, \"tapped\": null}, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"all_zones\"}, \"schema_version\": 1}}");
        let s28 = parse_apply_source_characteristics_until_end_of_turn_a671f8ca_spec(6, &n28).expect("apply_source_characteristics_until_end_of_turn__a671f8ca");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "apply_source_characteristics_until_end_of_turn__a671f8ca", &n28).expect("dispatch"), Some(W8Bulk2944Spec::ApplySourceCharacteristicsUntilEndOfTurnA671f8ca(ref d)) if d == &s28));
        let n29 = sample_payload("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s29 = parse_place_counters_a6763205_spec(6, &n29).expect("place_counters__a6763205");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "place_counters__a6763205", &n29).expect("dispatch"), Some(W8Bulk2944Spec::PlaceCountersA6763205(ref d)) if d == &s29));
        let n30 = sample_payload("{\"cards\": \"$targets\", \"maximum_targets\": 2, \"op\": \"destroy_targets\"}");
        let s30 = parse_destroy_targets_spec(6, &n30).expect("destroy_targets");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "destroy_targets", &n30).expect("dispatch"), Some(W8Bulk2944Spec::DestroyTargets(ref d)) if d == &s30));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = sample_payload("{\"amount\": 1, \"card\": \"$event.counter_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}");
        let s31 = parse_place_counters_a6861402_spec(6, &n31).expect("place_counters__a6861402");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "place_counters__a6861402", &n31).expect("dispatch"), Some(W8Bulk2944Spec::PlaceCountersA6861402(ref d)) if d == &s31));
        let n32 = sample_payload("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}");
        let s32 = parse_draw_a6872d7a_spec(6, &n32).expect("draw__a6872d7a");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "draw__a6872d7a", &n32).expect("dispatch"), Some(W8Bulk2944Spec::DrawA6872d7a(ref d)) if d == &s32));
        let n33 = sample_payload("{\"card\": \"$target.0\", \"destination\": \"library\", \"op\": \"move\", \"position\": \"bottom\"}");
        let s33 = parse_move_spec(6, &n33).expect("move");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "move", &n33).expect("dispatch"), Some(W8Bulk2944Spec::Move(ref d)) if d == &s33));
        let n34 = sample_payload("{\"card\": \"$context.card\", \"expected_zone_change_counter\": \"$context.card_zone_change_counter\", \"op\": \"return_graveyard_card_to_owner_hand\", \"schema_version\": 2}");
        let s34 = parse_return_graveyard_card_to_owner_hand_spec(6, &n34).expect("return_graveyard_card_to_owner_hand");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "return_graveyard_card_to_owner_hand", &n34).expect("dispatch"), Some(W8Bulk2944Spec::ReturnGraveyardCardToOwnerHand(ref d)) if d == &s34));
        let n35 = sample_payload("{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": \"owner\", \"battlefield_tapped\": false, \"destination\": \"battlefield\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"colors_none\": [], \"commander\": null, \"controller\": null, \"exclude_ref\": null, \"excluded_controllers\": [], \"excluded_subtypes\": [], \"excluded_supertypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"keywords_none\": [], \"known_to_actor\": null, \"mana_value_max\": 2, \"minimum_color_count\": null, \"numeric_characteristic\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 3, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}");
        let s35 = parse_move_public_zone_set_a69a24d0_spec(6, &n35).expect("move_public_zone_set__a69a24d0");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "move_public_zone_set__a69a24d0", &n35).expect("dispatch"), Some(W8Bulk2944Spec::MovePublicZoneSetA69a24d0(ref d)) if d == &s35));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = sample_payload("{\"effects\": [{\"op\": \"exile_top_library_card\", \"play_until_next_exile_by_actor\": 2, \"player\": \"$controller\"}], \"op\": \"offer_optional_effect\", \"optional_latest_cast_exile_version\": 1, \"player\": \"$controller\"}");
        let s36 = parse_offer_optional_effect_spec(6, &n36).expect("offer_optional_effect");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "offer_optional_effect", &n36).expect("dispatch"), Some(W8Bulk2944Spec::OfferOptionalEffect(ref d)) if d == &s36));
        let n37 = sample_payload("{\"binding_id\": \"blink:first-end-step-controlled-creature\", \"cards\": \"$targets\", \"op\": \"linked_exile_return\", \"phase\": \"exile\", \"spec\": {\"controller\": \"owner\", \"entry_counters\": [], \"keywords\": [], \"schema_version\": 1, \"tapped\": false, \"timing\": \"immediate\"}}");
        let s37 = parse_linked_exile_return_a6a7bf77_spec(6, &n37).expect("linked_exile_return__a6a7bf77");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "linked_exile_return__a6a7bf77", &n37).expect("dispatch"), Some(W8Bulk2944Spec::LinkedExileReturnA6a7bf77(ref d)) if d == &s37));
        let n38 = sample_payload("{\"amount\": \"$station.power\", \"card\": \"$source.zone_object\", \"op\": \"station\", \"source\": \"$source\"}");
        let s38 = parse_station_spec(6, &n38).expect("station");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "station", &n38).expect("dispatch"), Some(W8Bulk2944Spec::Station(ref d)) if d == &s38));
        let n39 = sample_payload("{\"actor\": \"$controller\", \"count\": 1, \"hidden\": true, \"op\": \"choose_cards_apnap\", \"players\": [\"$target.0\"], \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"hand\"]}, \"prompt\": \"Choose the required card(s) to discard.\", \"target\": \"$target.0\", \"then\": \"discard\", \"zone\": \"hand\"}");
        let s39 = parse_choose_cards_apnap_a6c05941_spec(6, &n39).expect("choose_cards_apnap__a6c05941");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "choose_cards_apnap__a6c05941", &n39).expect("dispatch"), Some(W8Bulk2944Spec::ChooseCardsApnapA6c05941(ref d)) if d == &s39));
        let n40 = sample_payload("{\"card\": \"$source.zone_object\", \"op\": \"add_types_until_end_of_turn\", \"types\": [\"Artifact\", \"Creature\"]}");
        let s40 = parse_add_types_until_end_of_turn_spec(6, &n40).expect("add_types_until_end_of_turn");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "add_types_until_end_of_turn", &n40).expect("dispatch"), Some(W8Bulk2944Spec::AddTypesUntilEndOfTurn(ref d)) if d == &s40));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = sample_payload("{\"op\": \"opponent_choose_lone_blocker\", \"opponent_choose_lone_blocker_version\": 1, \"player\": \"$target.0\", \"restriction\": \"cant_block\"}");
        let s41 = parse_opponent_choose_lone_blocker_spec(6, &n41).expect("opponent_choose_lone_blocker");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "opponent_choose_lone_blocker", &n41).expect("dispatch"), Some(W8Bulk2944Spec::OpponentChooseLoneBlocker(ref d)) if d == &s41));
        let n42 = sample_payload("{\"card\": \"$target.0\", \"op\": \"destroy\"}");
        let s42 = parse_destroy_spec(6, &n42).expect("destroy");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "destroy", &n42).expect("dispatch"), Some(W8Bulk2944Spec::Destroy(ref d)) if d == &s42));
        let n43 = sample_payload("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Human Warrior\"}, \"controller\": \"$controller\", \"name\": \"Human Warrior Token\", \"op\": \"create_token\", \"quantity\": 1}");
        let s43 = parse_create_token_a6eb06dc_spec(6, &n43).expect("create_token__a6eb06dc");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "create_token__a6eb06dc", &n43).expect("dispatch"), Some(W8Bulk2944Spec::CreateTokenA6eb06dc(ref d)) if d == &s43));
        let n44 = sample_payload("{\"event\": \"continuous\", \"fragment\": {\"kind\": \"counter_prohibition\", \"value\": {\"counter_name\": \"poison\", \"relation\": \"you\", \"schema_version\": 1, \"target_kind\": \"player\", \"types_any\": []}}, \"handler_id\": \"ability.static.counter-prohibition.v1\", \"schema_version\": 1}");
        let s44 = parse_ability_static_counter_prohibition_v1_spec(6, &n44).expect("ability.static.counter-prohibition.v1");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "ability.static.counter-prohibition.v1", &n44).expect("dispatch"), Some(W8Bulk2944Spec::AbilityStaticCounterProhibitionV1(ref d)) if d == &s44));
        let n45 = sample_payload("{\"op\": \"life\", \"source\": \"$stack\", \"temporary_life_gain_prohibition\": {\"affected_player_relation\": \"any\", \"schema_version\": 1}}");
        let s45 = parse_life_spec(6, &n45).expect("life");
        assert!(matches!(dispatch_w8_bulk_2_9_44(6, "life", &n45).expect("dispatch"), Some(W8Bulk2944Spec::Life(ref d)) if d == &s45));
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid = sample_payload("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"sacrifice\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$controller\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [\"land\"], \"zones\": [\"battlefield\"]}, \"requirements\": null, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}");
        assert!(parse_offer_optional_mana_payment_a5e54d2b_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_44(5, "offer_optional_mana_payment__a5e54d2b", &valid).is_err());

        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_offer_optional_mana_payment_a5e54d2b_spec(6, &extra).is_err());

        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("op");
        assert!(parse_offer_optional_mana_payment_a5e54d2b_spec(6, &missing).is_err());

        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("op".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_offer_optional_mana_payment_a5e54d2b_spec(6, &wrong_tag).is_err());

        assert!(dispatch_w8_bulk_2_9_44(6, "__unknown_family", &valid).expect("dispatch").is_none());
    }
}
