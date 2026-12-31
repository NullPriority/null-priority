//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `findings`-bearing cards whose `oracle_id` begins with hex
//! `6` or `7` (excluding `p2_*` and `card_level_only`), sorted by `oracle_id`
//! ascending, slice `[45:90]`, mined from `np_project_v6_wave7_final/results.jsonl`
//! and joined against `corpus_enriched_jsonl` (see `w8_reports/w8v_09_bulk_2_9_10.json`).
//!
//! Covered cards/opcodes (45 unique cards, tier `2_9`):
//! 1. `apply_source_characteristics_until_end_of_turn` (`C01ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Fearless Pup (61295adf-9a58-479a-b6e5-403aa0876c22)
//! 2. `life_loss_then_gain_actual` (`C02LifeLossThenGainActualSpec`) — Debt to the Deathless (6130f22d-7901-4f9f-b777-27bb0dacc063)
//! 3. `apply_source_characteristics_until_end_of_turn` (`C03ApplySourceCharacteristicsUntilEndOfTurnSpec`) — Hisoka's Guard (6136f019-da8f-471e-9ac5-41e535aa8a21)
//! 4. `draw` (`C04DrawSpec`) — Blue Sun's Zenith (613a41b8-0b4f-4995-bf1e-ca41f96e6438)
//! 5. `add_types_until_end_of_turn` (`C05AddTypesUntilEndOfTurnSpec`) — Nautiloid Ship (613a8774-165e-4cf6-ad43-124f9ffc9980)
//! 6. `destroy_all` (`C06DestroyAllSpec`) — Street Sweeper (613d1a33-9fe5-48db-8277-955a055a787e)
//! 7. `choose_cards_apnap` (`C07ChooseCardsApnapSpec`) — Odylic Wraith (613fa223-856e-49c4-8952-224895e00b5e)
//! 8. `damage_fixed_set` (`C08DamageFixedSetSpec`) — Corrosive Gale (6143073f-4110-4a37-bc0c-89fbda2fc839)
//! 9. `choose_option` (`C09ChooseOptionSpec`) — Alchor's Tomb (61473d8e-45f1-4753-918d-04918a466031)
//! 10. `create_token` (`C10CreateTokenSpec`) — Funnel-Web Recluse (6148fcf5-466a-43aa-a0f3-d3d9fae4d883)
//! 11. `return_random_graveyard_cards` (`C11ReturnRandomGraveyardCardsSpec`) — Ghoulraiser (614f748b-5d31-440d-a7c0-3ba12dc63c24)
//! 12. `kind_static` (`C12KindStaticSpec`) — Grim Wanderer (614feadd-b74f-4d9c-a0a3-3a63724956af)
//! 13. `copy_stack_item` (`C13CopyStackItemSpec`) — Gogo, Master of Mimicry (61586052-7d69-489c-84c4-0359228d131b)
//! 14. `self_zone_move` (`C14SelfZoneMoveSpec`) — Promise of Bunrei (6158ab85-a929-472c-9618-8e76d2d4b228)
//! 15. `choose_cards_apnap` (`C15ChooseCardsApnapSpec`) — Soul Shatter (615927c2-3fb0-4e64-a1a7-55fb56de1423)
//! 16. `apply_if_public_condition` (`C16ApplyIfPublicConditionSpec`) — Increasing Savagery (616c7f45-5295-4b8c-a828-ff3a5ba4d917)
//! 17. `amass` (`C17AmassSpec`) — Vizier of the Scorpion (61897e1b-dea0-44c2-9e38-6e2627647e17)
//! 18. `kind_static` (`C18KindStaticSpec`) — Daunting Defender (618f29e1-0ea0-4457-91a6-7210f7619c9a)
//! 19. `modify_stats_until_end_of_turn` (`C19ModifyStatsUntilEndOfTurnSpec`) — Wild Ride (61978202-538b-4f92-acfc-e95f4a6ce466)
//! 20. `search` (`C20SearchSpec`) — Injector Crocodile (619c7d51-51d1-4467-a58b-4f275ff9df0f)
//! 21. `create_token_batch` (`C21CreateTokenBatchSpec`) — Kambal, Profiteering Mayor (619e0686-e88c-4238-8364-75395e733533)
//! 22. `create_token_batch` (`C22CreateTokenBatchSpec`) — Second Harvest (61a6341e-0d36-44b6-8026-9c87c8ef61cb)
//! 23. `search` (`C23SearchSpec`) — Wirewood Guardian (61ade140-5b11-4882-82e5-a075fc80b260)
//! 24. `modify_stats_until_end_of_turn` (`C24ModifyStatsUntilEndOfTurnSpec`) — Strength of Cedars (61b29c75-00d0-4ddb-9e27-cfd47302830e)
//! 25. `tap` (`C25TapSpec`) — Thirst (61b3ad9d-485f-4479-b18f-506847af43f2)
//! 26. `kind_activated` (`C26KindActivatedSpec`) — Wooded Bastion (61b85077-64aa-4bcc-890d-2d88da9543c0)
//! 27. `draw` (`C27DrawSpec`) — Narci, Fable Singer (61bbf710-4eb4-4e11-be6e-700a0c6a41ee)
//! 28. `place_player_counters` (`C28PlacePlayerCountersSpec`) — Aether Hub (61c89b11-65c9-4fda-bbcd-d84de25df801)
//! 29. `create_token` (`C29CreateTokenSpec`) — Inspired Sphinx (61cceb14-9568-4a5e-9b56-07afa6407df2)
//! 30. `draw` (`C30DrawSpec`) — Sunfire Balm (61d2f269-8674-4429-a07c-59972afd9ede)
//! 31. `grant_declaration_restriction_until_end_of_turn` (`C31GrantDeclarationRestrictionUntilEndOfTurnSpec`) — Seismic Elemental (61ec78da-979c-45cf-8be6-12aa24dc833a)
//! 32. `place_counters` (`C32PlaceCountersSpec`) — Cloakwood Swarmkeeper (61f09fcc-11cd-4999-a43a-54488b19861d)
//! 33. `choose_cards_apnap` (`C33ChooseCardsApnapSpec`) — Ruthless Winnower (61f68cf6-e083-4264-89b4-cc17749b2a8b)
//! 34. `kind_static` (`C34KindStaticSpec`) — Jinnie Fay, Jetmir's Second (61fbaaf2-4286-4e9a-b9cb-aa31262b596a)
//! 35. `exile_permanent` (`C35ExilePermanentSpec`) — Avenger en-Dal (62009b63-ca6c-4fb0-8c9a-eccdec51cb18)
//! 36. `p2_b7_37_momir_vig_green` (`C36P2B737MomirVigGreenSpec`) — Momir Vig, Simic Visionary (6202d1cf-5359-4783-846d-7f35460e42b4)
//! 37. `offer_optional_mana_payment` (`C37OfferOptionalManaPaymentSpec`) — Savai Thundermane (620a2037-8bf5-48e0-af94-f4f7d3650c60)
//! 38. `variable_library_selection` (`C38VariableLibrarySelectionSpec`) — Shadow Prophecy (620f3851-493d-496e-880a-4a9dee074e79)
//! 39. `life` (`C39LifeSpec`) — Oloro, Ageless Ascetic (620ff5f2-7d3f-467f-943d-3b62c2135023)
//! 40. `damage_fixed_set` (`C40DamageFixedSetSpec`) — Gang of Devils (62110234-690b-4498-8076-26ba910f9f92)
//! 41. `damage` (`C41DamageSpec`) — Masticore (621476a4-44bf-4f55-adb1-880cdd213f38)
//! 42. `kind_activated` (`C42KindActivatedSpec`) — Crosis's Attendant (6223b1c0-bfe0-490c-b2d4-28537b05f571)
//! 43. `kind_static` (`C43KindStaticSpec`) — Cursed Totem (6225a704-430a-4f56-ad87-0e8d87f285f5)
//! 44. `p2_b3_10_hatchery_sliver_replicate` (`C44P2B310HatcherySliverReplicateSpec`) — Hatchery Sliver (6227fb65-d7ef-4bc6-a076-9aa10941632c)
//! 45. `variable_library_selection` (`C45VariableLibrarySelectionSpec`) — Fomori Vault (622a53bd-d894-422c-a606-7126041afa02)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_10;`
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each opcode above to `super::w8_bulk_2_9_10::parse_cXX_<op>_spec(ctx.schema_version, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_10_SCHEMA_VERSION: u16 = 6;

const K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K02_LIFE_LOSS_THEN_GAIN_ACTUAL_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["cards", "keywords", "maximum_targets", "op", "power", "schema_version", "toughness", "while_source_remains_tapped"];
const K04_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K05_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "types"];
const K06_DESTROY_ALL_EXACT_KEYS: &[&str] = &["op", "set", "source"];
const K07_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const K08_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "groups", "op", "source"];
const K09_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "player", "prompt", "then_by_choice"];
const K10_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K11_RETURN_RANDOM_GRAVEYARD_CARDS_EXACT_KEYS: &[&str] = &["actor", "count", "op", "selection"];
const K12_KIND_STATIC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K13_COPY_STACK_ITEM_EXACT_KEYS: &[&str] = &["announced_ability_copies", "op", "stack"];
const K14_SELF_ZONE_MOVE_EXACT_KEYS: &[&str] = &["destination", "fixed_source_sacrifice_version", "op", "origin", "source_form", "tapped"];
const K15_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "greatest_power_sacrifice", "op", "players", "predicate", "prompt", "then", "zone"];
const K16_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K17_AMASS_EXACT_KEYS: &[&str] = &["amount", "op", "subtype"];
const K18_KIND_STATIC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K20_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K21_CREATE_TOKEN_BATCH_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K22_CREATE_TOKEN_BATCH_EXACT_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const K23_SEARCH_EXACT_KEYS: &[&str] = &["count", "destination", "op", "reveal", "selector", "shuffle_after", "zone"];
const K24_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K25_TAP_EXACT_KEYS: &[&str] = &["card", "op"];
const K26_KIND_ACTIVATED_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K27_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K28_PLACE_PLAYER_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "counter", "op", "source", "subjects"];
const K29_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K30_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K31_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["op", "restriction", "set"];
const K32_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K33_CHOOSE_CARDS_APNAP_EXACT_KEYS: &[&str] = &["actor", "count", "op", "players", "predicate", "prompt", "then", "zone"];
const K34_KIND_STATIC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K35_EXILE_PERMANENT_EXACT_KEYS: &[&str] = &["card", "op"];
const K36_P2_B7_37_MOMIR_VIG_GREEN_EXACT_KEYS: &[&str] = &["op", "p2_b7_37_version", "player"];
const K37_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["cost", "op", "payment", "player", "reflexive_program", "schema_version"];
const K38_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_reveal", "selection_policy"];
const K39_LIFE_EXACT_KEYS: &[&str] = &["delta", "op", "player"];
const K40_DAMAGE_FIXED_SET_EXACT_KEYS: &[&str] = &["amount", "announced_allocation", "op", "source"];
const K41_DAMAGE_EXACT_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K42_KIND_ACTIVATED_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K43_KIND_STATIC_EXACT_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const K44_P2_B3_10_HATCHERY_SLIVER_REPLICATE_EXACT_KEYS: &[&str] = &["mana_cost", "op", "p2_b3_10_version"];
const K45_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_reveal", "selection_policy"];

fn has_exact_keys(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|key| obj.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C01ApplySourceCharacteristicsUntilEndOfTurnSpec {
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
pub struct C02LifeLossThenGainActualSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C02LifeLossThenGainActualSpec {
    pub amount: C02LifeLossThenGainActualSpecAmount,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C03ApplySourceCharacteristicsUntilEndOfTurnSpec {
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
pub struct C04DrawSpecCount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C04DrawSpec {
    pub count: C04DrawSpecCount,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C05AddTypesUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C06DestroyAllSpecSet {
    pub schema_version: i64,
    pub scope: String,
    pub selection_kind: String,
    pub target_ref: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C06DestroyAllSpec {
    pub op: String,
    pub set: C06DestroyAllSpecSet,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C07ChooseCardsApnapSpecPredicate {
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
pub struct C07ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: C07ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08DamageFixedSetSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08DamageFixedSetSpecGroupsItemQuery {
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
pub struct C08DamageFixedSetSpecGroupsItem {
    pub controller_relation: String,
    pub kind: String,
    pub query: C08DamageFixedSetSpecGroupsItemQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C08DamageFixedSetSpec {
    pub amount: C08DamageFixedSetSpecAmount,
    pub groups: Vec<C08DamageFixedSetSpecGroupsItem>,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecOptionsItem {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecOptionsItem2 {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecOptionsItem3 {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecOptionsItem4 {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecOptionsItem5 {
    pub id: String,
    pub label: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoiceBItem {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoiceGItem {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoiceRItem {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoiceUItem {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoiceWItem {
    pub card: String,
    pub color_mode: String,
    pub colors: Vec<String>,
    pub duration: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpecThenByChoice {
    #[serde(rename = "B")]
    pub b: Vec<C09ChooseOptionSpecThenByChoiceBItem>,
    #[serde(rename = "G")]
    pub g: Vec<C09ChooseOptionSpecThenByChoiceGItem>,
    #[serde(rename = "R")]
    pub r: Vec<C09ChooseOptionSpecThenByChoiceRItem>,
    #[serde(rename = "U")]
    pub u: Vec<C09ChooseOptionSpecThenByChoiceUItem>,
    #[serde(rename = "W")]
    pub w: Vec<C09ChooseOptionSpecThenByChoiceWItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C09ChooseOptionSpec {
    pub op: String,
    pub options: Vec<Value>,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: C09ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C10CreateTokenSpecCharacteristics {
    pub activated_ability_profile: String,
    pub display_text: String,
    pub literal_token_name_version: i64,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C10CreateTokenSpec {
    pub characteristics: C10CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C11ReturnRandomGraveyardCardsSpecSelection {
    pub schema_version: i64,
    pub subject: String,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C11ReturnRandomGraveyardCardsSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub selection: C11ReturnRandomGraveyardCardsSpecSelection,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecRuntimeHandlersItemPermission {
    pub schema_version: i64,
    pub scope: String,
    pub timing: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecRuntimeHandlersItem {
    pub event: String,
    pub handler_id: String,
    pub permission: C12KindStaticSpecRuntimeHandlersItemPermission,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecRuntimeProvenance {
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
    pub source_span: C12KindStaticSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<C12KindStaticSpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: C12KindStaticSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecStaticEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C12KindStaticSpecTrustClosure {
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
pub struct C12KindStaticSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<C12KindStaticSpecContinuousEffectsItem>,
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
    pub runtime: C12KindStaticSpecRuntime,
    pub semantic_key: String,
    pub source_span: C12KindStaticSpecSourceSpan,
    pub static_effects: Vec<C12KindStaticSpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: C12KindStaticSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C12KindStaticSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C13CopyStackItemSpec {
    pub announced_ability_copies: i64,
    pub op: String,
    pub stack: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C14SelfZoneMoveSpec {
    pub destination: String,
    pub fixed_source_sacrifice_version: i64,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C15ChooseCardsApnapSpecGreatestPowerSacrifice {
    pub metric: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C15ChooseCardsApnapSpecPredicate {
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
pub struct C15ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub greatest_power_sacrifice: C15ChooseCardsApnapSpecGreatestPowerSacrifice,
    pub op: String,
    pub players: String,
    pub predicate: C15ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ApplyIfPublicConditionSpecCondition {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ApplyIfPublicConditionSpecEffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ApplyIfPublicConditionSpecOtherwiseEffectsItem {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C16ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: C16ApplyIfPublicConditionSpecCondition,
    pub effects: Vec<C16ApplyIfPublicConditionSpecEffectsItem>,
    pub mechanic_ids: Vec<String>,
    pub op: String,
    pub otherwise_effects: Vec<C16ApplyIfPublicConditionSpecOtherwiseEffectsItem>,
    pub otherwise_mechanic_ids: Vec<String>,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C17AmassSpec {
    pub amount: i64,
    pub op: String,
    pub subtype: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntimeHandlersItemCondition {
    pub combat: Option<Value>,
    pub source_controller_relation: String,
    pub source_types_all: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<String>,
    pub target_types_all: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntimeHandlersItemModification {
    pub amount: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntimeHandlersItem {
    pub condition: C18KindStaticSpecRuntimeHandlersItemCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: C18KindStaticSpecRuntimeHandlersItemModification,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntimeProvenance {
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
    pub source_span: C18KindStaticSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<C18KindStaticSpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: C18KindStaticSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecStaticEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C18KindStaticSpecTrustClosure {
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
pub struct C18KindStaticSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<C18KindStaticSpecContinuousEffectsItem>,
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
    pub runtime: C18KindStaticSpecRuntime,
    pub semantic_key: String,
    pub source_span: C18KindStaticSpecSourceSpan,
    pub static_effects: Vec<C18KindStaticSpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: C18KindStaticSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C18KindStaticSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C19ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C20SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C20SearchSpecSelector {
    pub subtypes_any: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C20SearchSpec {
    pub count: C20SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: C20SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C21CreateTokenBatchSpecCopyBatch {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C21CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: C21CreateTokenBatchSpecCopyBatch,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22CreateTokenBatchSpecCopyBatch {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C22CreateTokenBatchSpec {
    pub controller: String,
    pub copy_batch: C22CreateTokenBatchSpecCopyBatch,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C23SearchSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C23SearchSpecSelector {
    pub subtypes_any: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C23SearchSpec {
    pub count: C23SearchSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub selector: C23SearchSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery {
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
pub struct C24ModifyStatsUntilEndOfTurnSpecPowerQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: C24ModifyStatsUntilEndOfTurnSpecPowerQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24ModifyStatsUntilEndOfTurnSpecPower {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C24ModifyStatsUntilEndOfTurnSpecPowerQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24ModifyStatsUntilEndOfTurnSpecToughnessQuantityQuery {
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
pub struct C24ModifyStatsUntilEndOfTurnSpecToughnessQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: C24ModifyStatsUntilEndOfTurnSpecToughnessQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24ModifyStatsUntilEndOfTurnSpecToughness {
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C24ModifyStatsUntilEndOfTurnSpecToughnessQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C24ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: C24ModifyStatsUntilEndOfTurnSpecPower,
    pub toughness: C24ModifyStatsUntilEndOfTurnSpecToughness,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C25TapSpecCard {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C25TapSpec {
    pub card: C25TapSpecCard,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecCostsMana {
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
pub struct C26KindActivatedSpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: C26KindActivatedSpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeHandlersItemAbilityManaCost {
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
pub struct C26KindActivatedSpecRuntimeHandlersItemAbilityModesItemBundle {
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
pub struct C26KindActivatedSpecRuntimeHandlersItemAbilityModesItem {
    pub bundle: C26KindActivatedSpecRuntimeHandlersItemAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeHandlersItemAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: C26KindActivatedSpecRuntimeHandlersItemAbilityManaCost,
    pub modes: Vec<C26KindActivatedSpecRuntimeHandlersItemAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeHandlersItem {
    pub ability: C26KindActivatedSpecRuntimeHandlersItemAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeHandlersItem2 {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntimeProvenance {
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
    pub source_span: C26KindActivatedSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: C26KindActivatedSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C26KindActivatedSpecTrustClosure {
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
pub struct C26KindActivatedSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: C26KindActivatedSpecCosts,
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
    pub runtime: C26KindActivatedSpecRuntime,
    pub semantic_key: String,
    pub source_span: C26KindActivatedSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: C26KindActivatedSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C26KindActivatedSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C27DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C28PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub source: String,
    pub subjects: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C29CreateTokenSpecCharacteristics {
    pub colors: Vec<Value>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C29CreateTokenSpec {
    pub characteristics: C29CreateTokenSpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C30DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C31GrantDeclarationRestrictionUntilEndOfTurnSpecSetQuery {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_controllers: Vec<Value>,
    pub excluded_subtypes: Vec<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub keywords_none: Vec<String>,
    pub known_to_actor: Option<Value>,
    pub minimum_color_count: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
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
pub struct C31GrantDeclarationRestrictionUntilEndOfTurnSpecSet {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: C31GrantDeclarationRestrictionUntilEndOfTurnSpecSetQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C31GrantDeclarationRestrictionUntilEndOfTurnSpec {
    pub op: String,
    pub restriction: String,
    pub set: C31GrantDeclarationRestrictionUntilEndOfTurnSpecSet,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C32PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C33ChooseCardsApnapSpecPredicate {
    pub colorless: Option<Value>,
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_subtypes: Vec<String>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub state_predicate: Option<Value>,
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
pub struct C33ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: C33ChooseCardsApnapSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecRuntimeHandlersItem {
    pub event: String,
    pub event_controller: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecRuntimeProvenance {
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
    pub source_span: C34KindStaticSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<C34KindStaticSpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: C34KindStaticSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecStaticEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C34KindStaticSpecTrustClosure {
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
pub struct C34KindStaticSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<C34KindStaticSpecContinuousEffectsItem>,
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
    pub runtime: C34KindStaticSpecRuntime,
    pub semantic_key: String,
    pub source_span: C34KindStaticSpecSourceSpan,
    pub static_effects: Vec<C34KindStaticSpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: C34KindStaticSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C34KindStaticSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C35ExilePermanentSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C36P2B737MomirVigGreenSpec {
    pub op: String,
    pub p2_b7_37_version: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpecCost {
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
pub struct C37OfferOptionalManaPaymentSpecPaymentRequirements {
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
pub struct C37OfferOptionalManaPaymentSpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: C37OfferOptionalManaPaymentSpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpecReflexiveProgramEffectsItem2 {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpecReflexiveProgram {
    pub effects: Vec<Value>,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub schema_version: i64,
    pub target_schema: C37OfferOptionalManaPaymentSpecReflexiveProgramTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C37OfferOptionalManaPaymentSpec {
    pub cost: C37OfferOptionalManaPaymentSpecCost,
    pub op: String,
    pub payment: C37OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub reflexive_program: C37OfferOptionalManaPaymentSpecReflexiveProgram,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C38VariableLibrarySelectionSpecLookCountQuantityQuery {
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
pub struct C38VariableLibrarySelectionSpecLookCountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub mana_colors: Vec<Value>,
    pub multiplier: i64,
    pub offset: i64,
    pub query: C38VariableLibrarySelectionSpecLookCountQuantityQuery,
    pub reduction: String,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C38VariableLibrarySelectionSpecLookCount {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C38VariableLibrarySelectionSpecLookCountQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C38VariableLibrarySelectionSpec {
    pub look_count: C38VariableLibrarySelectionSpecLookCount,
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
pub struct C39LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C40DamageFixedSetSpec {
    pub amount: i64,
    pub announced_allocation: bool,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C41DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecCostsMana {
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
pub struct C42KindActivatedSpecCosts {
    pub choices: Vec<Value>,
    pub complex_symbols: Vec<Value>,
    pub discard_source: bool,
    pub energy_payment: i64,
    pub exile_source: bool,
    pub life_payment: i64,
    pub loyalty_delta: Option<Value>,
    pub mana: C42KindActivatedSpecCostsMana,
    pub sacrifice_source: bool,
    pub source_counter_removal_cost: Option<Value>,
    pub tap_source: bool,
    pub text: String,
    pub uncompiled_costs: Vec<Value>,
    pub untap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeHandlersItemAbilityManaCost {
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
pub struct C42KindActivatedSpecRuntimeHandlersItemAbilityModesItemBundle {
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
pub struct C42KindActivatedSpecRuntimeHandlersItemAbilityModesItem {
    pub bundle: C42KindActivatedSpecRuntimeHandlersItemAbilityModesItemBundle,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeHandlersItemAbility {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: C42KindActivatedSpecRuntimeHandlersItemAbilityManaCost,
    pub modes: Vec<C42KindActivatedSpecRuntimeHandlersItemAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeHandlersItem {
    pub ability: C42KindActivatedSpecRuntimeHandlersItemAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeHandlersItem2 {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntimeProvenance {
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
    pub source_span: C42KindActivatedSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<Value>,
    pub notes: String,
    pub provenance: C42KindActivatedSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C42KindActivatedSpecTrustClosure {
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
pub struct C42KindActivatedSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<Value>,
    pub copy_behavior: Vec<Value>,
    pub costs: C42KindActivatedSpecCosts,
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
    pub runtime: C42KindActivatedSpecRuntime,
    pub semantic_key: String,
    pub source_span: C42KindActivatedSpecSourceSpan,
    pub static_effects: Vec<Value>,
    pub targets: Option<Value>,
    pub timing_permissions: C42KindActivatedSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C42KindActivatedSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecContinuousEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecRuntimeHandlersItemPredicate {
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
pub struct C43KindStaticSpecRuntimeHandlersItem {
    pub ability_scope: String,
    pub controller_relation: String,
    pub event: String,
    pub handler_id: String,
    pub predicate: C43KindStaticSpecRuntimeHandlersItemPredicate,
    pub prevents_untap: bool,
    pub schema_version: i64,
    pub subject_relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecRuntimeProvenanceSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecRuntimeProvenance {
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
    pub source_span: C43KindStaticSpecRuntimeProvenanceSourceSpan,
    pub template_id: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecRuntime {
    pub coverage: Vec<String>,
    pub destination: Option<Value>,
    pub event_condition: Option<Value>,
    pub handlers: Vec<C43KindStaticSpecRuntimeHandlersItem>,
    pub notes: String,
    pub provenance: C43KindStaticSpecRuntimeProvenance,
    pub requires_arbiter: bool,
    pub semantic_schema_version: i64,
    pub tests: Vec<String>,
    pub trust_level: String,
    pub version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecStaticEffectsItem {
    pub effect_nodes: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecTimingPermissions {
    pub event: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C43KindStaticSpecTrustClosure {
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
pub struct C43KindStaticSpec {
    pub ability_id: String,
    pub active_zones: Vec<String>,
    pub capability_dependencies: Vec<String>,
    pub choices: Vec<Value>,
    pub continuous_effects: Vec<C43KindStaticSpecContinuousEffectsItem>,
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
    pub runtime: C43KindStaticSpecRuntime,
    pub semantic_key: String,
    pub source_span: C43KindStaticSpecSourceSpan,
    pub static_effects: Vec<C43KindStaticSpecStaticEffectsItem>,
    pub targets: Option<Value>,
    pub timing_permissions: C43KindStaticSpecTimingPermissions,
    pub triggers: Vec<Value>,
    pub trust_closure: C43KindStaticSpecTrustClosure,
    pub zone_permissions: Vec<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C44P2B310HatcherySliverReplicateSpec {
    pub mana_cost: String,
    pub op: String,
    pub p2_b3_10_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45VariableLibrarySelectionSpecLookCountQuantityQuery {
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
pub struct C45VariableLibrarySelectionSpecLookCountQuantity {
    pub counter_name: Option<Value>,
    pub exclude_attached_object: bool,
    pub exclude_source: bool,
    pub query: C45VariableLibrarySelectionSpecLookCountQuantityQuery,
    pub schema_version: i64,
    pub scope: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45VariableLibrarySelectionSpecLookCount {
    pub binding_id: String,
    pub coefficient: i64,
    pub kind: String,
    pub quantity: C45VariableLibrarySelectionSpecLookCountQuantity,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct C45VariableLibrarySelectionSpec {
    pub look_count: C45VariableLibrarySelectionSpecLookCount,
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

// ---------------------------------------------------------------------------
// Strict Spec Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_c01_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C01ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn (61295adf-9a58-479a-b6e5-403aa0876c22)".to_string())
    })?;
    if !has_exact_keys(obj, K01_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for apply_source_characteristics_until_end_of_turn (61295adf-9a58-479a-b6e5-403aa0876c22)".to_string()));
    }
    let parsed: C01ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_source_characteristics_until_end_of_turn (61295adf-9a58-479a-b6e5-403aa0876c22): {err}")))?;
    if parsed.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'apply_source_characteristics_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c02_life_loss_then_gain_actual_spec(schema_version: u16, node: &Value) -> LoweringResult<C02LifeLossThenGainActualSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for life_loss_then_gain_actual (6130f22d-7901-4f9f-b777-27bb0dacc063)".to_string())
    })?;
    if !has_exact_keys(obj, K02_LIFE_LOSS_THEN_GAIN_ACTUAL_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for life_loss_then_gain_actual (6130f22d-7901-4f9f-b777-27bb0dacc063)".to_string()));
    }
    let parsed: C02LifeLossThenGainActualSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("life_loss_then_gain_actual (6130f22d-7901-4f9f-b777-27bb0dacc063): {err}")))?;
    if parsed.op != "life_loss_then_gain_actual" {
        return Err(LoweringError::native(format!("expected op 'life_loss_then_gain_actual', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c03_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C03ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn (6136f019-da8f-471e-9ac5-41e535aa8a21)".to_string())
    })?;
    if !has_exact_keys(obj, K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for apply_source_characteristics_until_end_of_turn (6136f019-da8f-471e-9ac5-41e535aa8a21)".to_string()));
    }
    let parsed: C03ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_source_characteristics_until_end_of_turn (6136f019-da8f-471e-9ac5-41e535aa8a21): {err}")))?;
    if parsed.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'apply_source_characteristics_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c04_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<C04DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw (613a41b8-0b4f-4995-bf1e-ca41f96e6438)".to_string())
    })?;
    if !has_exact_keys(obj, K04_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for draw (613a41b8-0b4f-4995-bf1e-ca41f96e6438)".to_string()));
    }
    let parsed: C04DrawSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw (613a41b8-0b4f-4995-bf1e-ca41f96e6438): {err}")))?;
    if parsed.op != "draw" {
        return Err(LoweringError::native(format!("expected op 'draw', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c05_add_types_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C05AddTypesUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for add_types_until_end_of_turn (613a8774-165e-4cf6-ad43-124f9ffc9980)".to_string())
    })?;
    if !has_exact_keys(obj, K05_ADD_TYPES_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for add_types_until_end_of_turn (613a8774-165e-4cf6-ad43-124f9ffc9980)".to_string()));
    }
    let parsed: C05AddTypesUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("add_types_until_end_of_turn (613a8774-165e-4cf6-ad43-124f9ffc9980): {err}")))?;
    if parsed.op != "add_types_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'add_types_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c06_destroy_all_spec(schema_version: u16, node: &Value) -> LoweringResult<C06DestroyAllSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy_all (613d1a33-9fe5-48db-8277-955a055a787e)".to_string())
    })?;
    if !has_exact_keys(obj, K06_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for destroy_all (613d1a33-9fe5-48db-8277-955a055a787e)".to_string()));
    }
    let parsed: C06DestroyAllSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("destroy_all (613d1a33-9fe5-48db-8277-955a055a787e): {err}")))?;
    if parsed.op != "destroy_all" {
        return Err(LoweringError::native(format!("expected op 'destroy_all', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c07_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<C07ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap (613fa223-856e-49c4-8952-224895e00b5e)".to_string())
    })?;
    if !has_exact_keys(obj, K07_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for choose_cards_apnap (613fa223-856e-49c4-8952-224895e00b5e)".to_string()));
    }
    let parsed: C07ChooseCardsApnapSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_cards_apnap (613fa223-856e-49c4-8952-224895e00b5e): {err}")))?;
    if parsed.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("expected op 'choose_cards_apnap', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c08_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<C08DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_fixed_set (6143073f-4110-4a37-bc0c-89fbda2fc839)".to_string())
    })?;
    if !has_exact_keys(obj, K08_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for damage_fixed_set (6143073f-4110-4a37-bc0c-89fbda2fc839)".to_string()));
    }
    let parsed: C08DamageFixedSetSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage_fixed_set (6143073f-4110-4a37-bc0c-89fbda2fc839): {err}")))?;
    if parsed.op != "damage_fixed_set" {
        return Err(LoweringError::native(format!("expected op 'damage_fixed_set', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c09_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<C09ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_option (61473d8e-45f1-4753-918d-04918a466031)".to_string())
    })?;
    if !has_exact_keys(obj, K09_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for choose_option (61473d8e-45f1-4753-918d-04918a466031)".to_string()));
    }
    let parsed: C09ChooseOptionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_option (61473d8e-45f1-4753-918d-04918a466031): {err}")))?;
    if parsed.op != "choose_option" {
        return Err(LoweringError::native(format!("expected op 'choose_option', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c10_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<C10CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token (6148fcf5-466a-43aa-a0f3-d3d9fae4d883)".to_string())
    })?;
    if !has_exact_keys(obj, K10_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for create_token (6148fcf5-466a-43aa-a0f3-d3d9fae4d883)".to_string()));
    }
    let parsed: C10CreateTokenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token (6148fcf5-466a-43aa-a0f3-d3d9fae4d883): {err}")))?;
    if parsed.op != "create_token" {
        return Err(LoweringError::native(format!("expected op 'create_token', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c11_return_random_graveyard_cards_spec(schema_version: u16, node: &Value) -> LoweringResult<C11ReturnRandomGraveyardCardsSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return_random_graveyard_cards (614f748b-5d31-440d-a7c0-3ba12dc63c24)".to_string())
    })?;
    if !has_exact_keys(obj, K11_RETURN_RANDOM_GRAVEYARD_CARDS_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for return_random_graveyard_cards (614f748b-5d31-440d-a7c0-3ba12dc63c24)".to_string()));
    }
    let parsed: C11ReturnRandomGraveyardCardsSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("return_random_graveyard_cards (614f748b-5d31-440d-a7c0-3ba12dc63c24): {err}")))?;
    if parsed.op != "return_random_graveyard_cards" {
        return Err(LoweringError::native(format!("expected op 'return_random_graveyard_cards', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c12_kind_static_spec(schema_version: u16, node: &Value) -> LoweringResult<C12KindStaticSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_static (614feadd-b74f-4d9c-a0a3-3a63724956af)".to_string())
    })?;
    if !has_exact_keys(obj, K12_KIND_STATIC_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_static (614feadd-b74f-4d9c-a0a3-3a63724956af)".to_string()));
    }
    let parsed: C12KindStaticSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_static (614feadd-b74f-4d9c-a0a3-3a63724956af): {err}")))?;
    if parsed.kind != "static" {
        return Err(LoweringError::native(format!("expected kind 'static', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c13_copy_stack_item_spec(schema_version: u16, node: &Value) -> LoweringResult<C13CopyStackItemSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for copy_stack_item (61586052-7d69-489c-84c4-0359228d131b)".to_string())
    })?;
    if !has_exact_keys(obj, K13_COPY_STACK_ITEM_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for copy_stack_item (61586052-7d69-489c-84c4-0359228d131b)".to_string()));
    }
    let parsed: C13CopyStackItemSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("copy_stack_item (61586052-7d69-489c-84c4-0359228d131b): {err}")))?;
    if parsed.op != "copy_stack_item" {
        return Err(LoweringError::native(format!("expected op 'copy_stack_item', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c14_self_zone_move_spec(schema_version: u16, node: &Value) -> LoweringResult<C14SelfZoneMoveSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for self_zone_move (6158ab85-a929-472c-9618-8e76d2d4b228)".to_string())
    })?;
    if !has_exact_keys(obj, K14_SELF_ZONE_MOVE_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for self_zone_move (6158ab85-a929-472c-9618-8e76d2d4b228)".to_string()));
    }
    let parsed: C14SelfZoneMoveSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("self_zone_move (6158ab85-a929-472c-9618-8e76d2d4b228): {err}")))?;
    if parsed.op != "self_zone_move" {
        return Err(LoweringError::native(format!("expected op 'self_zone_move', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c15_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<C15ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap (615927c2-3fb0-4e64-a1a7-55fb56de1423)".to_string())
    })?;
    if !has_exact_keys(obj, K15_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for choose_cards_apnap (615927c2-3fb0-4e64-a1a7-55fb56de1423)".to_string()));
    }
    let parsed: C15ChooseCardsApnapSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_cards_apnap (615927c2-3fb0-4e64-a1a7-55fb56de1423): {err}")))?;
    if parsed.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("expected op 'choose_cards_apnap', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c16_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<C16ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_if_public_condition (616c7f45-5295-4b8c-a828-ff3a5ba4d917)".to_string())
    })?;
    if !has_exact_keys(obj, K16_APPLY_IF_PUBLIC_CONDITION_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for apply_if_public_condition (616c7f45-5295-4b8c-a828-ff3a5ba4d917)".to_string()));
    }
    let parsed: C16ApplyIfPublicConditionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("apply_if_public_condition (616c7f45-5295-4b8c-a828-ff3a5ba4d917): {err}")))?;
    if parsed.op != "apply_if_public_condition" {
        return Err(LoweringError::native(format!("expected op 'apply_if_public_condition', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c17_amass_spec(schema_version: u16, node: &Value) -> LoweringResult<C17AmassSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for amass (61897e1b-dea0-44c2-9e38-6e2627647e17)".to_string())
    })?;
    if !has_exact_keys(obj, K17_AMASS_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for amass (61897e1b-dea0-44c2-9e38-6e2627647e17)".to_string()));
    }
    let parsed: C17AmassSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("amass (61897e1b-dea0-44c2-9e38-6e2627647e17): {err}")))?;
    if parsed.op != "amass" {
        return Err(LoweringError::native(format!("expected op 'amass', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c18_kind_static_spec(schema_version: u16, node: &Value) -> LoweringResult<C18KindStaticSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_static (618f29e1-0ea0-4457-91a6-7210f7619c9a)".to_string())
    })?;
    if !has_exact_keys(obj, K18_KIND_STATIC_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_static (618f29e1-0ea0-4457-91a6-7210f7619c9a)".to_string()));
    }
    let parsed: C18KindStaticSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_static (618f29e1-0ea0-4457-91a6-7210f7619c9a): {err}")))?;
    if parsed.kind != "static" {
        return Err(LoweringError::native(format!("expected kind 'static', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c19_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C19ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_stats_until_end_of_turn (61978202-538b-4f92-acfc-e95f4a6ce466)".to_string())
    })?;
    if !has_exact_keys(obj, K19_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for modify_stats_until_end_of_turn (61978202-538b-4f92-acfc-e95f4a6ce466)".to_string()));
    }
    let parsed: C19ModifyStatsUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_stats_until_end_of_turn (61978202-538b-4f92-acfc-e95f4a6ce466): {err}")))?;
    if parsed.op != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'modify_stats_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c20_search_spec(schema_version: u16, node: &Value) -> LoweringResult<C20SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for search (619c7d51-51d1-4467-a58b-4f275ff9df0f)".to_string())
    })?;
    if !has_exact_keys(obj, K20_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for search (619c7d51-51d1-4467-a58b-4f275ff9df0f)".to_string()));
    }
    let parsed: C20SearchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("search (619c7d51-51d1-4467-a58b-4f275ff9df0f): {err}")))?;
    if parsed.op != "search" {
        return Err(LoweringError::native(format!("expected op 'search', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c21_create_token_batch_spec(schema_version: u16, node: &Value) -> LoweringResult<C21CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_batch (619e0686-e88c-4238-8364-75395e733533)".to_string())
    })?;
    if !has_exact_keys(obj, K21_CREATE_TOKEN_BATCH_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for create_token_batch (619e0686-e88c-4238-8364-75395e733533)".to_string()));
    }
    let parsed: C21CreateTokenBatchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token_batch (619e0686-e88c-4238-8364-75395e733533): {err}")))?;
    if parsed.op != "create_token_batch" {
        return Err(LoweringError::native(format!("expected op 'create_token_batch', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c22_create_token_batch_spec(schema_version: u16, node: &Value) -> LoweringResult<C22CreateTokenBatchSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token_batch (61a6341e-0d36-44b6-8026-9c87c8ef61cb)".to_string())
    })?;
    if !has_exact_keys(obj, K22_CREATE_TOKEN_BATCH_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for create_token_batch (61a6341e-0d36-44b6-8026-9c87c8ef61cb)".to_string()));
    }
    let parsed: C22CreateTokenBatchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token_batch (61a6341e-0d36-44b6-8026-9c87c8ef61cb): {err}")))?;
    if parsed.op != "create_token_batch" {
        return Err(LoweringError::native(format!("expected op 'create_token_batch', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c23_search_spec(schema_version: u16, node: &Value) -> LoweringResult<C23SearchSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for search (61ade140-5b11-4882-82e5-a075fc80b260)".to_string())
    })?;
    if !has_exact_keys(obj, K23_SEARCH_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for search (61ade140-5b11-4882-82e5-a075fc80b260)".to_string()));
    }
    let parsed: C23SearchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("search (61ade140-5b11-4882-82e5-a075fc80b260): {err}")))?;
    if parsed.op != "search" {
        return Err(LoweringError::native(format!("expected op 'search', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c24_modify_stats_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C24ModifyStatsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_stats_until_end_of_turn (61b29c75-00d0-4ddb-9e27-cfd47302830e)".to_string())
    })?;
    if !has_exact_keys(obj, K24_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for modify_stats_until_end_of_turn (61b29c75-00d0-4ddb-9e27-cfd47302830e)".to_string()));
    }
    let parsed: C24ModifyStatsUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("modify_stats_until_end_of_turn (61b29c75-00d0-4ddb-9e27-cfd47302830e): {err}")))?;
    if parsed.op != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'modify_stats_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c25_tap_spec(schema_version: u16, node: &Value) -> LoweringResult<C25TapSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for tap (61b3ad9d-485f-4479-b18f-506847af43f2)".to_string())
    })?;
    if !has_exact_keys(obj, K25_TAP_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for tap (61b3ad9d-485f-4479-b18f-506847af43f2)".to_string()));
    }
    let parsed: C25TapSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("tap (61b3ad9d-485f-4479-b18f-506847af43f2): {err}")))?;
    if parsed.op != "tap" {
        return Err(LoweringError::native(format!("expected op 'tap', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c26_kind_activated_spec(schema_version: u16, node: &Value) -> LoweringResult<C26KindActivatedSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_activated (61b85077-64aa-4bcc-890d-2d88da9543c0)".to_string())
    })?;
    if !has_exact_keys(obj, K26_KIND_ACTIVATED_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_activated (61b85077-64aa-4bcc-890d-2d88da9543c0)".to_string()));
    }
    let parsed: C26KindActivatedSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_activated (61b85077-64aa-4bcc-890d-2d88da9543c0): {err}")))?;
    if parsed.kind != "activated" {
        return Err(LoweringError::native(format!("expected kind 'activated', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c27_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<C27DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw (61bbf710-4eb4-4e11-be6e-700a0c6a41ee)".to_string())
    })?;
    if !has_exact_keys(obj, K27_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for draw (61bbf710-4eb4-4e11-be6e-700a0c6a41ee)".to_string()));
    }
    let parsed: C27DrawSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw (61bbf710-4eb4-4e11-be6e-700a0c6a41ee): {err}")))?;
    if parsed.op != "draw" {
        return Err(LoweringError::native(format!("expected op 'draw', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c28_place_player_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<C28PlacePlayerCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_player_counters (61c89b11-65c9-4fda-bbcd-d84de25df801)".to_string())
    })?;
    if !has_exact_keys(obj, K28_PLACE_PLAYER_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for place_player_counters (61c89b11-65c9-4fda-bbcd-d84de25df801)".to_string()));
    }
    let parsed: C28PlacePlayerCountersSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("place_player_counters (61c89b11-65c9-4fda-bbcd-d84de25df801): {err}")))?;
    if parsed.op != "place_player_counters" {
        return Err(LoweringError::native(format!("expected op 'place_player_counters', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c29_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<C29CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token (61cceb14-9568-4a5e-9b56-07afa6407df2)".to_string())
    })?;
    if !has_exact_keys(obj, K29_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for create_token (61cceb14-9568-4a5e-9b56-07afa6407df2)".to_string()));
    }
    let parsed: C29CreateTokenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("create_token (61cceb14-9568-4a5e-9b56-07afa6407df2): {err}")))?;
    if parsed.op != "create_token" {
        return Err(LoweringError::native(format!("expected op 'create_token', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c30_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<C30DrawSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw (61d2f269-8674-4429-a07c-59972afd9ede)".to_string())
    })?;
    if !has_exact_keys(obj, K30_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for draw (61d2f269-8674-4429-a07c-59972afd9ede)".to_string()));
    }
    let parsed: C30DrawSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("draw (61d2f269-8674-4429-a07c-59972afd9ede): {err}")))?;
    if parsed.op != "draw" {
        return Err(LoweringError::native(format!("expected op 'draw', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c31_grant_declaration_restriction_until_end_of_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<C31GrantDeclarationRestrictionUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_declaration_restriction_until_end_of_turn (61ec78da-979c-45cf-8be6-12aa24dc833a)".to_string())
    })?;
    if !has_exact_keys(obj, K31_GRANT_DECLARATION_RESTRICTION_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for grant_declaration_restriction_until_end_of_turn (61ec78da-979c-45cf-8be6-12aa24dc833a)".to_string()));
    }
    let parsed: C31GrantDeclarationRestrictionUntilEndOfTurnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("grant_declaration_restriction_until_end_of_turn (61ec78da-979c-45cf-8be6-12aa24dc833a): {err}")))?;
    if parsed.op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(format!("expected op 'grant_declaration_restriction_until_end_of_turn', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c32_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<C32PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters (61f09fcc-11cd-4999-a43a-54488b19861d)".to_string())
    })?;
    if !has_exact_keys(obj, K32_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for place_counters (61f09fcc-11cd-4999-a43a-54488b19861d)".to_string()));
    }
    let parsed: C32PlaceCountersSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("place_counters (61f09fcc-11cd-4999-a43a-54488b19861d): {err}")))?;
    if parsed.op != "place_counters" {
        return Err(LoweringError::native(format!("expected op 'place_counters', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c33_choose_cards_apnap_spec(schema_version: u16, node: &Value) -> LoweringResult<C33ChooseCardsApnapSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_cards_apnap (61f68cf6-e083-4264-89b4-cc17749b2a8b)".to_string())
    })?;
    if !has_exact_keys(obj, K33_CHOOSE_CARDS_APNAP_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for choose_cards_apnap (61f68cf6-e083-4264-89b4-cc17749b2a8b)".to_string()));
    }
    let parsed: C33ChooseCardsApnapSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("choose_cards_apnap (61f68cf6-e083-4264-89b4-cc17749b2a8b): {err}")))?;
    if parsed.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("expected op 'choose_cards_apnap', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c34_kind_static_spec(schema_version: u16, node: &Value) -> LoweringResult<C34KindStaticSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_static (61fbaaf2-4286-4e9a-b9cb-aa31262b596a)".to_string())
    })?;
    if !has_exact_keys(obj, K34_KIND_STATIC_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_static (61fbaaf2-4286-4e9a-b9cb-aa31262b596a)".to_string()));
    }
    let parsed: C34KindStaticSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_static (61fbaaf2-4286-4e9a-b9cb-aa31262b596a): {err}")))?;
    if parsed.kind != "static" {
        return Err(LoweringError::native(format!("expected kind 'static', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c35_exile_permanent_spec(schema_version: u16, node: &Value) -> LoweringResult<C35ExilePermanentSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_permanent (62009b63-ca6c-4fb0-8c9a-eccdec51cb18)".to_string())
    })?;
    if !has_exact_keys(obj, K35_EXILE_PERMANENT_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for exile_permanent (62009b63-ca6c-4fb0-8c9a-eccdec51cb18)".to_string()));
    }
    let parsed: C35ExilePermanentSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("exile_permanent (62009b63-ca6c-4fb0-8c9a-eccdec51cb18): {err}")))?;
    if parsed.op != "exile_permanent" {
        return Err(LoweringError::native(format!("expected op 'exile_permanent', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c36_p2_b7_37_momir_vig_green_spec(schema_version: u16, node: &Value) -> LoweringResult<C36P2B737MomirVigGreenSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2_b7_37_momir_vig_green (6202d1cf-5359-4783-846d-7f35460e42b4)".to_string())
    })?;
    if !has_exact_keys(obj, K36_P2_B7_37_MOMIR_VIG_GREEN_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for p2_b7_37_momir_vig_green (6202d1cf-5359-4783-846d-7f35460e42b4)".to_string()));
    }
    let parsed: C36P2B737MomirVigGreenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("p2_b7_37_momir_vig_green (6202d1cf-5359-4783-846d-7f35460e42b4): {err}")))?;
    if parsed.op != "p2_b7_37_momir_vig_green" {
        return Err(LoweringError::native(format!("expected op 'p2_b7_37_momir_vig_green', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c37_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<C37OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_mana_payment (620a2037-8bf5-48e0-af94-f4f7d3650c60)".to_string())
    })?;
    if !has_exact_keys(obj, K37_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for offer_optional_mana_payment (620a2037-8bf5-48e0-af94-f4f7d3650c60)".to_string()));
    }
    let parsed: C37OfferOptionalManaPaymentSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("offer_optional_mana_payment (620a2037-8bf5-48e0-af94-f4f7d3650c60): {err}")))?;
    if parsed.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!("expected op 'offer_optional_mana_payment', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c38_variable_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<C38VariableLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for variable_library_selection (620f3851-493d-496e-880a-4a9dee074e79)".to_string())
    })?;
    if !has_exact_keys(obj, K38_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for variable_library_selection (620f3851-493d-496e-880a-4a9dee074e79)".to_string()));
    }
    let parsed: C38VariableLibrarySelectionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("variable_library_selection (620f3851-493d-496e-880a-4a9dee074e79): {err}")))?;
    if parsed.op != "variable_library_selection" {
        return Err(LoweringError::native(format!("expected op 'variable_library_selection', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c39_life_spec(schema_version: u16, node: &Value) -> LoweringResult<C39LifeSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for life (620ff5f2-7d3f-467f-943d-3b62c2135023)".to_string())
    })?;
    if !has_exact_keys(obj, K39_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for life (620ff5f2-7d3f-467f-943d-3b62c2135023)".to_string()));
    }
    let parsed: C39LifeSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("life (620ff5f2-7d3f-467f-943d-3b62c2135023): {err}")))?;
    if parsed.op != "life" {
        return Err(LoweringError::native(format!("expected op 'life', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c40_damage_fixed_set_spec(schema_version: u16, node: &Value) -> LoweringResult<C40DamageFixedSetSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_fixed_set (62110234-690b-4498-8076-26ba910f9f92)".to_string())
    })?;
    if !has_exact_keys(obj, K40_DAMAGE_FIXED_SET_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for damage_fixed_set (62110234-690b-4498-8076-26ba910f9f92)".to_string()));
    }
    let parsed: C40DamageFixedSetSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage_fixed_set (62110234-690b-4498-8076-26ba910f9f92): {err}")))?;
    if parsed.op != "damage_fixed_set" {
        return Err(LoweringError::native(format!("expected op 'damage_fixed_set', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c41_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<C41DamageSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage (621476a4-44bf-4f55-adb1-880cdd213f38)".to_string())
    })?;
    if !has_exact_keys(obj, K41_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for damage (621476a4-44bf-4f55-adb1-880cdd213f38)".to_string()));
    }
    let parsed: C41DamageSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("damage (621476a4-44bf-4f55-adb1-880cdd213f38): {err}")))?;
    if parsed.op != "damage" {
        return Err(LoweringError::native(format!("expected op 'damage', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c42_kind_activated_spec(schema_version: u16, node: &Value) -> LoweringResult<C42KindActivatedSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_activated (6223b1c0-bfe0-490c-b2d4-28537b05f571)".to_string())
    })?;
    if !has_exact_keys(obj, K42_KIND_ACTIVATED_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_activated (6223b1c0-bfe0-490c-b2d4-28537b05f571)".to_string()));
    }
    let parsed: C42KindActivatedSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_activated (6223b1c0-bfe0-490c-b2d4-28537b05f571): {err}")))?;
    if parsed.kind != "activated" {
        return Err(LoweringError::native(format!("expected kind 'activated', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c43_kind_static_spec(schema_version: u16, node: &Value) -> LoweringResult<C43KindStaticSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for kind_static (6225a704-430a-4f56-ad87-0e8d87f285f5)".to_string())
    })?;
    if !has_exact_keys(obj, K43_KIND_STATIC_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for kind_static (6225a704-430a-4f56-ad87-0e8d87f285f5)".to_string()));
    }
    let parsed: C43KindStaticSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("kind_static (6225a704-430a-4f56-ad87-0e8d87f285f5): {err}")))?;
    if parsed.kind != "static" {
        return Err(LoweringError::native(format!("expected kind 'static', got '{}'", parsed.kind)));
    }
    Ok(parsed)
}

pub fn parse_c44_p2_b3_10_hatchery_sliver_replicate_spec(schema_version: u16, node: &Value) -> LoweringResult<C44P2B310HatcherySliverReplicateSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2_b3_10_hatchery_sliver_replicate (6227fb65-d7ef-4bc6-a076-9aa10941632c)".to_string())
    })?;
    if !has_exact_keys(obj, K44_P2_B3_10_HATCHERY_SLIVER_REPLICATE_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for p2_b3_10_hatchery_sliver_replicate (6227fb65-d7ef-4bc6-a076-9aa10941632c)".to_string()));
    }
    let parsed: C44P2B310HatcherySliverReplicateSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("p2_b3_10_hatchery_sliver_replicate (6227fb65-d7ef-4bc6-a076-9aa10941632c): {err}")))?;
    if parsed.op != "p2_b3_10_hatchery_sliver_replicate" {
        return Err(LoweringError::native(format!("expected op 'p2_b3_10_hatchery_sliver_replicate', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

pub fn parse_c45_variable_library_selection_spec(schema_version: u16, node: &Value) -> LoweringResult<C45VariableLibrarySelectionSpec> {
    if schema_version < MIN_W8_BULK_2_9_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!("schema_version {schema_version} < {}", MIN_W8_BULK_2_9_10_SCHEMA_VERSION)));
    }
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for variable_library_selection (622a53bd-d894-422c-a606-7126041afa02)".to_string())
    })?;
    if !has_exact_keys(obj, K45_VARIABLE_LIBRARY_SELECTION_EXACT_KEYS) {
        return Err(LoweringError::native("unexpected keys for variable_library_selection (622a53bd-d894-422c-a606-7126041afa02)".to_string()));
    }
    let parsed: C45VariableLibrarySelectionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("variable_library_selection (622a53bd-d894-422c-a606-7126041afa02): {err}")))?;
    if parsed.op != "variable_library_selection" {
        return Err(LoweringError::native(format!("expected op 'variable_library_selection', got '{}'", parsed.op)));
    }
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_group_01_to_05() {
        let n01: Value = serde_json::from_str("{\"base_power\":null,\"base_toughness\":null,\"card\":\"$source.zone_object\",\"keywords\":[],\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":2,\"set_card_types\":null,\"set_colors\":null,\"set_subtypes\":null,\"toughness\":0}").expect("valid json");
        let s01 = parse_c01_apply_source_characteristics_until_end_of_turn_spec(6, &n01).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s01.op, "apply_source_characteristics_until_end_of_turn");
        let n02: Value = serde_json::from_str("{\"amount\":{\"coefficient\":2,\"kind\":\"cast_x_effect_amount\",\"schema_version\":2},\"op\":\"life_loss_then_gain_actual\",\"player\":\"$controller\",\"schema_version\":1}").expect("valid json");
        let s02 = parse_c02_life_loss_then_gain_actual_spec(6, &n02).expect("life_loss_then_gain_actual");
        assert_eq!(s02.op, "life_loss_then_gain_actual");
        let n03: Value = serde_json::from_str("{\"cards\":\"$targets\",\"keywords\":[\"Shroud\"],\"maximum_targets\":1,\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":0,\"schema_version\":6,\"toughness\":0,\"while_source_remains_tapped\":true}").expect("valid json");
        let s03 = parse_c03_apply_source_characteristics_until_end_of_turn_spec(6, &n03).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s03.op, "apply_source_characteristics_until_end_of_turn");
        let n04: Value = serde_json::from_str("{\"count\":{\"coefficient\":1,\"kind\":\"cast_x_effect_amount\",\"schema_version\":1},\"op\":\"draw\",\"player\":\"$target.0\",\"private\":true}").expect("valid json");
        let s04 = parse_c04_draw_spec(6, &n04).expect("draw");
        assert_eq!(s04.op, "draw");
        let n05: Value = serde_json::from_str("{\"card\":\"$source.zone_object\",\"op\":\"add_types_until_end_of_turn\",\"types\":[\"Artifact\",\"Creature\"]}").expect("valid json");
        let s05 = parse_c05_add_types_until_end_of_turn_spec(6, &n05).expect("add_types_until_end_of_turn");
        assert_eq!(s05.op, "add_types_until_end_of_turn");
    }

    #[test]
    fn parses_group_06_to_10() {
        let n06: Value = serde_json::from_str("{\"op\":\"destroy_all\",\"set\":{\"schema_version\":1,\"scope\":\"auras_on_land\",\"selection_kind\":\"attached_permanent_destruction\",\"target_ref\":\"$target.0\"},\"source\":\"$source\"}").expect("valid json");
        let s06 = parse_c06_destroy_all_spec(6, &n06).expect("destroy_all");
        assert_eq!(s06.op, "destroy_all");
        let n07: Value = serde_json::from_str("{\"actor\":\"$controller\",\"count\":1,\"hidden\":true,\"op\":\"choose_cards_apnap\",\"players\":[\"$context.target\"],\"predicate\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[],\"types_any\":[],\"zones\":[\"hand\"]},\"prompt\":\"Choose the required card(s) to discard.\",\"then\":\"discard\",\"zone\":\"hand\"}").expect("valid json");
        let s07 = parse_c07_choose_cards_apnap_spec(6, &n07).expect("choose_cards_apnap");
        assert_eq!(s07.op, "choose_cards_apnap");
        let n08: Value = serde_json::from_str("{\"amount\":{\"coefficient\":1,\"kind\":\"cast_x_effect_amount\",\"schema_version\":1},\"groups\":[{\"controller_relation\":\"any\",\"kind\":\"permanents\",\"query\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[\"flying\"],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"creature\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"target_controller\":null}],\"op\":\"damage_fixed_set\",\"source\":\"$source\"}").expect("valid json");
        let s08 = parse_c08_damage_fixed_set_spec(6, &n08).expect("damage_fixed_set");
        assert_eq!(s08.op, "damage_fixed_set");
        let n09: Value = serde_json::from_str("{\"op\":\"choose_option\",\"options\":[{\"id\":\"W\",\"label\":\"White\"},{\"id\":\"U\",\"label\":\"Blue\"},{\"id\":\"B\",\"label\":\"Black\"},{\"id\":\"R\",\"label\":\"Red\"},{\"id\":\"G\",\"label\":\"Green\"}],\"player\":\"$controller\",\"prompt\":\"Choose a color for the target.\",\"then_by_choice\":{\"B\":[{\"card\":\"$target.0\",\"color_mode\":\"set\",\"colors\":[\"B\"],\"duration\":\"zone_object\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":22}],\"G\":[{\"card\":\"$target.0\",\"color_mode\":\"set\",\"colors\":[\"G\"],\"duration\":\"zone_object\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":22}],\"R\":[{\"card\":\"$target.0\",\"color_mode\":\"set\",\"colors\":[\"R\"],\"duration\":\"zone_object\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":22}],\"U\":[{\"card\":\"$target.0\",\"color_mode\":\"set\",\"colors\":[\"U\"],\"duration\":\"zone_object\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":22}],\"W\":[{\"card\":\"$target.0\",\"color_mode\":\"set\",\"colors\":[\"W\"],\"duration\":\"zone_object\",\"op\":\"apply_source_characteristics_until_end_of_turn\",\"schema_version\":22}]}}").expect("valid json");
        let s09 = parse_c09_choose_option_spec(6, &n09).expect("choose_option");
        assert_eq!(s09.op, "choose_option");
        let n10: Value = serde_json::from_str("{\"characteristics\":{\"activated_ability_profile\":\"two_sac_draw_card_v1\",\"display_text\":\"{2}, Sacrifice this token: Draw a card.\",\"literal_token_name_version\":1,\"type_line\":\"Token Artifact \\u2014 Clue\"},\"controller\":\"$controller\",\"name\":\"Clue Token\",\"op\":\"create_token\",\"quantity\":1}").expect("valid json");
        let s10 = parse_c10_create_token_spec(6, &n10).expect("create_token");
        assert_eq!(s10.op, "create_token");
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"actor\":\"$controller\",\"count\":1,\"op\":\"return_random_graveyard_cards\",\"selection\":{\"schema_version\":1,\"subject\":\"creature card\",\"subtype\":\"zombie\"}}").expect("valid json");
        let s11 = parse_c11_return_random_graveyard_cards_spec(6, &n11).expect("return_random_graveyard_cards");
        assert_eq!(s11.op, "return_random_graveyard_cards");
        let n12: Value = serde_json::from_str("{\"ability_id\":\"static:front:n1:flash\",\"active_zones\":[\"playable\"],\"capability_dependencies\":[\"timing.cast.printed_flash\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Grim Wanderer \\u2014 Flash\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"flash\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"cast.permission\",\"handler_id\":\"ability.static.flash.v1\",\"permission\":{\"schema_version\":1,\"scope\":\"this_face\",\"timing\":\"instant\"},\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"3f482cdc2479391182b0500d35a9c8515fee5b9950cf3794f042f080383465ed\",\"source_oracle_hash\":\"da4bbdbd72392bbd3de283a42afbe770b78dc9d73b4710a494edd58422990703\",\"source_rulings_hash\":\"bad27a37d7d88e35760c105cc6030f0b1287eb30aaa6b295b205df8beebac4db\",\"source_span\":{\"end\":5,\"line\":1,\"start\":0},\"template_id\":\"printed-flash-cast-permission-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:printed-flash-cast-permission-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"614feadd-b74f-4d9c-a0a3-3a63724956af:static:front:n1:flash\",\"source_span\":{\"end\":5,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"cast.permission\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"64bdef5546e90feb08d0f70b4e55926f32a91e27efbd35e4c9a69945f208d69f\",\"profile\":\"commander_review\",\"reachable\":[\"timing.cast.printed_flash\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"timing.cast.printed_flash\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s12 = parse_c12_kind_static_spec(6, &n12).expect("kind_static");
        assert_eq!(s12.kind, "static");
        let n13: Value = serde_json::from_str("{\"announced_ability_copies\":1,\"op\":\"copy_stack_item\",\"stack\":\"$target.0\"}").expect("valid json");
        let s13 = parse_c13_copy_stack_item_spec(6, &n13).expect("copy_stack_item");
        assert_eq!(s13.op, "copy_stack_item");
        let n14: Value = serde_json::from_str("{\"destination\":\"graveyard\",\"fixed_source_sacrifice_version\":7,\"op\":\"self_zone_move\",\"origin\":\"battlefield\",\"source_form\":\"permanent\",\"tapped\":false}").expect("valid json");
        let s14 = parse_c14_self_zone_move_spec(6, &n14).expect("self_zone_move");
        assert_eq!(s14.op, "self_zone_move");
        let n15: Value = serde_json::from_str("{\"actor\":\"$controller\",\"count\":1,\"greatest_power_sacrifice\":{\"metric\":\"mana_value\",\"schema_version\":3},\"op\":\"choose_cards_apnap\",\"players\":\"opponents\",\"predicate\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[],\"types_any\":[\"creature\",\"planeswalker\"],\"zones\":[\"battlefield\"]},\"prompt\":\"Choose a creature or planeswalker you control with the greatest mana value to sacrifice.\",\"then\":\"sacrifice\",\"zone\":\"battlefield\"}").expect("valid json");
        let s15 = parse_c15_choose_cards_apnap_spec(6, &n15).expect("choose_cards_apnap");
        assert_eq!(s15.op, "choose_cards_apnap");
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"cast_fact\":\"$context.cast_origin\",\"condition\":{\"kind\":\"cast_from_graveyard\",\"schema_version\":1},\"effects\":[{\"amount\":10,\"card\":\"$target.0\",\"counter\":\"+1/+1\",\"op\":\"place_counters\",\"source\":\"$source\"}],\"mechanic_ids\":[\"cr-122-counters\",\"cr-115-targets\"],\"op\":\"apply_if_public_condition\",\"otherwise_effects\":[{\"amount\":5,\"card\":\"$target.0\",\"counter\":\"+1/+1\",\"op\":\"place_counters\",\"source\":\"$source\"}],\"otherwise_mechanic_ids\":[\"cr-122-counters\",\"cr-115-targets\"],\"player\":\"$controller\",\"prefix_mechanic_ids\":[],\"schema_version\":23}").expect("valid json");
        let s16 = parse_c16_apply_if_public_condition_spec(6, &n16).expect("apply_if_public_condition");
        assert_eq!(s16.op, "apply_if_public_condition");
        let n17: Value = serde_json::from_str("{\"amount\":1,\"op\":\"amass\",\"subtype\":\"Zombie\"}").expect("valid json");
        let s17 = parse_c17_amass_spec(6, &n17).expect("amass");
        assert_eq!(s17.op, "amass");
        let n18: Value = serde_json::from_str("{\"ability_id\":\"static:front:n1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"damage.prevention.static_fixed\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Daunting Defender \\u2014 If a source would deal damage to a Cleric creature you control, prevent 1 of that damage.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"current_ability_fragment_required\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"condition\":{\"combat\":null,\"source_controller_relation\":\"any\",\"source_types_all\":[],\"target_controller_relation\":\"source_controller\",\"target_kinds\":[\"permanent\"],\"target_types_all\":[\"creature\",\"cleric\"]},\"event\":\"damage\",\"handler_id\":\"prevention.damage.fixed.v1\",\"modification\":{\"amount\":1},\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"cd1585f1ba5de8ce8a761f2f1e417d52366d2a810a8f087e332c11ef188d9e54\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"db2086b32f1ad97e31eb795401493ba65bdc50ac46da9ce5df9b4330e50f4f5d\",\"source_oracle_hash\":\"e629047c4e3149ae462cbc1223b08f73ff7717ff3c08b066ba68bf1b474567c3\",\"source_rulings_hash\":\"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\",\"source_span\":{\"end\":89,\"line\":1,\"start\":0},\"template_id\":\"damage-prevention-fixed-static-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:damage-prevention-fixed-static-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"618f29e1-0ea0-4457-91a6-7210f7619c9a:static:front:n1\",\"source_span\":{\"end\":89,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"damage\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"cd1585f1ba5de8ce8a761f2f1e417d52366d2a810a8f087e332c11ef188d9e54\",\"profile\":\"commander_review\",\"reachable\":[\"damage.amount.positive\",\"damage.prevention.static_fixed\",\"damage.replacement.static_quantity\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"damage.prevention.static_fixed\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s18 = parse_c18_kind_static_spec(6, &n18).expect("kind_static");
        assert_eq!(s18.kind, "static");
        let n19: Value = serde_json::from_str("{\"card\":\"$target.0\",\"op\":\"modify_stats_until_end_of_turn\",\"power\":3,\"toughness\":0}").expect("valid json");
        let s19 = parse_c19_modify_stats_until_end_of_turn_spec(6, &n19).expect("modify_stats_until_end_of_turn");
        assert_eq!(s19.op, "modify_stats_until_end_of_turn");
        let n20: Value = serde_json::from_str("{\"count\":{\"maximum\":1,\"minimum\":1},\"destination\":\"hand\",\"op\":\"search\",\"reveal\":true,\"selector\":{\"subtypes_any\":[\"swamp\"],\"types\":[\"land\"]},\"shuffle_after\":true,\"zone\":\"library\"}").expect("valid json");
        let s20 = parse_c20_search_spec(6, &n20).expect("search");
        assert_eq!(s20.op, "search");
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"controller\":\"$controller\",\"copy_batch\":{\"kind\":\"opposing_entered_tokens_tapped\",\"schema_version\":7},\"op\":\"create_token_batch\"}").expect("valid json");
        let s21 = parse_c21_create_token_batch_spec(6, &n21).expect("create_token_batch");
        assert_eq!(s21.op, "create_token_batch");
        let n22: Value = serde_json::from_str("{\"controller\":\"$controller\",\"copy_batch\":{\"kind\":\"controller_tokens\",\"schema_version\":1},\"op\":\"create_token_batch\"}").expect("valid json");
        let s22 = parse_c22_create_token_batch_spec(6, &n22).expect("create_token_batch");
        assert_eq!(s22.op, "create_token_batch");
        let n23: Value = serde_json::from_str("{\"count\":{\"maximum\":1,\"minimum\":1},\"destination\":\"hand\",\"op\":\"search\",\"reveal\":true,\"selector\":{\"subtypes_any\":[\"forest\"],\"types\":[\"land\"]},\"shuffle_after\":true,\"zone\":\"library\"}").expect("valid json");
        let s23 = parse_c23_search_spec(6, &n23).expect("search");
        assert_eq!(s23.op, "search");
        let n24: Value = serde_json::from_str("{\"card\":\"$target.0\",\"op\":\"modify_stats_until_end_of_turn\",\"power\":{\"coefficient\":1,\"kind\":\"public_query_effect_amount\",\"quantity\":{\"counter_name\":null,\"exclude_attached_object\":false,\"exclude_source\":false,\"query\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"land\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"schema_version\":1,\"scope\":\"controller_zone\"},\"schema_version\":1},\"toughness\":{\"coefficient\":1,\"kind\":\"public_query_effect_amount\",\"quantity\":{\"counter_name\":null,\"exclude_attached_object\":false,\"exclude_source\":false,\"query\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"land\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"schema_version\":1,\"scope\":\"controller_zone\"},\"schema_version\":1}}").expect("valid json");
        let s24 = parse_c24_modify_stats_until_end_of_turn_spec(6, &n24).expect("modify_stats_until_end_of_turn");
        assert_eq!(s24.op, "modify_stats_until_end_of_turn");
        let n25: Value = serde_json::from_str("{\"card\":{\"kind\":\"source_attachment\",\"relation\":\"enchanted_object\",\"required_card_type\":\"creature\",\"schema_version\":1},\"op\":\"tap\"}").expect("valid json");
        let s25 = parse_c25_tap_spec(6, &n25).expect("tap");
        assert_eq!(s25.op, "tap");
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"ability_id\":\"ability:ab1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"choices\":[],\"continuous_effects\":[],\"copy_behavior\":[],\"costs\":{\"choices\":[],\"complex_symbols\":[],\"discard_source\":false,\"energy_payment\":0,\"exile_source\":false,\"life_payment\":0,\"loyalty_delta\":null,\"mana\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":0,\"R\":0,\"U\":0,\"W\":0},\"sacrifice_source\":false,\"source_counter_removal_cost\":null,\"tap_source\":true,\"text\":\"{T}\",\"uncompiled_costs\":[],\"untap_source\":false},\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"activated\",\"label\":\"Wooded Bastion \\u2014 {T}: Add {C}.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"activated_mana_ability\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"ability\":{\"ability_id\":\"ab1\",\"cost_text\":\"{T}\",\"effect_text\":\"Add {C}.\",\"life_payment\":0,\"line_index\":0,\"mana_cost\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":0,\"R\":0,\"U\":0,\"W\":0},\"modes\":[{\"bundle\":{\"B\":0,\"C\":1,\"G\":0,\"R\":0,\"U\":0,\"W\":0}}],\"oracle_line\":\"{T}: Add {C}.\",\"sacrifice_source\":false,\"tap_source\":true},\"event\":\"activate\",\"handler_id\":\"ability.activated.mana.fixed-output.v1\",\"schema_version\":1},{\"ability\":{\"ability_id\":\"ab1\",\"activation_conditions\":[],\"activation_limit\":null,\"builtin_semantic_key\":\"61b85077-64aa-4bcc-890d-2d88da9543c0:ability:ab1\",\"choices\":[],\"color_set_mana_output\":null,\"complex_symbols\":[],\"cost_text\":\"{T}\",\"crew_threshold\":null,\"discard_source\":false,\"dynamic_mana_output\":null,\"effect_text\":\"Add {C}.\",\"energy_payment\":0,\"exile_source\":false,\"fixed_mana_outputs\":[{\"bundle\":{\"B\":0,\"C\":1,\"G\":0,\"R\":0,\"U\":0,\"W\":0}}],\"generic_reduction_per_legendary_creature\":0,\"library_search_types\":[],\"life_payment\":0,\"line_index\":0,\"loyalty_delta\":null,\"mana\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":0,\"R\":0,\"U\":0,\"W\":0},\"mana_ability\":true,\"mana_spend_restriction\":null,\"oracle_line\":\"{T}: Add {C}.\",\"sacrifice_source\":false,\"schema_version\":1,\"sorcery_speed\":false,\"tap_source\":true,\"target_schema\":null,\"uncompiled_costs\":[],\"untap_source\":false,\"zones\":[\"battlefield\"]},\"event\":\"activate\",\"handler_id\":\"activation.catalog.pinned.v1\",\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"3d81c67350563cc986fca8cc69e9a168ff1a8210078045a2ba59ad95f522eb5b\",\"source_oracle_hash\":\"e4eeb2ec249e6be83091374c93b866bd55086fd3539c32896e7e53063d610414\",\"source_rulings_hash\":\"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\",\"source_span\":{\"end\":13,\"line\":1,\"start\":0},\"template_id\":\"activated-mana-fixed-output-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:activated-mana-fixed-output-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"61b85077-64aa-4bcc-890d-2d88da9543c0:ability:ab1\",\"source_span\":{\"end\":13,\"line\":1,\"start\":0},\"static_effects\":[],\"targets\":null,\"timing_permissions\":{\"event\":\"activate\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\",\"profile\":\"commander_review\",\"reachable\":[\"activation.tap_untap_cost.haste\",\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s26 = parse_c26_kind_activated_spec(6, &n26).expect("kind_activated");
        assert_eq!(s26.kind, "activated");
        let n27: Value = serde_json::from_str("{\"count\":1,\"op\":\"draw\",\"player\":\"$controller\",\"private\":true}").expect("valid json");
        let s27 = parse_c27_draw_spec(6, &n27).expect("draw");
        assert_eq!(s27.op, "draw");
        let n28: Value = serde_json::from_str("{\"amount\":1,\"counter\":\"energy\",\"op\":\"place_player_counters\",\"source\":\"$source\",\"subjects\":\"controller\"}").expect("valid json");
        let s28 = parse_c28_place_player_counters_spec(6, &n28).expect("place_player_counters");
        assert_eq!(s28.op, "place_player_counters");
        let n29: Value = serde_json::from_str("{\"characteristics\":{\"colors\":[],\"keywords\":[\"Flying\"],\"literal_token_name_version\":1,\"power\":\"1\",\"toughness\":\"1\",\"type_line\":\"Token Artifact Creature \\u2014 Thopter\"},\"controller\":\"$controller\",\"name\":\"Thopter Token\",\"op\":\"create_token\",\"quantity\":1}").expect("valid json");
        let s29 = parse_c29_create_token_spec(6, &n29).expect("create_token");
        assert_eq!(s29.op, "create_token");
        let n30: Value = serde_json::from_str("{\"count\":1,\"op\":\"draw\",\"player\":\"$controller\",\"private\":true}").expect("valid json");
        let s30 = parse_c30_draw_spec(6, &n30).expect("draw");
        assert_eq!(s30.op, "draw");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"op\":\"grant_declaration_restriction_until_end_of_turn\",\"restriction\":\"cant_block\",\"set\":{\"controller_relation\":\"any\",\"exclude_source\":false,\"query\":{\"colorless\":null,\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_controllers\":[],\"excluded_subtypes\":[],\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"keywords_none\":[\"flying\"],\"known_to_actor\":null,\"minimum_color_count\":null,\"owner\":null,\"state_predicate\":null,\"subtypes_all\":[],\"subtypes_any\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"creature\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"target_controller\":null}}").expect("valid json");
        let s31 = parse_c31_grant_declaration_restriction_until_end_of_turn_spec(6, &n31).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s31.op, "grant_declaration_restriction_until_end_of_turn");
        let n32: Value = serde_json::from_str("{\"amount\":1,\"card\":\"$source.zone_object\",\"counter\":\"+1/+1\",\"op\":\"place_counters\",\"source\":\"$source\"}").expect("valid json");
        let s32 = parse_c32_place_counters_spec(6, &n32).expect("place_counters");
        assert_eq!(s32.op, "place_counters");
        let n33: Value = serde_json::from_str("{\"actor\":\"$controller\",\"count\":1,\"op\":\"choose_cards_apnap\",\"players\":[\"$context.player\"],\"predicate\":{\"colorless\":null,\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_subtypes\":[\"elf\"],\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"state_predicate\":null,\"subtypes_all\":[],\"subtypes_any\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"creature\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"prompt\":\"Choose the required permanent(s) to sacrifice.\",\"then\":\"sacrifice\",\"zone\":\"battlefield\"}").expect("valid json");
        let s33 = parse_c33_choose_cards_apnap_spec(6, &n33).expect("choose_cards_apnap");
        assert_eq!(s33.op, "choose_cards_apnap");
        let n34: Value = serde_json::from_str("{\"ability_id\":\"static:front:n1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"token.creation.choose_creature_definition_replacement\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Jinnie Fay, Jetmir's Second \\u2014 If you would create one or more tokens, you may instead create that many 2/2 green Cat creature tokens with haste or that many 3/1 green Dog creature tokens with vigilance.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"current_ability_fragment_required\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"event\":\"token.create\",\"event_controller\":\"source_controller\",\"handler_id\":\"replacement.token.choose_creature_definition.v1\",\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"8c8fcbd0a62c96d3dd627499a157552d2ce31b34aa5d617f906120a2841498a0\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"b329bd745b594a3a606974dfbef49b183ecdc822dcb6cbe41bf4e13bb4c2702f\",\"source_oracle_hash\":\"00bc1916cdf4503d837bd617e43261cc79c91055d76e3041d0e2d74d7eaa72f5\",\"source_rulings_hash\":\"f6b95e1cd2c7d5e682adc096a64dea1b54ca532c1f8e9855192b8551c18ceb84\",\"source_span\":{\"end\":172,\"line\":1,\"start\":0},\"template_id\":\"optional-two-creature-definitions-token-replacement-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:optional-two-creature-definitions-token-replacement-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"61fbaaf2-4286-4e9a-b9cb-aa31262b596a:static:front:n1\",\"source_span\":{\"end\":172,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"token.create\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"8c8fcbd0a62c96d3dd627499a157552d2ce31b34aa5d617f906120a2841498a0\",\"profile\":\"commander_review\",\"reachable\":[\"token.creation.choose_creature_definition_replacement\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"token.creation.choose_creature_definition_replacement\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s34 = parse_c34_kind_static_spec(6, &n34).expect("kind_static");
        assert_eq!(s34.kind, "static");
        let n35: Value = serde_json::from_str("{\"card\":\"$target.0\",\"op\":\"exile_permanent\"}").expect("valid json");
        let s35 = parse_c35_exile_permanent_spec(6, &n35).expect("exile_permanent");
        assert_eq!(s35.op, "exile_permanent");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"op\":\"p2_b7_37_momir_vig_green\",\"p2_b7_37_version\":1,\"player\":\"$controller\"}").expect("valid json");
        let s36 = parse_c36_p2_b7_37_momir_vig_green_spec(6, &n36).expect("p2_b7_37_momir_vig_green");
        assert_eq!(s36.op, "p2_b7_37_momir_vig_green");
        let n37: Value = serde_json::from_str("{\"cost\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":2,\"R\":0,\"U\":0,\"W\":0},\"op\":\"offer_optional_mana_payment\",\"payment\":{\"amount\":1,\"kind\":\"mana\",\"predicate\":null,\"requirements\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":2,\"R\":0,\"U\":0,\"W\":0},\"schema_version\":2},\"player\":\"$controller\",\"reflexive_program\":{\"effects\":[{\"amount\":2,\"op\":\"damage\",\"source\":\"$source\",\"target\":\"$target.0\"},{\"delta\":2,\"op\":\"life\",\"player\":\"$controller\"}],\"kind\":\"reflexive_trigger_program\",\"mechanic_ids\":[\"fixed-effect-clause-sequence\",\"cr-120-damage\",\"cr-115-targets\",\"cr-119-life\"],\"schema_version\":1,\"target_schema\":{\"categories\":[\"permanent\"],\"count\":1,\"types_any\":[\"creature\"],\"zones\":[\"battlefield\"]}},\"schema_version\":4}").expect("valid json");
        let s37 = parse_c37_offer_optional_mana_payment_spec(6, &n37).expect("offer_optional_mana_payment");
        assert_eq!(s37.op, "offer_optional_mana_payment");
        let n38: Value = serde_json::from_str("{\"look_count\":{\"binding_id\":\"front:front:n1:x:4bb7d6aad632cf531b332b5b\",\"coefficient\":1,\"kind\":\"public_query_effect_amount\",\"quantity\":{\"counter_name\":null,\"exclude_attached_object\":false,\"exclude_source\":false,\"mana_colors\":[],\"multiplier\":1,\"offset\":0,\"query\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"land\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"reduction\":\"distinct_basic_land_types\",\"schema_version\":2,\"scope\":\"controller_zone\"},\"schema_version\":2},\"maximum\":2,\"minimum\":0,\"op\":\"variable_library_selection\",\"player\":\"$controller\",\"predicate_groups\":[],\"public_reveal\":false,\"remainder_destination\":\"graveyard\",\"remainder_order\":\"chosen\",\"schema_version\":3,\"selected_reveal\":false,\"selection_policy\":\"up_to_any\"}").expect("valid json");
        let s38 = parse_c38_variable_library_selection_spec(6, &n38).expect("variable_library_selection");
        assert_eq!(s38.op, "variable_library_selection");
        let n39: Value = serde_json::from_str("{\"delta\":2,\"op\":\"life\",\"player\":\"$controller\"}").expect("valid json");
        let s39 = parse_c39_life_spec(6, &n39).expect("life");
        assert_eq!(s39.op, "life");
        let n40: Value = serde_json::from_str("{\"amount\":3,\"announced_allocation\":true,\"op\":\"damage_fixed_set\",\"source\":\"$source\"}").expect("valid json");
        let s40 = parse_c40_damage_fixed_set_spec(6, &n40).expect("damage_fixed_set");
        assert_eq!(s40.op, "damage_fixed_set");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"amount\":1,\"op\":\"damage\",\"source\":\"$source\",\"target\":\"$target.0\"}").expect("valid json");
        let s41 = parse_c41_damage_spec(6, &n41).expect("damage");
        assert_eq!(s41.op, "damage");
        let n42: Value = serde_json::from_str("{\"ability_id\":\"ability:ab1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"choices\":[],\"continuous_effects\":[],\"copy_behavior\":[],\"costs\":{\"choices\":[],\"complex_symbols\":[],\"discard_source\":false,\"energy_payment\":0,\"exile_source\":false,\"life_payment\":0,\"loyalty_delta\":null,\"mana\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":1,\"R\":0,\"U\":0,\"W\":0},\"sacrifice_source\":true,\"source_counter_removal_cost\":null,\"tap_source\":false,\"text\":\"{1}, Sacrifice this creature\",\"uncompiled_costs\":[],\"untap_source\":false},\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"activated\",\"label\":\"Crosis's Attendant \\u2014 {1}, Sacrifice this creature: Add {U}{B}{R}.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"activated_mana_ability\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"ability\":{\"ability_id\":\"ab1\",\"cost_text\":\"{1}, Sacrifice this creature\",\"effect_text\":\"Add {U}{B}{R}.\",\"life_payment\":0,\"line_index\":0,\"mana_cost\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":1,\"R\":0,\"U\":0,\"W\":0},\"modes\":[{\"bundle\":{\"B\":1,\"C\":0,\"G\":0,\"R\":1,\"U\":1,\"W\":0}}],\"oracle_line\":\"{1}, Sacrifice this creature: Add {U}{B}{R}.\",\"sacrifice_source\":true,\"tap_source\":false},\"event\":\"activate\",\"handler_id\":\"ability.activated.mana.fixed-output.v1\",\"schema_version\":1},{\"ability\":{\"ability_id\":\"ab1\",\"activation_conditions\":[],\"activation_limit\":null,\"builtin_semantic_key\":\"6223b1c0-bfe0-490c-b2d4-28537b05f571:ability:ab1\",\"choices\":[],\"color_set_mana_output\":null,\"complex_symbols\":[],\"cost_text\":\"{1}, Sacrifice this creature\",\"crew_threshold\":null,\"discard_source\":false,\"dynamic_mana_output\":null,\"effect_text\":\"Add {U}{B}{R}.\",\"energy_payment\":0,\"exile_source\":false,\"fixed_mana_outputs\":[{\"bundle\":{\"B\":1,\"C\":0,\"G\":0,\"R\":1,\"U\":1,\"W\":0}}],\"generic_reduction_per_legendary_creature\":0,\"library_search_types\":[],\"life_payment\":0,\"line_index\":0,\"loyalty_delta\":null,\"mana\":{\"B\":0,\"C\":0,\"G\":0,\"GENERIC\":1,\"R\":0,\"U\":0,\"W\":0},\"mana_ability\":true,\"mana_spend_restriction\":null,\"oracle_line\":\"{1}, Sacrifice this creature: Add {U}{B}{R}.\",\"sacrifice_source\":true,\"schema_version\":1,\"sorcery_speed\":false,\"tap_source\":false,\"target_schema\":null,\"uncompiled_costs\":[],\"untap_source\":false,\"zones\":[\"battlefield\"]},\"event\":\"activate\",\"handler_id\":\"activation.catalog.pinned.v1\",\"schema_version\":1}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"e5606591b3e791e4fc702d38fd2619e2205f468c40a1d12837e89956664fddcb\",\"source_oracle_hash\":\"e669f544dea0f2a465af49573adf88e11793b367ea43a93c0eeb8e8d06531b56\",\"source_rulings_hash\":\"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945\",\"source_span\":{\"end\":44,\"line\":1,\"start\":0},\"template_id\":\"activated-mana-fixed-output-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:activated-mana-fixed-output-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"6223b1c0-bfe0-490c-b2d4-28537b05f571:ability:ab1\",\"source_span\":{\"end\":44,\"line\":1,\"start\":0},\"static_effects\":[],\"targets\":null,\"timing_permissions\":{\"event\":\"activate\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"3716ddee83d96314b1aad1e065f247007b4fecbae7fd7401b4ad14b613d4a6be\",\"profile\":\"commander_review\",\"reachable\":[\"activation.tap_untap_cost.haste\",\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"mana.activated.fixed_output\",\"mana.activated.restricted_fixed_output\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s42 = parse_c42_kind_activated_spec(6, &n42).expect("kind_activated");
        assert_eq!(s42.kind, "activated");
        let n43: Value = serde_json::from_str("{\"ability_id\":\"static:front:n1\",\"active_zones\":[\"battlefield\"],\"capability_dependencies\":[\"activation.restriction.fixed_public_query\"],\"choices\":[],\"continuous_effects\":[{\"effect_nodes\":[]}],\"copy_behavior\":[],\"costs\":null,\"delayed_effects\":[],\"durations\":[],\"effect_nodes\":[],\"face_id\":\"front\",\"kind\":\"static\",\"label\":\"Cursed Totem \\u2014 Activated abilities of creatures can't be activated.\",\"linked_ability_ids\":[],\"modes\":[],\"prevention_effects\":[],\"replacement_effects\":[],\"residual_ids\":[],\"runtime\":{\"coverage\":[\"generated_oracle_ir\",\"runtime_static_handler\",\"current_ability_fragment_required\"],\"destination\":null,\"event_condition\":null,\"handlers\":[{\"ability_scope\":\"all\",\"controller_relation\":\"any\",\"event\":\"activation.permission\",\"handler_id\":\"restriction.activation.fixed-public.v1\",\"predicate\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[],\"types_any\":[\"creature\"],\"zones\":[\"battlefield\"]},\"prevents_untap\":false,\"schema_version\":1,\"subject_relation\":\"query\"}],\"notes\":\"\",\"provenance\":{\"authored_by\":\"oracle-ir-v1301\",\"capability_closure_fingerprint\":\"afd17c336851b6336039fcbba3b4f1fc089bf6a48dac0bcbfc5bf26b5ab9ad1a\",\"capability_profile\":\"commander_review\",\"capability_registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"dependency_trust\":\"capability_closure_verified\",\"face_id\":\"front\",\"review_status\":\"capability_closure_verified\",\"semantic_hash\":\"87ed3dbb61548c78a1d6baa15ad46e635d8c7b65693d07999beded0bf8f283a8\",\"source_oracle_hash\":\"a56bde6f7237670fc0810b389ae8b9608ff251b7aa3189b06e081c334bc63fbd\",\"source_rulings_hash\":\"115088f3bf4531b504568887c7f40d7dca02541a678fea1cf4637f01701930bb\",\"source_span\":{\"end\":52,\"line\":1,\"start\":0},\"template_id\":\"fixed-public-query-activation-prohibition-v1\"},\"requires_arbiter\":false,\"semantic_schema_version\":3,\"tests\":[\"oracle_template:fixed-public-query-activation-prohibition-v1\"],\"trust_level\":\"trusted\",\"version\":1},\"semantic_key\":\"6225a704-430a-4f56-ad87-0e8d87f285f5:static:front:n1\",\"source_span\":{\"end\":52,\"line\":1,\"start\":0},\"static_effects\":[{\"effect_nodes\":[]}],\"targets\":null,\"timing_permissions\":{\"event\":\"activation.permission\"},\"triggers\":[],\"trust_closure\":{\"blockers\":[],\"evidence_fingerprint\":\"5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9\",\"fingerprint\":\"afd17c336851b6336039fcbba3b4f1fc089bf6a48dac0bcbfc5bf26b5ab9ad1a\",\"profile\":\"commander_review\",\"reachable\":[\"activation.restriction.fixed_public_query\"],\"registry_fingerprint\":\"d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a\",\"requested\":[\"activation.restriction.fixed_public_query\"],\"trusted\":true},\"zone_permissions\":[]}").expect("valid json");
        let s43 = parse_c43_kind_static_spec(6, &n43).expect("kind_static");
        assert_eq!(s43.kind, "static");
        let n44: Value = serde_json::from_str("{\"mana_cost\":\"{1}{G}\",\"op\":\"p2_b3_10_hatchery_sliver_replicate\",\"p2_b3_10_version\":1}").expect("valid json");
        let s44 = parse_c44_p2_b3_10_hatchery_sliver_replicate_spec(6, &n44).expect("p2_b3_10_hatchery_sliver_replicate");
        assert_eq!(s44.op, "p2_b3_10_hatchery_sliver_replicate");
        let n45: Value = serde_json::from_str("{\"look_count\":{\"binding_id\":\"front:front:n2:x:2ed91e2eadf21a64ddf0d7a3\",\"coefficient\":1,\"kind\":\"public_query_effect_amount\",\"quantity\":{\"counter_name\":null,\"exclude_attached_object\":false,\"exclude_source\":false,\"query\":{\"colors_all\":[],\"colors_any\":[],\"controller\":null,\"exclude_ref\":null,\"excluded_types\":[],\"include_phased_out\":false,\"keywords_all\":[],\"known_to_actor\":null,\"owner\":null,\"subtypes_all\":[],\"supertypes_all\":[],\"tapped\":null,\"token\":null,\"types_all\":[\"artifact\"],\"types_any\":[],\"zones\":[\"battlefield\"]},\"schema_version\":1,\"scope\":\"controller_zone\"},\"schema_version\":2},\"maximum\":1,\"minimum\":1,\"op\":\"variable_library_selection\",\"player\":\"$controller\",\"predicate_groups\":[],\"public_reveal\":false,\"remainder_destination\":\"library_bottom\",\"remainder_order\":\"random\",\"schema_version\":1,\"selected_reveal\":false,\"selection_policy\":\"fixed_any\"}").expect("valid json");
        let s45 = parse_c45_variable_library_selection_spec(6, &n45).expect("variable_library_selection");
        assert_eq!(s45.op, "variable_library_selection");
    }

    #[test]
    fn rejects_old_schema_and_unknown_keys() {
        let valid: Value = serde_json::from_str("{\"base_power\":null,\"base_toughness\":null,\"card\":\"$source.zone_object\",\"keywords\":[],\"op\":\"apply_source_characteristics_until_end_of_turn\",\"power\":2,\"set_card_types\":null,\"set_colors\":null,\"set_subtypes\":null,\"toughness\":0}").expect("valid json");
        assert!(parse_c01_apply_source_characteristics_until_end_of_turn_spec(5, &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_c01_apply_source_characteristics_until_end_of_turn_spec(6, &extra).is_err());
    }
}
