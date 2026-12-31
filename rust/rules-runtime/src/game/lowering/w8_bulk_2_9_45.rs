//! W8_HOOKLIST:
//! Additive Wave 9A-11 zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `c` or `d` (excluding `p2_*` and `card_level_only`), sorted ascending by
//! `oracle_id`, slice `[225:270]`, mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_11_bulk_2_9_45.json`).
//!
//! Covered entries (45 unique cards, tier `2_9`):
//!  1. `offer_optional_effect` (`C01OfferOptionalEffectSpec`) -- Dogged Detective (c5a1516a-5e01-48c5-88c7-2178f4b2ad24)
//!  2. `create_token` (`C02CreateTokenSpec`) -- Country Roads (c5a39f76-dd1b-442c-9f52-08561ecb91ad)
//!  3. `ability_entry` (`C03AbilityEntrySpec`) -- Vessel of Volatility (c5a4d485-ab9c-48bb-866f-448b1f7707cc)
//!  4. `apply_source_characteristics_until_end_of_turn` (`C04ApplySourceCharacteristicsUntilEndOfTurnSpec`) -- Astute Terraformer (c5a7a82e-3c13-4fa1-8bf5-bb85b2890f75)
//!  5. `choose_objects` (`C05ChooseObjectsSpec`) -- Hellkite Courser (c5abd58f-3e00-447b-a978-64cb88ad501b)
//!  6. `mill` (`C06MillSpec`) -- Whetwheel (c5b0cd1c-6f9b-4b48-9430-af78731e1a45)
//!  7. `create_token` (`C07CreateTokenSpec`) -- Vulshok Factory (c5b0d98b-9743-488e-a3be-07043d6ad78a)
//!  8. `creature_power_damage` (`C08CreaturePowerDamageSpec`) -- Tahngarth, Talruum Hero (c5b4131e-13aa-4a22-b8f5-e5f9d366cb4f)
//!  9. `ability_entry` (`C09AbilityEntrySpec`) -- Aegis of the Gods (c5bfc1b9-a55d-4608-a6f7-bb62cb8dc3c6)
//! 10. `linked_exile_return` (`C10LinkedExileReturnSpec`) -- Hostage Taker (c5c2d209-e3ef-4b0d-85f5-e7402dcf09eb)
//! 11. `hostile_negotiations_piles` (`C11HostileNegotiationsPilesSpec`) -- Hostile Negotiations (c5cbd852-c42f-4592-a0bb-a8bffa2dd2f4)
//! 12. `draw` (`C12DrawSpec`) -- Unending Whisper (c5da5c31-0cf1-4393-8701-eda7880ecebc)
//! 13. `increment_each_counter_kind_on_target` (`C13IncrementEachCounterKindOnTargetSpec`) -- Skyship Plunderer (c5e47644-c72c-40f9-b65f-57fcea075466)
//! 14. `gain_control` (`C14GainControlSpec`) -- Siren of the Fanged Coast (c5e7ba95-c9b9-45e8-9551-dba892d90683)
//! 15. `destroy_all` (`C15DestroyAllSpec`) -- Karn's Sylex (c5e817f9-a003-45b5-8e16-1746e6096166)
//! 16. `create_token` (`C16CreateTokenSpec`) -- Sokenzan, Crucible of Defiance (c5ee72d5-3a9e-4fe5-8802-3286ee612055)
//! 17. `fixed_library_selection` (`C17FixedLibrarySelectionSpec`) -- Avengers Tower (c5fc8e7c-a87e-4586-a13c-d30e0a3aafbf)
//! 18. `choose_target_basic_land_type` (`C18ChooseTargetBasicLandTypeSpec`) -- Sea Snidd (c5fdcbc9-e7da-4a88-95cf-c526f10ad96e)
//! 19. `create_token` (`C19CreateTokenSpec`) -- Skirsdag High Priest (c6064c08-e4e0-49f4-9f0b-55cdecf443af)
//! 20. `ability_entry` (`C20AbilityEntrySpec`) -- Morgue Toad (c615540b-bf85-4e16-8ac2-9d541cba732f)
//! 21. `draw` (`C21DrawSpec`) -- Winged Words (c623aeb1-e6d4-48fe-bd2a-a7a6729aa4df)
//! 22. `apply_source_characteristics_until_end_of_turn` (`C22ApplySourceCharacteristicsUntilEndOfTurnSpec`) -- Reptil, Dinomorpher (c6284597-1983-4a21-a461-724135220e0d)
//! 23. `retarget_stack_item` (`C23RetargetStackItemSpec`) -- Redirect Lightning (c62b5c22-e058-436f-9575-a01cb2112829)
//! 24. `ability_entry` (`C24AbilityEntrySpec`) -- Relic Ward (c6321de2-80b0-4679-93cf-97df75344e97)
//! 25. `fixed_impulse_access` (`C25FixedImpulseAccessSpec`) -- Sword of Forge and Frontier (c6331ce3-21f7-4784-80fe-df1f541a4c46)
//! 26. `life` (`C26LifeSpec`) -- Axelrod Gunnarson (c640350b-16a5-4227-87fa-8b24fdb367c7)
//! 27. `exile_public_graveyard_targets` (`C27ExilePublicGraveyardTargetsSpec`) -- Unlicensed Hearse (c640654c-487e-4a2c-aced-126ed835b78f)
//! 28. `apply_source_characteristics_until_end_of_turn` (`C28ApplySourceCharacteristicsUntilEndOfTurnSpec`) -- Creeperhulk (c6423251-759a-48f1-a9ae-b49b98172c08)
//! 29. `offer_modular_counter_transfer` (`C29OfferModularCounterTransferSpec`) -- Arcbound Reclaimer (c6424a3e-dbc7-403f-867f-a81cccd17ab8)
//! 30. `ability_entry` (`C30AbilityEntrySpec`) -- Ironclaw Orcs (c645a616-0d7d-416c-b5f3-057b3a1666a0)
//! 31. `ability_entry` (`C31AbilityEntrySpec`) -- Corrupted Conscience (c645fab4-51ac-440c-b112-57777c8f4676)
//! 32. `offer_optional_mana_payment` (`C32OfferOptionalManaPaymentSpec`) -- Darba (c64c0cb5-5a8c-4a2f-a0fc-8b080aaf90bb)
//! 33. `modify_stats_until_end_of_turn` (`C33ModifyStatsUntilEndOfTurnSpec`) -- Mabel's Mettle (c657626f-7444-4c26-842c-dda9b9656fa3)
//! 34. `recycle_graveyards_into_libraries` (`C34RecycleGraveyardsIntoLibrariesSpec`) -- Temporal Cascade (c65dc9cb-3aad-4d15-a8c0-c0c142058d45)
//! 35. `draw` (`C35DrawSpec`) -- Ever-Watching Threshold (c6639b52-b51d-46e7-a83c-c4621b1cecaa)
//! 36. `ability_entry` (`C36AbilityEntrySpec`) -- Primal Vigor (c665544f-557b-4631-a1dc-39571470ca2e)
//! 37. `choose_option` (`C37ChooseOptionSpec`) -- Dungeoneer's Pack (c66976d3-57f1-4c48-ada0-d74081f1699a)
//! 38. `apply_source_characteristics_until_end_of_turn` (`C38ApplySourceCharacteristicsUntilEndOfTurnSpec`) -- Avalanche Caller (c66dc0d3-b98c-40a2-be35-e455b4658828)
//! 39. `draw` (`C39DrawSpec`) -- Recurring Insight (c6815bbb-24a5-4c9f-bf30-6190bc766d05)
//! 40. `retarget_stack_item` (`C40RetargetStackItemSpec`) -- Swerve (c68627b1-025c-48c9-9646-98eb2d268e71)
//! 41. `apply_if_public_condition` (`C41ApplyIfPublicConditionSpec`) -- Visions of Beyond (c68964df-51ae-43b0-abea-74735016c13f)
//! 42. `create_treasure` (`C42CreateTreasureSpec`) -- Luxurious Locomotive (c68c2a98-9a6d-4199-af3a-78eb92beda48)
//! 43. `recycle_graveyards_into_libraries` (`C43RecycleGraveyardsIntoLibrariesSpec`) -- Midnight Clock (c68faebc-b2cd-461b-b93e-e1fcd4816810)
//! 44. `modify_stats_until_end_of_turn` (`C44ModifyStatsUntilEndOfTurnSpec`) -- Kessig Wolf Run (c6911265-54ef-4c16-bcf2-1ffb24b7d426)
//! 45. `damage` (`C45DamageSpec`) -- Light 'Em Up (c6932bcf-d66b-42c1-8ca4-6a4573e0f6bf)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec,
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_45;`
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route via `super::w8_bulk_2_9_45::dispatch_w8_bulk_2_9_45(ctx.schema_version, tag, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_45_SCHEMA_VERSION: u16 = 6;

const K01_OFFER_OPTIONAL_EFFECT_EXACT_KEYS: &[&str] = &["effects", "op", "player"];
const K02_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K03_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K04_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K05_CHOOSE_OBJECTS_EXACT_KEYS: &[&str] = &["op", "own_commander_return", "player"];
const K06_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K07_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K08_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K09_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K10_LINKED_EXILE_RETURN_EXACT_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const K11_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS: &[&str] = &["controller", "life_loss", "op", "pile_size", "player", "schema_version", "stage"];
const K12_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K13_INCREMENT_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS: &[&str] = &["op", "schema_version", "source", "target"];
const K14_GAIN_CONTROL_EXACT_KEYS: &[&str] = &["card", "controller", "duration", "op", "source"];
const K15_DESTROY_ALL_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K16_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "created_token_haste_version", "name", "op", "quantity"];
const K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const K18_CHOOSE_TARGET_BASIC_LAND_TYPE_EXACT_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const K19_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K20_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K21_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K23_RETARGET_STACK_ITEM_EXACT_KEYS: &[&str] = &["mandatory_single_stack_target_change", "op", "stack"];
const K24_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K25_FIXED_IMPULSE_ACCESS_EXACT_KEYS: &[&str] = &["count", "duration", "op", "player"];
const K26_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K27_EXILE_PUBLIC_GRAVEYARD_TARGETS_EXACT_KEYS: &[&str] = &["cards", "linked_graveyard_mana_pair", "linked_graveyard_mana_source", "maximum_targets", "op"];
const K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K29_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS: &[&str] = &["amount", "card", "counter_snapshot", "op", "player", "rule_id", "source"];
const K30_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K31_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K33_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K34_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS: &[&str] = &["op", "player", "recycling"];
const K35_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K36_ABILITY_ENTRY_EXACT_KEYS: &[&str] = &["ability_id", "op"];
const K37_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "player", "take_initiative"];
const K38_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const K39_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K40_RETARGET_STACK_ITEM_EXACT_KEYS: &[&str] = &["mandatory_single_stack_target_change", "op", "stack"];
const K41_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K42_CREATE_TREASURE_EXACT_KEYS: &[&str] = &["controller", "op", "vehicle_attack_treasure_per_crew"];
const K43_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS: &[&str] = &["op", "player", "recycling"];
const K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K45_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|key| obj.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (45x deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C01OfferOptionalEffectSpec {
    pub effects: Vec<Value>,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C02CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C03AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C04ApplySourceCharacteristicsUntilEndOfTurnSpec {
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
pub struct C05ChooseObjectsSpec {
    pub op: String,
    pub own_commander_return: Value,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C06MillSpec {
    pub count: Value,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C07CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C10LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C11HostileNegotiationsPilesSpec {
    pub controller: String,
    pub life_loss: i64,
    pub op: String,
    pub pile_size: i64,
    pub player: String,
    pub schema_version: i64,
    pub stage: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C13IncrementEachCounterKindOnTargetSpec {
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C14GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C15DestroyAllSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub created_token_haste_version: i64,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C17FixedLibrarySelectionSpec {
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
pub struct C18ChooseTargetBasicLandTypeSpec {
    pub card: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C19CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C20AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C21DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C23RetargetStackItemSpec {
    pub mandatory_single_stack_target_change: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C25FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C27ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub linked_graveyard_mana_pair: String,
    pub linked_graveyard_mana_source: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C28ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C29OfferModularCounterTransferSpec {
    pub amount: String,
    pub card: String,
    pub counter_snapshot: String,
    pub op: String,
    pub player: String,
    pub rule_id: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C30AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C31AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C32OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C33ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C35DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C36AbilityEntrySpec {
    pub ability_id: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37ChooseOptionSpec {
    pub op: String,
    pub player: String,
    pub take_initiative: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C38ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C39DrawSpec {
    pub count: Value,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C40RetargetStackItemSpec {
    pub mandatory_single_stack_target_change: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C41ApplyIfPublicConditionSpec {
    pub condition: Value,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<Value>,
    pub op: String,
    pub otherwise_effects: Vec<Value>,
    pub otherwise_mechanic_ids: Vec<Value>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42CreateTreasureSpec {
    pub controller: String,
    pub op: String,
    pub vehicle_attack_treasure_per_crew: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C44ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: Value,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

// ---------------------------------------------------------------------------
// Strict Parsers (45x gated on schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_c01_offer_optional_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C01OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_OFFER_OPTIONAL_EFFECT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_OFFER_OPTIONAL_EFFECT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: missing string op"))?;
    if op_value != "offer_optional_effect" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: expected op offer_optional_effect, got {op_value}"
        )));
    }
    serde_json::from_value::<C01OfferOptionalEffectSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c01_offer_optional_effect_spec: invalid spec: {err}"))
    })
}

pub fn parse_c02_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C02CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c02_create_token_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c02_create_token_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c02_create_token_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c02_create_token_spec: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c02_create_token_spec: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<C02CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c02_create_token_spec: invalid spec: {err}"))
    })
}

pub fn parse_c03_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C03AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c03_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c03_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c03_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c03_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c03_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C03AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c03_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c04_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C04ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C04ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c04_apply_source_characteristics_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c05_choose_objects_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C05ChooseObjectsSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c05_choose_objects_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c05_choose_objects_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_CHOOSE_OBJECTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c05_choose_objects_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_CHOOSE_OBJECTS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c05_choose_objects_spec: missing string op"))?;
    if op_value != "choose_objects" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c05_choose_objects_spec: expected op choose_objects, got {op_value}"
        )));
    }
    serde_json::from_value::<C05ChooseObjectsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c05_choose_objects_spec: invalid spec: {err}"))
    })
}

pub fn parse_c06_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C06MillSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c06_mill_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c06_mill_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c06_mill_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_MILL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c06_mill_spec: missing string op"))?;
    if op_value != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c06_mill_spec: expected op mill, got {op_value}"
        )));
    }
    serde_json::from_value::<C06MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c06_mill_spec: invalid spec: {err}"))
    })
}

pub fn parse_c07_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C07CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c07_create_token_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c07_create_token_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c07_create_token_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c07_create_token_spec: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c07_create_token_spec: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<C07CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c07_create_token_spec: invalid spec: {err}"))
    })
}

pub fn parse_c08_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C08CreaturePowerDamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_CREATURE_POWER_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: missing string op"))?;
    if op_value != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: expected op creature_power_damage, got {op_value}"
        )));
    }
    serde_json::from_value::<C08CreaturePowerDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c08_creature_power_damage_spec: invalid spec: {err}"))
    })
}

pub fn parse_c09_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C09AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c09_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c09_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c09_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c09_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c09_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C09AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c09_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c10_linked_exile_return_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C10LinkedExileReturnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_LINKED_EXILE_RETURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_LINKED_EXILE_RETURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: missing string op"))?;
    if op_value != "linked_exile_return" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: expected op linked_exile_return, got {op_value}"
        )));
    }
    serde_json::from_value::<C10LinkedExileReturnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c10_linked_exile_return_spec: invalid spec: {err}"))
    })
}

pub fn parse_c11_hostile_negotiations_piles_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C11HostileNegotiationsPilesSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_HOSTILE_NEGOTIATIONS_PILES_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: missing string op"))?;
    if op_value != "hostile_negotiations_piles" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: expected op hostile_negotiations_piles, got {op_value}"
        )));
    }
    serde_json::from_value::<C11HostileNegotiationsPilesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c11_hostile_negotiations_piles_spec: invalid spec: {err}"))
    })
}

pub fn parse_c12_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C12DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c12_draw_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c12_draw_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c12_draw_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c12_draw_spec: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c12_draw_spec: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C12DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c12_draw_spec: invalid spec: {err}"))
    })
}

pub fn parse_c13_increment_each_counter_kind_on_target_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C13IncrementEachCounterKindOnTargetSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_INCREMENT_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_INCREMENT_EACH_COUNTER_KIND_ON_TARGET_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: missing string op"))?;
    if op_value != "increment_each_counter_kind_on_target" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: expected op increment_each_counter_kind_on_target, got {op_value}"
        )));
    }
    serde_json::from_value::<C13IncrementEachCounterKindOnTargetSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c13_increment_each_counter_kind_on_target_spec: invalid spec: {err}"))
    })
}

pub fn parse_c14_gain_control_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C14GainControlSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c14_gain_control_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c14_gain_control_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_GAIN_CONTROL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c14_gain_control_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_GAIN_CONTROL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c14_gain_control_spec: missing string op"))?;
    if op_value != "gain_control" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c14_gain_control_spec: expected op gain_control, got {op_value}"
        )));
    }
    serde_json::from_value::<C14GainControlSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c14_gain_control_spec: invalid spec: {err}"))
    })
}

pub fn parse_c15_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C15DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c15_destroy_all_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c15_destroy_all_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c15_destroy_all_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_DESTROY_ALL_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c15_destroy_all_spec: missing string op"))?;
    if op_value != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c15_destroy_all_spec: expected op destroy_all, got {op_value}"
        )));
    }
    serde_json::from_value::<C15DestroyAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c15_destroy_all_spec: invalid spec: {err}"))
    })
}

pub fn parse_c16_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C16CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c16_create_token_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c16_create_token_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c16_create_token_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c16_create_token_spec: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c16_create_token_spec: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<C16CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c16_create_token_spec: invalid spec: {err}"))
    })
}

pub fn parse_c17_fixed_library_selection_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C17FixedLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_FIXED_LIBRARY_SELECTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: missing string op"))?;
    if op_value != "fixed_library_selection" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: expected op fixed_library_selection, got {op_value}"
        )));
    }
    serde_json::from_value::<C17FixedLibrarySelectionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c17_fixed_library_selection_spec: invalid spec: {err}"))
    })
}

pub fn parse_c18_choose_target_basic_land_type_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C18ChooseTargetBasicLandTypeSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_CHOOSE_TARGET_BASIC_LAND_TYPE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_CHOOSE_TARGET_BASIC_LAND_TYPE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: missing string op"))?;
    if op_value != "choose_target_basic_land_type" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: expected op choose_target_basic_land_type, got {op_value}"
        )));
    }
    serde_json::from_value::<C18ChooseTargetBasicLandTypeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c18_choose_target_basic_land_type_spec: invalid spec: {err}"))
    })
}

pub fn parse_c19_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C19CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c19_create_token_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c19_create_token_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c19_create_token_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c19_create_token_spec: missing string op"))?;
    if op_value != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c19_create_token_spec: expected op create_token, got {op_value}"
        )));
    }
    serde_json::from_value::<C19CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c19_create_token_spec: invalid spec: {err}"))
    })
}

pub fn parse_c20_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C20AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c20_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c20_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c20_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c20_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c20_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C20AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c20_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c21_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C21DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c21_draw_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c21_draw_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c21_draw_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c21_draw_spec: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c21_draw_spec: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C21DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c21_draw_spec: invalid spec: {err}"))
    })
}

pub fn parse_c22_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C22ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C22ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c22_apply_source_characteristics_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c23_retarget_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C23RetargetStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_RETARGET_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_RETARGET_STACK_ITEM_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: missing string op"))?;
    if op_value != "retarget_stack_item" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: expected op retarget_stack_item, got {op_value}"
        )));
    }
    serde_json::from_value::<C23RetargetStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c23_retarget_stack_item_spec: invalid spec: {err}"))
    })
}

pub fn parse_c24_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C24AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c24_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c24_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c24_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c24_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c24_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C24AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c24_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c25_fixed_impulse_access_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C25FixedImpulseAccessSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_FIXED_IMPULSE_ACCESS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_FIXED_IMPULSE_ACCESS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: missing string op"))?;
    if op_value != "fixed_impulse_access" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: expected op fixed_impulse_access, got {op_value}"
        )));
    }
    serde_json::from_value::<C25FixedImpulseAccessSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c25_fixed_impulse_access_spec: invalid spec: {err}"))
    })
}

pub fn parse_c26_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C26LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c26_life_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c26_life_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c26_life_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_LIFE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c26_life_spec: missing string op"))?;
    if op_value != "life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c26_life_spec: expected op life, got {op_value}"
        )));
    }
    serde_json::from_value::<C26LifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c26_life_spec: invalid spec: {err}"))
    })
}

pub fn parse_c27_exile_public_graveyard_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C27ExilePublicGraveyardTargetsSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_EXILE_PUBLIC_GRAVEYARD_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_EXILE_PUBLIC_GRAVEYARD_TARGETS_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: missing string op"))?;
    if op_value != "exile_public_graveyard_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: expected op exile_public_graveyard_targets, got {op_value}"
        )));
    }
    serde_json::from_value::<C27ExilePublicGraveyardTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c27_exile_public_graveyard_targets_spec: invalid spec: {err}"))
    })
}

pub fn parse_c28_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C28ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C28ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c28_apply_source_characteristics_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c29_offer_modular_counter_transfer_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C29OfferModularCounterTransferSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_OFFER_MODULAR_COUNTER_TRANSFER_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: missing string op"))?;
    if op_value != "offer_modular_counter_transfer" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: expected op offer_modular_counter_transfer, got {op_value}"
        )));
    }
    serde_json::from_value::<C29OfferModularCounterTransferSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c29_offer_modular_counter_transfer_spec: invalid spec: {err}"))
    })
}

pub fn parse_c30_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C30AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c30_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c30_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c30_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c30_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c30_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C30AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c30_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c31_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C31AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c31_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c31_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c31_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c31_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c31_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C31AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c31_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c32_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C32OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: missing string op"))?;
    if op_value != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: expected op offer_optional_mana_payment, got {op_value}"
        )));
    }
    serde_json::from_value::<C32OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c32_offer_optional_mana_payment_spec: invalid spec: {err}"))
    })
}

pub fn parse_c33_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C33ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: missing string op"))?;
    if op_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: expected op modify_stats_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C33ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c33_modify_stats_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c34_recycle_graveyards_into_libraries_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C34RecycleGraveyardsIntoLibrariesSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: missing string op"))?;
    if op_value != "recycle_graveyards_into_libraries" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: expected op recycle_graveyards_into_libraries, got {op_value}"
        )));
    }
    serde_json::from_value::<C34RecycleGraveyardsIntoLibrariesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c34_recycle_graveyards_into_libraries_spec: invalid spec: {err}"))
    })
}

pub fn parse_c35_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C35DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c35_draw_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c35_draw_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c35_draw_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c35_draw_spec: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c35_draw_spec: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C35DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c35_draw_spec: invalid spec: {err}"))
    })
}

pub fn parse_c36_ability_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C36AbilityEntrySpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c36_ability_entry_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c36_ability_entry_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_ABILITY_ENTRY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c36_ability_entry_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_ABILITY_ENTRY_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c36_ability_entry_spec: missing string op"))?;
    if op_value != "ability_entry" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c36_ability_entry_spec: expected op ability_entry, got {op_value}"
        )));
    }
    serde_json::from_value::<C36AbilityEntrySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c36_ability_entry_spec: invalid spec: {err}"))
    })
}

pub fn parse_c37_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C37ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c37_choose_option_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c37_choose_option_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c37_choose_option_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c37_choose_option_spec: missing string op"))?;
    if op_value != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c37_choose_option_spec: expected op choose_option, got {op_value}"
        )));
    }
    serde_json::from_value::<C37ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c37_choose_option_spec: invalid spec: {err}"))
    })
}

pub fn parse_c38_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C38ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: missing string op"))?;
    if op_value != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: expected op apply_source_characteristics_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C38ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c38_apply_source_characteristics_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c39_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C39DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c39_draw_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c39_draw_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c39_draw_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_DRAW_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c39_draw_spec: missing string op"))?;
    if op_value != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c39_draw_spec: expected op draw, got {op_value}"
        )));
    }
    serde_json::from_value::<C39DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c39_draw_spec: invalid spec: {err}"))
    })
}

pub fn parse_c40_retarget_stack_item_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C40RetargetStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_RETARGET_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_RETARGET_STACK_ITEM_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: missing string op"))?;
    if op_value != "retarget_stack_item" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: expected op retarget_stack_item, got {op_value}"
        )));
    }
    serde_json::from_value::<C40RetargetStackItemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c40_retarget_stack_item_spec: invalid spec: {err}"))
    })
}

pub fn parse_c41_apply_if_public_condition_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C41ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: missing string op"))?;
    if op_value != "apply_if_public_condition" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: expected op apply_if_public_condition, got {op_value}"
        )));
    }
    serde_json::from_value::<C41ApplyIfPublicConditionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c41_apply_if_public_condition_spec: invalid spec: {err}"))
    })
}

pub fn parse_c42_create_treasure_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C42CreateTreasureSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c42_create_treasure_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c42_create_treasure_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_CREATE_TREASURE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c42_create_treasure_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_CREATE_TREASURE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c42_create_treasure_spec: missing string op"))?;
    if op_value != "create_treasure" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c42_create_treasure_spec: expected op create_treasure, got {op_value}"
        )));
    }
    serde_json::from_value::<C42CreateTreasureSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c42_create_treasure_spec: invalid spec: {err}"))
    })
}

pub fn parse_c43_recycle_graveyards_into_libraries_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C43RecycleGraveyardsIntoLibrariesSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_RECYCLE_GRAVEYARDS_INTO_LIBRARIES_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: missing string op"))?;
    if op_value != "recycle_graveyards_into_libraries" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: expected op recycle_graveyards_into_libraries, got {op_value}"
        )));
    }
    serde_json::from_value::<C43RecycleGraveyardsIntoLibrariesSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c43_recycle_graveyards_into_libraries_spec: invalid spec: {err}"))
    })
}

pub fn parse_c44_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C44ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: missing string op"))?;
    if op_value != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: expected op modify_stats_until_end_of_turn, got {op_value}"
        )));
    }
    serde_json::from_value::<C44ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c44_modify_stats_until_end_of_turn_spec: invalid spec: {err}"))
    })
}

pub fn parse_c45_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<C45DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c45_damage_spec: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_45::parse_c45_damage_spec: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c45_damage_spec: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_DAMAGE_EXACT_KEYS
        )));
    }
    let op_value = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_45::parse_c45_damage_spec: missing string op"))?;
    if op_value != "damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::parse_c45_damage_spec: expected op damage, got {op_value}"
        )));
    }
    serde_json::from_value::<C45DamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_45::parse_c45_damage_spec: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_2_9_45(
    schema_version: u16,
    entry_key: &str,
    node: &Value,
) -> LoweringResult<Value> {
    if schema_version < MIN_W8_BULK_2_9_45_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::dispatch: requires schema_version >= {MIN_W8_BULK_2_9_45_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    match entry_key {
        "c01:offer_optional_effect" => {
            let spec = parse_c01_offer_optional_effect_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c01:offer_optional_effect): serialize failed: {err}"))
            })
        }
        "c02:create_token" => {
            let spec = parse_c02_create_token_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c02:create_token): serialize failed: {err}"))
            })
        }
        "c03:ability_entry" => {
            let spec = parse_c03_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c03:ability_entry): serialize failed: {err}"))
            })
        }
        "c04:apply_source_characteristics_until_end_of_turn" => {
            let spec = parse_c04_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c04:apply_source_characteristics_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c05:choose_objects" => {
            let spec = parse_c05_choose_objects_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c05:choose_objects): serialize failed: {err}"))
            })
        }
        "c06:mill" => {
            let spec = parse_c06_mill_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c06:mill): serialize failed: {err}"))
            })
        }
        "c07:create_token" => {
            let spec = parse_c07_create_token_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c07:create_token): serialize failed: {err}"))
            })
        }
        "c08:creature_power_damage" => {
            let spec = parse_c08_creature_power_damage_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c08:creature_power_damage): serialize failed: {err}"))
            })
        }
        "c09:ability_entry" => {
            let spec = parse_c09_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c09:ability_entry): serialize failed: {err}"))
            })
        }
        "c10:linked_exile_return" => {
            let spec = parse_c10_linked_exile_return_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c10:linked_exile_return): serialize failed: {err}"))
            })
        }
        "c11:hostile_negotiations_piles" => {
            let spec = parse_c11_hostile_negotiations_piles_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c11:hostile_negotiations_piles): serialize failed: {err}"))
            })
        }
        "c12:draw" => {
            let spec = parse_c12_draw_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c12:draw): serialize failed: {err}"))
            })
        }
        "c13:increment_each_counter_kind_on_target" => {
            let spec = parse_c13_increment_each_counter_kind_on_target_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c13:increment_each_counter_kind_on_target): serialize failed: {err}"))
            })
        }
        "c14:gain_control" => {
            let spec = parse_c14_gain_control_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c14:gain_control): serialize failed: {err}"))
            })
        }
        "c15:destroy_all" => {
            let spec = parse_c15_destroy_all_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c15:destroy_all): serialize failed: {err}"))
            })
        }
        "c16:create_token" => {
            let spec = parse_c16_create_token_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c16:create_token): serialize failed: {err}"))
            })
        }
        "c17:fixed_library_selection" => {
            let spec = parse_c17_fixed_library_selection_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c17:fixed_library_selection): serialize failed: {err}"))
            })
        }
        "c18:choose_target_basic_land_type" => {
            let spec = parse_c18_choose_target_basic_land_type_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c18:choose_target_basic_land_type): serialize failed: {err}"))
            })
        }
        "c19:create_token" => {
            let spec = parse_c19_create_token_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c19:create_token): serialize failed: {err}"))
            })
        }
        "c20:ability_entry" => {
            let spec = parse_c20_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c20:ability_entry): serialize failed: {err}"))
            })
        }
        "c21:draw" => {
            let spec = parse_c21_draw_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c21:draw): serialize failed: {err}"))
            })
        }
        "c22:apply_source_characteristics_until_end_of_turn" => {
            let spec = parse_c22_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c22:apply_source_characteristics_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c23:retarget_stack_item" => {
            let spec = parse_c23_retarget_stack_item_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c23:retarget_stack_item): serialize failed: {err}"))
            })
        }
        "c24:ability_entry" => {
            let spec = parse_c24_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c24:ability_entry): serialize failed: {err}"))
            })
        }
        "c25:fixed_impulse_access" => {
            let spec = parse_c25_fixed_impulse_access_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c25:fixed_impulse_access): serialize failed: {err}"))
            })
        }
        "c26:life" => {
            let spec = parse_c26_life_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c26:life): serialize failed: {err}"))
            })
        }
        "c27:exile_public_graveyard_targets" => {
            let spec = parse_c27_exile_public_graveyard_targets_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c27:exile_public_graveyard_targets): serialize failed: {err}"))
            })
        }
        "c28:apply_source_characteristics_until_end_of_turn" => {
            let spec = parse_c28_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c28:apply_source_characteristics_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c29:offer_modular_counter_transfer" => {
            let spec = parse_c29_offer_modular_counter_transfer_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c29:offer_modular_counter_transfer): serialize failed: {err}"))
            })
        }
        "c30:ability_entry" => {
            let spec = parse_c30_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c30:ability_entry): serialize failed: {err}"))
            })
        }
        "c31:ability_entry" => {
            let spec = parse_c31_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c31:ability_entry): serialize failed: {err}"))
            })
        }
        "c32:offer_optional_mana_payment" => {
            let spec = parse_c32_offer_optional_mana_payment_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c32:offer_optional_mana_payment): serialize failed: {err}"))
            })
        }
        "c33:modify_stats_until_end_of_turn" => {
            let spec = parse_c33_modify_stats_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c33:modify_stats_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c34:recycle_graveyards_into_libraries" => {
            let spec = parse_c34_recycle_graveyards_into_libraries_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c34:recycle_graveyards_into_libraries): serialize failed: {err}"))
            })
        }
        "c35:draw" => {
            let spec = parse_c35_draw_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c35:draw): serialize failed: {err}"))
            })
        }
        "c36:ability_entry" => {
            let spec = parse_c36_ability_entry_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c36:ability_entry): serialize failed: {err}"))
            })
        }
        "c37:choose_option" => {
            let spec = parse_c37_choose_option_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c37:choose_option): serialize failed: {err}"))
            })
        }
        "c38:apply_source_characteristics_until_end_of_turn" => {
            let spec = parse_c38_apply_source_characteristics_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c38:apply_source_characteristics_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c39:draw" => {
            let spec = parse_c39_draw_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c39:draw): serialize failed: {err}"))
            })
        }
        "c40:retarget_stack_item" => {
            let spec = parse_c40_retarget_stack_item_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c40:retarget_stack_item): serialize failed: {err}"))
            })
        }
        "c41:apply_if_public_condition" => {
            let spec = parse_c41_apply_if_public_condition_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c41:apply_if_public_condition): serialize failed: {err}"))
            })
        }
        "c42:create_treasure" => {
            let spec = parse_c42_create_treasure_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c42:create_treasure): serialize failed: {err}"))
            })
        }
        "c43:recycle_graveyards_into_libraries" => {
            let spec = parse_c43_recycle_graveyards_into_libraries_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c43:recycle_graveyards_into_libraries): serialize failed: {err}"))
            })
        }
        "c44:modify_stats_until_end_of_turn" => {
            let spec = parse_c44_modify_stats_until_end_of_turn_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c44:modify_stats_until_end_of_turn): serialize failed: {err}"))
            })
        }
        "c45:damage" => {
            let spec = parse_c45_damage_spec(schema_version, node)?;
            serde_json::to_value(spec).map_err(|err| {
                LoweringError::native(format!("w8_bulk_2_9_45::dispatch(c45:damage): serialize failed: {err}"))
            })
        }
        other => Err(LoweringError::native(format!(
            "w8_bulk_2_9_45::dispatch: unsupported entry key {other}"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 real corpus payloads + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n1: Value = serde_json::from_str("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("valid json");
        let s1 = parse_c01_offer_optional_effect_spec(6, &n1).expect("offer_optional_effect");
        assert_eq!(s1.op, "offer_optional_effect");
        let d1 = dispatch_w8_bulk_2_9_45(6, "c01:offer_optional_effect", &n1).expect("dispatch");
        assert_eq!(d1.get("op").and_then(Value::as_str), Some("offer_optional_effect"));
        let n2: Value = serde_json::from_str("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"crew_power_bonus\", \"value\": {\"amount\": 2, \"saddle_mounts\": true, \"schema_version\": 2}}], \"colors\": [], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Pilot\"}, \"controller\": \"$controller\", \"name\": \"Pilot Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s2 = parse_c02_create_token_spec(6, &n2).expect("create_token");
        assert_eq!(s2.op, "create_token");
        let d2 = dispatch_w8_bulk_2_9_45(6, "c02:create_token", &n2).expect("dispatch");
        assert_eq!(d2.get("op").and_then(Value::as_str), Some("create_token"));
        let n3: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s3 = parse_c03_ability_entry_spec(6, &n3).expect("ability_entry");
        assert_eq!(s3.op, "ability_entry");
        let d3 = dispatch_w8_bulk_2_9_45(6, "c03:ability_entry", &n3).expect("dispatch");
        assert_eq!(d3.get("op").and_then(Value::as_str), Some("ability_entry"));
        let n4: Value = serde_json::from_str("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 2, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 2}").expect("valid json");
        let s4 = parse_c04_apply_source_characteristics_until_end_of_turn_spec(6, &n4).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s4.op, "apply_source_characteristics_until_end_of_turn");
        let d4 = dispatch_w8_bulk_2_9_45(6, "c04:apply_source_characteristics_until_end_of_turn", &n4).expect("dispatch");
        assert_eq!(d4.get("op").and_then(Value::as_str), Some("apply_source_characteristics_until_end_of_turn"));
        let n5: Value = serde_json::from_str("{\"op\": \"choose_objects\", \"own_commander_return\": {\"schema_version\": 2}, \"player\": \"$controller\"}").expect("valid json");
        let s5 = parse_c05_choose_objects_spec(6, &n5).expect("choose_objects");
        assert_eq!(s5.op, "choose_objects");
        let d5 = dispatch_w8_bulk_2_9_45(6, "c05:choose_objects", &n5).expect("dispatch");
        assert_eq!(d5.get("op").and_then(Value::as_str), Some("choose_objects"));
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6: Value = serde_json::from_str("{\"count\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"mill\", \"player\": \"$target.0\"}").expect("valid json");
        let s6 = parse_c06_mill_spec(6, &n6).expect("mill");
        assert_eq!(s6.op, "mill");
        let d6 = dispatch_w8_bulk_2_9_45(6, "c06:mill", &n6).expect("dispatch");
        assert_eq!(d6.get("op").and_then(Value::as_str), Some("mill"));
        let n7: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [], \"keywords\": [\"Haste\"], \"literal_token_name_version\": 1, \"power\": {\"binding_id\": \"front:front:n2:scalar:x:4c963211e74881774170bb7d\", \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"charge\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"toughness\": {\"binding_id\": \"front:front:n2:scalar:x:4c963211e74881774170bb7d\", \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"charge\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"type_line\": \"Token Artifact Creature \u{2014} Golem\"}, \"controller\": \"$controller\", \"name\": \"Golem Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s7 = parse_c07_create_token_spec(6, &n7).expect("create_token");
        assert_eq!(s7.op, "create_token");
        let d7 = dispatch_w8_bulk_2_9_45(6, "c07:create_token", &n7).expect("dispatch");
        assert_eq!(d7.get("op").and_then(Value::as_str), Some("create_token"));
        let n8: Value = serde_json::from_str("{\"kind\": \"bite\", \"op\": \"creature_power_damage\", \"source\": \"$source\", \"source_lki\": \"$context.creature_power_damage_source_lki\", \"target\": \"$target.0\", \"target_must_be_creature\": true}").expect("valid json");
        let s8 = parse_c08_creature_power_damage_spec(6, &n8).expect("creature_power_damage");
        assert_eq!(s8.op, "creature_power_damage");
        let d8 = dispatch_w8_bulk_2_9_45(6, "c08:creature_power_damage", &n8).expect("dispatch");
        assert_eq!(d8.get("op").and_then(Value::as_str), Some("creature_power_damage"));
        let n9: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s9 = parse_c09_ability_entry_spec(6, &n9).expect("ability_entry");
        assert_eq!(s9.op, "ability_entry");
        let d9 = dispatch_w8_bulk_2_9_45(6, "c09:ability_entry", &n9).expect("dispatch");
        assert_eq!(d9.get("op").and_then(Value::as_str), Some("ability_entry"));
        let n10: Value = serde_json::from_str("{\"binding_id\": \"blink:conditional-exile-cast-incarnation\", \"cards\": \"$targets\", \"op\": \"linked_exile_return\", \"phase\": \"exile\", \"spec\": {\"controller\": \"owner\", \"entry_counters\": [], \"keywords\": [], \"schema_version\": 20, \"tapped\": false, \"timing\": \"source_departure\"}}").expect("valid json");
        let s10 = parse_c10_linked_exile_return_spec(6, &n10).expect("linked_exile_return");
        assert_eq!(s10.op, "linked_exile_return");
        let d10 = dispatch_w8_bulk_2_9_45(6, "c10:linked_exile_return", &n10).expect("dispatch");
        assert_eq!(d10.get("op").and_then(Value::as_str), Some("linked_exile_return"));
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"controller\": \"$controller\", \"life_loss\": 3, \"op\": \"hostile_negotiations_piles\", \"pile_size\": 3, \"player\": \"$controller\", \"schema_version\": 1, \"stage\": \"start\"}").expect("valid json");
        let s11 = parse_c11_hostile_negotiations_piles_spec(6, &n11).expect("hostile_negotiations_piles");
        assert_eq!(s11.op, "hostile_negotiations_piles");
        let d11 = dispatch_w8_bulk_2_9_45(6, "c11:hostile_negotiations_piles", &n11).expect("dispatch");
        assert_eq!(d11.get("op").and_then(Value::as_str), Some("hostile_negotiations_piles"));
        let n12: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s12 = parse_c12_draw_spec(6, &n12).expect("draw");
        assert_eq!(s12.op, "draw");
        let d12 = dispatch_w8_bulk_2_9_45(6, "c12:draw", &n12).expect("dispatch");
        assert_eq!(d12.get("op").and_then(Value::as_str), Some("draw"));
        let n13: Value = serde_json::from_str("{\"op\": \"increment_each_counter_kind_on_target\", \"schema_version\": 1, \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s13 = parse_c13_increment_each_counter_kind_on_target_spec(6, &n13).expect("increment_each_counter_kind_on_target");
        assert_eq!(s13.op, "increment_each_counter_kind_on_target");
        let d13 = dispatch_w8_bulk_2_9_45(6, "c13:increment_each_counter_kind_on_target", &n13).expect("dispatch");
        assert_eq!(d13.get("op").and_then(Value::as_str), Some("increment_each_counter_kind_on_target"));
        let n14: Value = serde_json::from_str("{\"card\": \"$target.0\", \"controller\": \"$controller\", \"duration\": \"zone_object\", \"op\": \"gain_control\", \"source\": \"$source\"}").expect("valid json");
        let s14 = parse_c14_gain_control_spec(6, &n14).expect("gain_control");
        assert_eq!(s14.op, "gain_control");
        let d14 = dispatch_w8_bulk_2_9_45(6, "c14:gain_control", &n14).expect("dispatch");
        assert_eq!(d14.get("op").and_then(Value::as_str), Some("gain_control"));
        let n15: Value = serde_json::from_str("{\"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"mana_value_filter\": {\"comparison\": \"at_most\", \"schema_version\": 1, \"value\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}}, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [\"land\"], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}, \"source\": \"$source\"}").expect("valid json");
        let s15 = parse_c15_destroy_all_spec(6, &n15).expect("destroy_all");
        assert_eq!(s15.op, "destroy_all");
        let d15 = dispatch_w8_bulk_2_9_45(6, "c15:destroy_all", &n15).expect("dispatch");
        assert_eq!(d15.get("op").and_then(Value::as_str), Some("destroy_all"));
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature \u{2014} Spirit\"}, \"controller\": \"$controller\", \"created_token_haste_version\": 1, \"name\": \"Spirit Token\", \"op\": \"create_token\", \"quantity\": 2}").expect("valid json");
        let s16 = parse_c16_create_token_spec(6, &n16).expect("create_token");
        assert_eq!(s16.op, "create_token");
        let d16 = dispatch_w8_bulk_2_9_45(6, "c16:create_token", &n16).expect("dispatch");
        assert_eq!(d16.get("op").and_then(Value::as_str), Some("create_token"));
        let n17: Value = serde_json::from_str("{\"look_count\": 3, \"maximum\": 1, \"minimum\": 0, \"op\": \"fixed_library_selection\", \"player\": \"$controller\", \"predicate_groups\": [[{\"colorless\": null, \"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_subtypes\": [], \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"state_predicate\": null, \"subtypes_all\": [], \"subtypes_any\": [\"hero\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"library\"]}]], \"public_reveal\": false, \"remainder_destination\": \"library_bottom\", \"remainder_order\": \"chosen\", \"selected_reveal\": true, \"selection_policy\": \"up_to_matching\"}").expect("valid json");
        let s17 = parse_c17_fixed_library_selection_spec(6, &n17).expect("fixed_library_selection");
        assert_eq!(s17.op, "fixed_library_selection");
        let d17 = dispatch_w8_bulk_2_9_45(6, "c17:fixed_library_selection", &n17).expect("dispatch");
        assert_eq!(d17.get("op").and_then(Value::as_str), Some("fixed_library_selection"));
        let n18: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"choose_target_basic_land_type\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid json");
        let s18 = parse_c18_choose_target_basic_land_type_spec(6, &n18).expect("choose_target_basic_land_type");
        assert_eq!(s18.op, "choose_target_basic_land_type");
        let d18 = dispatch_w8_bulk_2_9_45(6, "c18:choose_target_basic_land_type", &n18).expect("dispatch");
        assert_eq!(d18.get("op").and_then(Value::as_str), Some("choose_target_basic_land_type"));
        let n19: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"B\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"5\", \"toughness\": \"5\", \"type_line\": \"Token Creature \u{2014} Demon\"}, \"controller\": \"$controller\", \"name\": \"Demon Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid json");
        let s19 = parse_c19_create_token_spec(6, &n19).expect("create_token");
        assert_eq!(s19.op, "create_token");
        let d19 = dispatch_w8_bulk_2_9_45(6, "c19:create_token", &n19).expect("dispatch");
        assert_eq!(d19.get("op").and_then(Value::as_str), Some("create_token"));
        let n20: Value = serde_json::from_str("{\"ability_id\": \"ability:ab1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s20 = parse_c20_ability_entry_spec(6, &n20).expect("ability_entry");
        assert_eq!(s20.op, "ability_entry");
        let d20 = dispatch_w8_bulk_2_9_45(6, "c20:ability_entry", &n20).expect("dispatch");
        assert_eq!(d20.get("op").and_then(Value::as_str), Some("ability_entry"));
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s21 = parse_c21_draw_spec(6, &n21).expect("draw");
        assert_eq!(s21.op, "draw");
        let d21 = dispatch_w8_bulk_2_9_45(6, "c21:draw", &n21).expect("dispatch");
        assert_eq!(d21.get("op").and_then(Value::as_str), Some("draw"));
        let n22: Value = serde_json::from_str("{\"card\": \"$source.zone_object\", \"characteristics\": {\"base_power\": 3, \"base_toughness\": 5, \"card_types\": [\"Creature\"], \"colors\": null, \"creature_subtypes\": [\"Dinosaur\", \"Hero\"], \"keywords\": [\"Reach\", \"Vigilance\"], \"remove_all_abilities\": false, \"retain_creature_subtypes\": false, \"retain_types\": false, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}").expect("valid json");
        let s22 = parse_c22_apply_source_characteristics_until_end_of_turn_spec(6, &n22).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s22.op, "apply_source_characteristics_until_end_of_turn");
        let d22 = dispatch_w8_bulk_2_9_45(6, "c22:apply_source_characteristics_until_end_of_turn", &n22).expect("dispatch");
        assert_eq!(d22.get("op").and_then(Value::as_str), Some("apply_source_characteristics_until_end_of_turn"));
        let n23: Value = serde_json::from_str("{\"mandatory_single_stack_target_change\": 1, \"op\": \"retarget_stack_item\", \"stack\": \"$target.0\"}").expect("valid json");
        let s23 = parse_c23_retarget_stack_item_spec(6, &n23).expect("retarget_stack_item");
        assert_eq!(s23.op, "retarget_stack_item");
        let d23 = dispatch_w8_bulk_2_9_45(6, "c23:retarget_stack_item", &n23).expect("dispatch");
        assert_eq!(d23.get("op").and_then(Value::as_str), Some("retarget_stack_item"));
        let n24: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s24 = parse_c24_ability_entry_spec(6, &n24).expect("ability_entry");
        assert_eq!(s24.op, "ability_entry");
        let d24 = dispatch_w8_bulk_2_9_45(6, "c24:ability_entry", &n24).expect("dispatch");
        assert_eq!(d24.get("op").and_then(Value::as_str), Some("ability_entry"));
        let n25: Value = serde_json::from_str("{\"count\": 2, \"duration\": \"until_end_of_turn\", \"op\": \"fixed_impulse_access\", \"player\": \"$controller\"}").expect("valid json");
        let s25 = parse_c25_fixed_impulse_access_spec(6, &n25).expect("fixed_impulse_access");
        assert_eq!(s25.op, "fixed_impulse_access");
        let d25 = dispatch_w8_bulk_2_9_45(6, "c25:fixed_impulse_access", &n25).expect("dispatch");
        assert_eq!(d25.get("op").and_then(Value::as_str), Some("fixed_impulse_access"));
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"delta\": 1, \"op\": \"life\", \"player\": \"$controller\"}").expect("valid json");
        let s26 = parse_c26_life_spec(6, &n26).expect("life");
        assert_eq!(s26.op, "life");
        let d26 = dispatch_w8_bulk_2_9_45(6, "c26:life", &n26).expect("dispatch");
        assert_eq!(d26.get("op").and_then(Value::as_str), Some("life"));
        let n27: Value = serde_json::from_str("{\"cards\": \"$targets\", \"linked_graveyard_mana_pair\": \"ability-exile:452d79f97a82e8906f65981c\", \"linked_graveyard_mana_source\": \"$context.linked_graveyard_mana_source\", \"maximum_targets\": 2, \"op\": \"exile_public_graveyard_targets\"}").expect("valid json");
        let s27 = parse_c27_exile_public_graveyard_targets_spec(6, &n27).expect("exile_public_graveyard_targets");
        assert_eq!(s27.op, "exile_public_graveyard_targets");
        let d27 = dispatch_w8_bulk_2_9_45(6, "c27:exile_public_graveyard_targets", &n27).expect("dispatch");
        assert_eq!(d27.get("op").and_then(Value::as_str), Some("exile_public_graveyard_targets"));
        let n28: Value = serde_json::from_str("{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 5, \"base_toughness\": 5, \"card_types\": null, \"colors\": null, \"creature_subtypes\": null, \"keywords\": [\"Trample\"], \"remove_all_abilities\": false, \"retain_creature_subtypes\": false, \"retain_types\": false, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}").expect("valid json");
        let s28 = parse_c28_apply_source_characteristics_until_end_of_turn_spec(6, &n28).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s28.op, "apply_source_characteristics_until_end_of_turn");
        let d28 = dispatch_w8_bulk_2_9_45(6, "c28:apply_source_characteristics_until_end_of_turn", &n28).expect("dispatch");
        assert_eq!(d28.get("op").and_then(Value::as_str), Some("apply_source_characteristics_until_end_of_turn"));
        let n29: Value = serde_json::from_str("{\"amount\": \"$context.modular_counter_count\", \"card\": \"$target.0\", \"counter_snapshot\": \"$context.modular_counter_snapshot\", \"op\": \"offer_modular_counter_transfer\", \"player\": \"$controller\", \"rule_id\": \"702.43a\", \"source\": \"$stack\"}").expect("valid json");
        let s29 = parse_c29_offer_modular_counter_transfer_spec(6, &n29).expect("offer_modular_counter_transfer");
        assert_eq!(s29.op, "offer_modular_counter_transfer");
        let d29 = dispatch_w8_bulk_2_9_45(6, "c29:offer_modular_counter_transfer", &n29).expect("dispatch");
        assert_eq!(d29.get("op").and_then(Value::as_str), Some("offer_modular_counter_transfer"));
        let n30: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s30 = parse_c30_ability_entry_spec(6, &n30).expect("ability_entry");
        assert_eq!(s30.op, "ability_entry");
        let d30 = dispatch_w8_bulk_2_9_45(6, "c30:ability_entry", &n30).expect("dispatch");
        assert_eq!(d30.get("op").and_then(Value::as_str), Some("ability_entry"));
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"ability_id\": \"static:front:n2\", \"op\": \"ability_entry\"}").expect("valid json");
        let s31 = parse_c31_ability_entry_spec(6, &n31).expect("ability_entry");
        assert_eq!(s31.op, "ability_entry");
        let d31 = dispatch_w8_bulk_2_9_45(6, "c31:ability_entry", &n31).expect("dispatch");
        assert_eq!(d31.get("op").and_then(Value::as_str), Some("ability_entry"));
        let n32: Value = serde_json::from_str("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 2, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}").expect("valid json");
        let s32 = parse_c32_offer_optional_mana_payment_spec(6, &n32).expect("offer_optional_mana_payment");
        assert_eq!(s32.op, "offer_optional_mana_payment");
        let d32 = dispatch_w8_bulk_2_9_45(6, "c32:offer_optional_mana_payment", &n32).expect("dispatch");
        assert_eq!(d32.get("op").and_then(Value::as_str), Some("offer_optional_mana_payment"));
        let n33: Value = serde_json::from_str("{\"card\": \"$target_group.clause_0.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": 2, \"toughness\": 2}").expect("valid json");
        let s33 = parse_c33_modify_stats_until_end_of_turn_spec(6, &n33).expect("modify_stats_until_end_of_turn");
        assert_eq!(s33.op, "modify_stats_until_end_of_turn");
        let d33 = dispatch_w8_bulk_2_9_45(6, "c33:modify_stats_until_end_of_turn", &n33).expect("dispatch");
        assert_eq!(d33.get("op").and_then(Value::as_str), Some("modify_stats_until_end_of_turn"));
        let n34: Value = serde_json::from_str("{\"op\": \"recycle_graveyards_into_libraries\", \"player\": \"all\", \"recycling\": {\"include_hand\": true, \"schema_version\": 2, \"scope\": \"all_players\"}}").expect("valid json");
        let s34 = parse_c34_recycle_graveyards_into_libraries_spec(6, &n34).expect("recycle_graveyards_into_libraries");
        assert_eq!(s34.op, "recycle_graveyards_into_libraries");
        let d34 = dispatch_w8_bulk_2_9_45(6, "c34:recycle_graveyards_into_libraries", &n34).expect("dispatch");
        assert_eq!(d34.get("op").and_then(Value::as_str), Some("recycle_graveyards_into_libraries"));
        let n35: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s35 = parse_c35_draw_spec(6, &n35).expect("draw");
        assert_eq!(s35.op, "draw");
        let d35 = dispatch_w8_bulk_2_9_45(6, "c35:draw", &n35).expect("dispatch");
        assert_eq!(d35.get("op").and_then(Value::as_str), Some("draw"));
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"ability_id\": \"static:front:n1\", \"op\": \"ability_entry\"}").expect("valid json");
        let s36 = parse_c36_ability_entry_spec(6, &n36).expect("ability_entry");
        assert_eq!(s36.op, "ability_entry");
        let d36 = dispatch_w8_bulk_2_9_45(6, "c36:ability_entry", &n36).expect("dispatch");
        assert_eq!(d36.get("op").and_then(Value::as_str), Some("ability_entry"));
        let n37: Value = serde_json::from_str("{\"op\": \"choose_option\", \"player\": \"$controller\", \"take_initiative\": {\"schema_version\": 1}}").expect("valid json");
        let s37 = parse_c37_choose_option_spec(6, &n37).expect("choose_option");
        assert_eq!(s37.op, "choose_option");
        let d37 = dispatch_w8_bulk_2_9_45(6, "c37:choose_option", &n37).expect("dispatch");
        assert_eq!(d37.get("op").and_then(Value::as_str), Some("choose_option"));
        let n38: Value = serde_json::from_str("{\"card\": \"$target.0\", \"characteristics\": {\"base_power\": 4, \"base_toughness\": 4, \"card_types\": [\"Creature\"], \"colors\": null, \"creature_subtypes\": [\"Elemental\"], \"keywords\": [\"Hexproof\", \"Haste\"], \"remove_all_abilities\": false, \"retain_creature_subtypes\": true, \"retain_types\": true, \"schema_version\": 2}, \"op\": \"apply_source_characteristics_until_end_of_turn\", \"schema_version\": 2}").expect("valid json");
        let s38 = parse_c38_apply_source_characteristics_until_end_of_turn_spec(6, &n38).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s38.op, "apply_source_characteristics_until_end_of_turn");
        let d38 = dispatch_w8_bulk_2_9_45(6, "c38:apply_source_characteristics_until_end_of_turn", &n38).expect("dispatch");
        assert_eq!(d38.get("op").and_then(Value::as_str), Some("apply_source_characteristics_until_end_of_turn"));
        let n39: Value = serde_json::from_str("{\"count\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"target_player_hand_count\", \"schema_version\": 4}, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid json");
        let s39 = parse_c39_draw_spec(6, &n39).expect("draw");
        assert_eq!(s39.op, "draw");
        let d39 = dispatch_w8_bulk_2_9_45(6, "c39:draw", &n39).expect("dispatch");
        assert_eq!(d39.get("op").and_then(Value::as_str), Some("draw"));
        let n40: Value = serde_json::from_str("{\"mandatory_single_stack_target_change\": 1, \"op\": \"retarget_stack_item\", \"stack\": \"$target.0\"}").expect("valid json");
        let s40 = parse_c40_retarget_stack_item_spec(6, &n40).expect("retarget_stack_item");
        assert_eq!(s40.op, "retarget_stack_item");
        let d40 = dispatch_w8_bulk_2_9_45(6, "c40:retarget_stack_item", &n40).expect("dispatch");
        assert_eq!(d40.get("op").and_then(Value::as_str), Some("retarget_stack_item"));
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"any_graveyard_count_at_least\", \"fact_parameter\": \"20\", \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"effects\": [{\"count\": 3, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"mechanic_ids\": [\"cr-121-drawing-a-card\"], \"op\": \"apply_if_public_condition\", \"otherwise_effects\": [{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}], \"otherwise_mechanic_ids\": [\"cr-121-drawing-a-card\"], \"player\": \"$controller\", \"prefix_mechanic_ids\": [], \"schema_version\": 3}").expect("valid json");
        let s41 = parse_c41_apply_if_public_condition_spec(6, &n41).expect("apply_if_public_condition");
        assert_eq!(s41.op, "apply_if_public_condition");
        let d41 = dispatch_w8_bulk_2_9_45(6, "c41:apply_if_public_condition", &n41).expect("dispatch");
        assert_eq!(d41.get("op").and_then(Value::as_str), Some("apply_if_public_condition"));
        let n42: Value = serde_json::from_str("{\"controller\": \"$controller\", \"op\": \"create_treasure\", \"vehicle_attack_treasure_per_crew\": {\"count_source\": \"distinct_crew_payers_this_turn\", \"schema_version\": 1, \"token_kind\": \"treasure\"}}").expect("valid json");
        let s42 = parse_c42_create_treasure_spec(6, &n42).expect("create_treasure");
        assert_eq!(s42.op, "create_treasure");
        let d42 = dispatch_w8_bulk_2_9_45(6, "c42:create_treasure", &n42).expect("dispatch");
        assert_eq!(d42.get("op").and_then(Value::as_str), Some("create_treasure"));
        let n43: Value = serde_json::from_str("{\"op\": \"recycle_graveyards_into_libraries\", \"player\": \"$controller\", \"recycling\": {\"include_hand\": true, \"schema_version\": 2, \"scope\": \"controller\"}}").expect("valid json");
        let s43 = parse_c43_recycle_graveyards_into_libraries_spec(6, &n43).expect("recycle_graveyards_into_libraries");
        assert_eq!(s43.op, "recycle_graveyards_into_libraries");
        let d43 = dispatch_w8_bulk_2_9_45(6, "c43:recycle_graveyards_into_libraries", &n43).expect("dispatch");
        assert_eq!(d43.get("op").and_then(Value::as_str), Some("recycle_graveyards_into_libraries"));
        let n44: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"toughness\": 0}").expect("valid json");
        let s44 = parse_c44_modify_stats_until_end_of_turn_spec(6, &n44).expect("modify_stats_until_end_of_turn");
        assert_eq!(s44.op, "modify_stats_until_end_of_turn");
        let d44 = dispatch_w8_bulk_2_9_45(6, "c44:modify_stats_until_end_of_turn", &n44).expect("dispatch");
        assert_eq!(d44.get("op").and_then(Value::as_str), Some("modify_stats_until_end_of_turn"));
        let n45: Value = serde_json::from_str("{\"amount\": 2, \"op\": \"damage\", \"source\": \"$source\", \"target\": \"$target.0\"}").expect("valid json");
        let s45 = parse_c45_damage_spec(6, &n45).expect("damage");
        assert_eq!(s45.op, "damage");
        let d45 = dispatch_w8_bulk_2_9_45(6, "c45:damage", &n45).expect("dispatch");
        assert_eq!(d45.get("op").and_then(Value::as_str), Some("damage"));
    }

    #[test]
    fn rejects_old_schema_unknown_keys_and_bad_dispatch() {
        let valid: Value = serde_json::from_str("{\"effects\": [{\"destination\": \"hand\", \"op\": \"self_zone_move\", \"origin\": \"graveyard\", \"source_form\": \"card\", \"tapped\": false, \"triggered_graveyard_hand_version\": 1}], \"op\": \"offer_optional_effect\", \"player\": \"$controller\"}").expect("valid json");
        assert!(parse_c01_offer_optional_effect_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_45(5, "c01:offer_optional_effect", &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_c01_offer_optional_effect_spec(6, &extra).is_err());
        assert!(dispatch_w8_bulk_2_9_45(6, "c00:nonexistent", &valid).is_err());
    }
}
