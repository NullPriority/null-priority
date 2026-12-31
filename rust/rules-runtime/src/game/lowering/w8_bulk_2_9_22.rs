//! W8_HOOKLIST:
//! Additive Wave 8X zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 22)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `e` or `f`,
//! sorted ascending and sliced `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_04_bulk_2_9_22.json`).
//!
//! Covered families (45 total):
//!  1. `continuous.characteristics.fixed-public-state.v1` (e1e84b14-c521-4eb7-92ed-bde1131e8662) -> `ContinuousCharacteristicsFixedPublicStateV1Spec` [parse_continuous_characteristics_fixed_public_state_v1_spec]
//!  2. `permission.cast.self-zone-public-state.v1` (e1fb696f-1df8-4571-9710-0d79001326d3) -> `PermissionCastSelfZonePublicStateV1Spec` [parse_permission_cast_self_zone_public_state_v1_spec]
//!  3. `apply_source_characteristics_until_end_of_turn` (e1fcab73-8a23-43ae-9d8b-9601ffa8663e) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec` [parse_apply_source_characteristics_until_end_of_turn_spec]
//!  4. `destroy_all` (e2048201-6dc9-4cf5-916f-1d867ae8dbdd) -> `DestroyAllSpec` [parse_destroy_all_spec]
//!  5. `place_counters` (e2084d73-5a4c-4b17-942a-93c1a1f7ac2a) -> `PlaceCountersSpec` [parse_place_counters_spec]
//!  6. `choose_fixed_attacking_token_destinations` (e2106eba-15f5-42b5-b797-6582ae94f3de) -> `ChooseFixedAttackingTokenDestinationsSpec` [parse_choose_fixed_attacking_token_destinations_spec]
//!  7. `create_compiled_emblem` (e22824cf-07a1-4c83-b6c4-9d8fcff3892f) -> `CreateCompiledEmblemSpec` [parse_create_compiled_emblem_spec]
//!  8. `modification.cast-cost.targeted-fixed.v1` (e233cb5b-7237-4271-8157-9179cc897b6c) -> `ModificationCastCostTargetedFixedV1Spec` [parse_modification_cast_cost_targeted_fixed_v1_spec]
//!  9. `choose_option` (e2375f13-fd45-4087-abd1-c884acc6c736) -> `ChooseOptionSpec` [parse_choose_option_spec]
//! 10. `replacement.draw.result.opponent_top_face_down_linked_play.v1` (e23bf5fe-e494-473e-8502-606106ee1820) -> `ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1Spec` [parse_replacement_draw_result_opponent_top_face_down_linked_play_v1_spec]
//! 11. `create_damage_prevention_shield` (e245a736-5f65-4159-8e39-e279e1f8794f) -> `CreateDamagePreventionShieldSpec` [parse_create_damage_prevention_shield_spec]
//! 12. `create_token` (e245d5c9-ae3a-4246-bd74-c6fed76b9fad) -> `CreateTokenSpec` [parse_create_token_spec]
//! 13. `announced_revealed_permanents` (e2487868-f386-438e-a73f-b494f6d35fac) -> `AnnouncedRevealedPermanentsSpec` [parse_announced_revealed_permanents_spec]
//! 14. `place_counters` (e2535383-79f5-4900-8dce-227b0b3650c4) -> `PlaceCounters2Spec` [parse_place_counters_2_spec]
//! 15. `lose_life` (e257d8e0-06e9-433d-a750-1962db399388) -> `LoseLifeSpec` [parse_lose_life_spec]
//! 16. `creature_power_damage` (e262ea6f-c8c7-45c7-a9a6-29dcbe6300a4) -> `CreaturePowerDamageSpec` [parse_creature_power_damage_spec]
//! 17. `offer_optional_mana_payment` (e26bf6a9-b31c-4bc0-b55b-c01f2f69be6b) -> `OfferOptionalManaPaymentSpec` [parse_offer_optional_mana_payment_spec]
//! 18. `place_counters` (e26f7255-8b18-47d6-aafa-22ca22c35d2e) -> `PlaceCounters3Spec` [parse_place_counters_3_spec]
//! 19. `offer_optional_mana_payment` (e2770ebf-24e3-4787-956b-ca01aaa50a6f) -> `OfferOptionalManaPayment2Spec` [parse_offer_optional_mana_payment_2_spec]
//! 20. `destroy` (e277ed07-2113-4465-a45c-a64490814c1d) -> `DestroySpec` [parse_destroy_spec]
//! 21. `return_graveyard_card_to_owner_hand` (e27feb69-3120-4e8d-8ee6-0f87b58e2ae3) -> `ReturnGraveyardCardToOwnerHandSpec` [parse_return_graveyard_card_to_owner_hand_spec]
//! 22. `create_token` (e28a3f0e-40bd-4293-b5eb-ec9d185c1e1c) -> `CreateToken2Spec` [parse_create_token_2_spec]
//! 23. `ability.static.declaration-restriction.v1` (e28e1921-797b-4e6e-8058-3929af46eeb5) -> `AbilityStaticDeclarationRestrictionV1Spec` [parse_ability_static_declaration_restriction_v1_spec]
//! 24. `place_counters` (e29012bb-4a1d-409e-8db9-50920fdf68a2) -> `PlaceCounters4Spec` [parse_place_counters_4_spec]
//! 25. `return_graveyard_card_to_owner_hand` (e2928d3c-b64a-443e-a1c1-fd204bb098ba) -> `ReturnGraveyardCardToOwnerHand2Spec` [parse_return_graveyard_card_to_owner_hand_2_spec]
//! 26. `destroy` (e29350cd-c6ff-454d-a1fc-0c1bb60047b1) -> `Destroy2Spec` [parse_destroy_2_spec]
//! 27. `draw` (e2962883-6daf-4a84-af73-917afc73092c) -> `DrawSpec` [parse_draw_spec]
//! 28. `draw` (e2998b41-0822-4e9c-b8b1-f47c400176e9) -> `Draw2Spec` [parse_draw_2_spec]
//! 29. `destroy_targets` (e2a35850-92c5-40ab-8697-2e995819d7ac) -> `DestroyTargetsSpec` [parse_destroy_targets_spec]
//! 30. `place_counters` (e2ad4b4d-d5fe-4a64-9b40-296c8fc8bcce) -> `PlaceCounters5Spec` [parse_place_counters_5_spec]
//! 31. `mill` (e2aeac0b-af74-4c47-9ac1-51fbf869c95f) -> `MillSpec` [parse_mill_spec]
//! 32. `draw` (e2c35551-1ba5-4424-baf9-821b49bbcc8c) -> `Draw3Spec` [parse_draw_3_spec]
//! 33. `create_token` (e2cd65f6-7cbc-497c-bdc9-698ff17da31e) -> `CreateToken3Spec` [parse_create_token_3_spec]
//! 34. `delayed_trigger` (e2d21635-182f-4ebf-a6f5-d4c1fd7f9705) -> `DelayedTriggerSpec` [parse_delayed_trigger_spec]
//! 35. `mill` (e2ea7d01-6564-4a7f-b935-49a5e3978dac) -> `Mill2Spec` [parse_mill_2_spec]
//! 36. `continuous.characteristics.chosen-designation.v1` (e2ef3a24-9e78-47fc-9192-049aa0ddb7a0) -> `ContinuousCharacteristicsChosenDesignationV1Spec` [parse_continuous_characteristics_chosen_designation_v1_spec]
//! 37. `choose_damage_source` (e2f73743-95e7-4f03-9b98-5ab5ebc4b724) -> `ChooseDamageSourceSpec` [parse_choose_damage_source_spec]
//! 38. `ability.activated.mana.selected-cost.v3` (e2f98813-4f39-4135-b05b-407e9eb797f6) -> `AbilityActivatedManaSelectedCostV3Spec` [parse_ability_activated_mana_selected_cost_v3_spec]
//! 39. `modify_stats_until_end_of_turn` (e2fe1847-4003-41c5-a64b-03afd888b81e) -> `ModifyStatsUntilEndOfTurnSpec` [parse_modify_stats_until_end_of_turn_spec]
//! 40. `apply_source_characteristics_until_end_of_turn` (e30ccf07-0969-4e81-ba43-c50a2ff9c040) -> `ApplySourceCharacteristicsUntilEndOfTurn2Spec` [parse_apply_source_characteristics_until_end_of_turn_2_spec]
//! 41. `create_token` (e310ab58-180e-4840-bc8d-9f9b06f1b478) -> `CreateToken4Spec` [parse_create_token_4_spec]
//! 42. `delayed_trigger` (e31235f0-1f25-4158-b46e-cacde2f58b7e) -> `DelayedTrigger2Spec` [parse_delayed_trigger_2_spec]
//! 43. `regenerate` (e3172ac0-213c-4da4-8b7a-8f84bc237cde) -> `RegenerateSpec` [parse_regenerate_spec]
//! 44. `ability.activated.mana.public-quantity.v1` (e3174070-542f-429e-9149-b572f6614537) -> `AbilityActivatedManaPublicQuantityV1Spec` [parse_ability_activated_mana_public_quantity_v1_spec]
//! 45. `ability.activated.mana.selected-cost.v3` (e31808bb-fb6e-487b-a973-db44961c84ee) -> `AbilityActivatedManaSelectedCostV32Spec` [parse_ability_activated_mana_selected_cost_v3_2_spec]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `#[allow(dead_code)] pub mod w8_bulk_2_9_22;`
//! 2. In `instructions.rs` / handler dispatch when `ctx.schema_version >= 6`,
//!    route each family above to `super::w8_bulk_2_9_22::dispatch_w8_bulk_2_9_22(ctx.schema_version, key, node)`
//!    or directly to `super::w8_bulk_2_9_22::<parser_fn>(ctx.schema_version, node)`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helper
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_22_SCHEMA_VERSION: u16 = 6;

const K01_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const K02_PERMISSION_CAST_SELF_ZONE_PUBLIC_STATE_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition", "source_zone"];
const K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K04_DESTROY_ALL_EXACT_KEYS: &[&str] = &["followup", "op", "set", "source"];
const K05_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K06_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_EXACT_KEYS: &[&str] = &["characteristics", "name", "op", "player", "quantity", "tapped", "token_entry_version"];
const K07_CREATE_COMPILED_EMBLEM_EXACT_KEYS: &[&str] = &["controller", "emblem", "op"];
const K08_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const K09_CHOOSE_OPTION_EXACT_KEYS: &[&str] = &["op", "options", "own_graveyard_type_choice_version", "player", "prompt", "then_by_choice"];
const K10_REPLACEMENT_DRAW_RESULT_OPPONENT_TOP_FACE_DOWN_LINKED_PLAY_V1_EXACT_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "requires_complete_card_program", "schema_version"];
const K11_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS: &[&str] = &["aftermath", "damage_kind", "duration", "mode", "op", "scope", "source", "subject"];
const K12_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["controller", "copy_spec", "op", "quantity"];
const K13_ANNOUNCED_REVEALED_PERMANENTS_EXACT_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K14_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K15_LOSE_LIFE_EXACT_KEYS: &[&str] = &["amount", "op", "player"];
const K16_CREATURE_POWER_DAMAGE_EXACT_KEYS: &[&str] = &["kind", "op", "source", "source_lki", "target", "target_must_be_creature"];
const K17_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K18_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K19_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS: &[&str] = &["op", "payment", "player", "schema_version", "source"];
const K20_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K21_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "op"];
const K22_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K23_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K24_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K25_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS: &[&str] = &["card", "op"];
const K26_DESTROY_EXACT_KEYS: &[&str] = &["card", "op"];
const K27_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K28_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private", "upkeep_source_counter_draw"];
const K29_DESTROY_TARGETS_EXACT_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K30_PLACE_COUNTERS_EXACT_KEYS: &[&str] = &["amount", "card", "counter", "note_paid_mana_type", "op", "source"];
const K31_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K32_DRAW_EXACT_KEYS: &[&str] = &["count", "op", "player", "private"];
const K33_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K34_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const K35_MILL_EXACT_KEYS: &[&str] = &["count", "op", "player"];
const K36_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS: &[&str] = &["body", "designation", "event", "handler_id", "schema_version"];
const K37_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const K38_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K39_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const K40_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K41_CREATE_TOKEN_EXACT_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K42_DELAYED_TRIGGER_EXACT_KEYS: &[&str] = &["fixed_combats_after_main", "op"];
const K43_REGENERATE_EXACT_KEYS: &[&str] = &["card", "op"];
const K44_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K45_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_22_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::{label}: requires schema_version >= {MIN_W8_BULK_2_9_22_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Strict Typed Spec Structs (deny_unknown_fields)
// ---------------------------------------------------------------------------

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
pub struct PermissionCastSelfZonePublicStateV1SpecSourceCondition {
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
pub struct PermissionCastSelfZonePublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: PermissionCastSelfZonePublicStateV1SpecSourceCondition,
    pub source_zone: String,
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
pub struct DestroyAllSpecFollowupEffect {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowupScopeQuery {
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
pub struct DestroyAllSpecFollowupScope {
    pub controller_relation: String,
    pub exclude_source: bool,
    pub query: DestroyAllSpecFollowupScopeQuery,
    pub target_controller: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpecFollowup {
    pub effect: DestroyAllSpecFollowupEffect,
    pub schema_version: i64,
    pub scope: DestroyAllSpecFollowupScope,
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
    pub query: DestroyAllSpecSetQuery,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub followup: DestroyAllSpecFollowup,
    pub op: String,
    pub set: DestroyAllSpecSet,
    pub source: String,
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
pub struct ChooseFixedAttackingTokenDestinationsSpecCharacteristics {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseFixedAttackingTokenDestinationsSpec {
    pub characteristics: ChooseFixedAttackingTokenDestinationsSpecCharacteristics,
    pub name: String,
    pub op: String,
    pub player: String,
    pub quantity: i64,
    pub tapped: bool,
    pub token_entry_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpecEmblemAbilitiesItem {
    pub capabilities: Value,
    pub event: String,
    pub kind: String,
    pub semantic_key: String,
    pub text: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpecEmblem {
    pub abilities: Vec<CreateCompiledEmblemSpecEmblemAbilitiesItem>,
    pub oracle_id: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateCompiledEmblemSpec {
    pub controller: String,
    pub emblem: CreateCompiledEmblemSpecEmblem,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1SpecModifierTargetSchema {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1SpecModifier {
    pub caster_relation: String,
    pub generic: i64,
    pub schema_version: i64,
    pub subject: String,
    pub target_schema: ModificationCastCostTargetedFixedV1SpecModifierTargetSchema,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: ModificationCastCostTargetedFixedV1SpecModifier,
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
pub struct ChooseOptionSpecThenByChoiceArtifactItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceBattleItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceCreatureItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceEnchantmentItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoiceLandItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoicePlaneswalkerItem {
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpecThenByChoice {
    pub artifact: Vec<ChooseOptionSpecThenByChoiceArtifactItem>,
    pub battle: Vec<ChooseOptionSpecThenByChoiceBattleItem>,
    pub creature: Vec<ChooseOptionSpecThenByChoiceCreatureItem>,
    pub enchantment: Vec<ChooseOptionSpecThenByChoiceEnchantmentItem>,
    pub land: Vec<ChooseOptionSpecThenByChoiceLandItem>,
    pub planeswalker: Vec<ChooseOptionSpecThenByChoicePlaneswalkerItem>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub options: Vec<ChooseOptionSpecOptionsItem>,
    pub own_graveyard_type_choice_version: i64,
    pub player: String,
    pub prompt: String,
    pub then_by_choice: ChooseOptionSpecThenByChoice,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1SpecCondition {
    pub affected_player_relation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1SpecModification {
    pub ability_pair: String,
    pub operation: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1Spec {
    pub condition: ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1SpecModification,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpecAftermathItem {
    pub fixed_amount: i64,
    pub kind: String,
    pub per_prevented: i64,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpecScope {
    pub excluded_source_ref: Option<Value>,
    pub excluded_target_ref: Option<Value>,
    pub source_characteristics_all: Vec<String>,
    pub source_characteristics_any: Vec<Value>,
    pub source_characteristics_none: Vec<Value>,
    pub source_colors_any: Vec<Value>,
    pub source_colors_none: Vec<Value>,
    pub source_controller_relation: String,
    pub source_ref: Option<Value>,
    pub target_characteristics_all: Vec<Value>,
    pub target_characteristics_any: Vec<Value>,
    pub target_characteristics_none: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<Value>,
    pub target_ref: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateDamagePreventionShieldSpec {
    pub aftermath: Vec<CreateDamagePreventionShieldSpecAftermathItem>,
    pub damage_kind: String,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub scope: CreateDamagePreventionShieldSpecScope,
    pub source: String,
    pub subject: String,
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
    pub power: Option<Value>,
    pub remove_legendary: bool,
    pub remove_mana_cost: bool,
    pub schema_version: i64,
    pub toughness: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpecCopySpec {
    pub cleanup: String,
    pub creation_origin: String,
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
pub struct AnnouncedRevealedPermanentsSpecAmount {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedRevealedPermanentsSpec {
    pub amount: AnnouncedRevealedPermanentsSpecAmount,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters2Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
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
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub source: String,
    pub source_lki: String,
    pub target: String,
    pub target_must_be_creature: bool,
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
    pub op: String,
    pub payment: OfferOptionalManaPaymentSpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters3Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment2SpecPaymentRequirements {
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
pub struct OfferOptionalManaPayment2SpecPayment {
    pub amount: i64,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: OfferOptionalManaPayment2SpecPaymentRequirements,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment2Spec {
    pub op: String,
    pub payment: OfferOptionalManaPayment2SpecPayment,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken2Spec {
    pub characteristics: CreateToken2SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1SpecFragmentValueMatching {
    pub additional_stats: Vec<Value>,
    pub colors_any: Vec<String>,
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
    pub condition: Option<Value>,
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
pub struct PlaceCounters4Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHand2Spec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Destroy2Spec {
    pub card: String,
    pub op: String,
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
pub struct Draw2SpecCount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw2Spec {
    pub count: Draw2SpecCount,
    pub op: String,
    pub player: String,
    pub private: bool,
    pub upkeep_source_counter_draw: i64,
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
pub struct PlaceCounters5Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub note_paid_mana_type: String,
    pub op: String,
    pub source: String,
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
pub struct Draw3Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken3SpecCharacteristics {
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken3Spec {
    pub characteristics: CreateToken3SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpecNextCastCopy {
    pub copies: i64,
    pub maximum_mana_value: Option<Value>,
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
pub struct Mill2SpecCount {
    pub divisor: i64,
    pub kind: String,
    pub rounding: String,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Mill2Spec {
    pub count: Mill2SpecCount,
    pub op: String,
    pub player: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyConditionPredicate {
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
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyCondition {
    pub exclude_source: bool,
    pub predicate: ContinuousCharacteristicsChosenDesignationV1SpecBodyConditionPredicate,
    pub target_controller: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBodyModifier {
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1SpecBody {
    pub condition: ContinuousCharacteristicsChosenDesignationV1SpecBodyCondition,
    pub event: String,
    pub handler_id: String,
    pub modifier: ContinuousCharacteristicsChosenDesignationV1SpecBodyModifier,
    pub schema_version: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1Spec {
    pub body: ContinuousCharacteristicsChosenDesignationV1SpecBody,
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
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
    pub colors_any: Vec<String>,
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: Value,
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
pub struct AbilityActivatedManaSelectedCostV3SpecAbilityModesItem {
    pub bundle: Value,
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
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn2Spec {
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
pub struct CreateToken4SpecCharacteristicsAbilityFragmentsItem {
    pub kind: String,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken4SpecCharacteristics {
    pub ability_fragments: Vec<CreateToken4SpecCharacteristicsAbilityFragmentsItem>,
    pub colors: Vec<String>,
    pub literal_token_name_version: i64,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken4Spec {
    pub characteristics: CreateToken4SpecCharacteristics,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTrigger2Spec {
    pub fixed_combats_after_main: i64,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: Value,
    pub predicate_union: Value,
    pub zone: String,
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityCosts {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaPublicQuantityV1SpecAbilityCostsChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaPublicQuantityV1SpecAbilityCostsManaCost,
    pub modes: Vec<AbilityActivatedManaPublicQuantityV1SpecAbilityCostsModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount {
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
pub struct AbilityActivatedManaPublicQuantityV1SpecAbilityOutput {
    pub amount: AbilityActivatedManaPublicQuantityV1SpecAbilityOutputAmount,
    pub colors: Vec<String>,
    pub kind: String,
    pub restriction: Option<Value>,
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
pub struct AbilityActivatedManaSelectedCostV32SpecAbilityChoicesItem {
    pub another: bool,
    pub card_type: Option<Value>,
    pub count: i64,
    pub kind: String,
    pub predicate: Value,
    pub zone: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV32SpecAbilityManaCost {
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
pub struct AbilityActivatedManaSelectedCostV32SpecAbilityModesItem {
    pub bundle: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV32SpecAbility {
    pub ability_id: String,
    pub choices: Vec<AbilityActivatedManaSelectedCostV32SpecAbilityChoicesItem>,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaSelectedCostV32SpecAbilityManaCost,
    pub modes: Vec<AbilityActivatedManaSelectedCostV32SpecAbilityModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub tap_source: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV32Spec {
    pub ability: AbilityActivatedManaSelectedCostV32SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// 45 Schema-Gated Spec Parsers
// ---------------------------------------------------------------------------

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    require_schema_v6(schema_version, "continuous.characteristics.fixed-public-state.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::continuous.characteristics.fixed-public-state.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K01_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::continuous.characteristics.fixed-public-state.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K01_CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_STATE_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::continuous.characteristics.fixed-public-state.v1: missing string tag handler_id"))?;
    if tag != "continuous.characteristics.fixed-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::continuous.characteristics.fixed-public-state.v1: expected handler_id continuous.characteristics.fixed-public-state.v1, got {tag}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsFixedPublicStateV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::continuous.characteristics.fixed-public-state.v1: invalid spec: {err}"))
    })
}

pub fn parse_permission_cast_self_zone_public_state_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PermissionCastSelfZonePublicStateV1Spec> {
    require_schema_v6(schema_version, "permission.cast.self-zone-public-state.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::permission.cast.self-zone-public-state.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K02_PERMISSION_CAST_SELF_ZONE_PUBLIC_STATE_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::permission.cast.self-zone-public-state.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K02_PERMISSION_CAST_SELF_ZONE_PUBLIC_STATE_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::permission.cast.self-zone-public-state.v1: missing string tag handler_id"))?;
    if tag != "permission.cast.self-zone-public-state.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::permission.cast.self-zone-public-state.v1: expected handler_id permission.cast.self-zone-public-state.v1, got {tag}"
        )));
    }
    serde_json::from_value::<PermissionCastSelfZonePublicStateV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::permission.cast.self-zone-public-state.v1: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "apply_source_characteristics_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K03_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: missing string tag op"))?;
    if tag != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyAllSpec> {
    require_schema_v6(schema_version, "destroy_all")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::destroy_all: expected JSON object")
    })?;
    if !has_exact_keys(obj, K04_DESTROY_ALL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy_all: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K04_DESTROY_ALL_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::destroy_all: missing string tag op"))?;
    if tag != "destroy_all" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy_all: expected op destroy_all, got {tag}"
        )));
    }
    serde_json::from_value::<DestroyAllSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::destroy_all: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K05_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K05_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::place_counters: missing string tag op"))?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: expected op place_counters, got {tag}"
        )));
    }
    serde_json::from_value::<PlaceCountersSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_choose_fixed_attacking_token_destinations_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseFixedAttackingTokenDestinationsSpec> {
    require_schema_v6(schema_version, "choose_fixed_attacking_token_destinations")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::choose_fixed_attacking_token_destinations: expected JSON object")
    })?;
    if !has_exact_keys(obj, K06_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_fixed_attacking_token_destinations: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K06_CHOOSE_FIXED_ATTACKING_TOKEN_DESTINATIONS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::choose_fixed_attacking_token_destinations: missing string tag op"))?;
    if tag != "choose_fixed_attacking_token_destinations" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_fixed_attacking_token_destinations: expected op choose_fixed_attacking_token_destinations, got {tag}"
        )));
    }
    serde_json::from_value::<ChooseFixedAttackingTokenDestinationsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::choose_fixed_attacking_token_destinations: invalid spec: {err}"))
    })
}

pub fn parse_create_compiled_emblem_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateCompiledEmblemSpec> {
    require_schema_v6(schema_version, "create_compiled_emblem")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_compiled_emblem: expected JSON object")
    })?;
    if !has_exact_keys(obj, K07_CREATE_COMPILED_EMBLEM_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_compiled_emblem: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K07_CREATE_COMPILED_EMBLEM_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_compiled_emblem: missing string tag op"))?;
    if tag != "create_compiled_emblem" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_compiled_emblem: expected op create_compiled_emblem, got {tag}"
        )));
    }
    serde_json::from_value::<CreateCompiledEmblemSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_compiled_emblem: invalid spec: {err}"))
    })
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    require_schema_v6(schema_version, "modification.cast-cost.targeted-fixed.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::modification.cast-cost.targeted-fixed.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K08_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::modification.cast-cost.targeted-fixed.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K08_MODIFICATION_CAST_COST_TARGETED_FIXED_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::modification.cast-cost.targeted-fixed.v1: missing string tag handler_id"))?;
    if tag != "modification.cast-cost.targeted-fixed.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::modification.cast-cost.targeted-fixed.v1: expected handler_id modification.cast-cost.targeted-fixed.v1, got {tag}"
        )));
    }
    serde_json::from_value::<ModificationCastCostTargetedFixedV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::modification.cast-cost.targeted-fixed.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseOptionSpec> {
    require_schema_v6(schema_version, "choose_option")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::choose_option: expected JSON object")
    })?;
    if !has_exact_keys(obj, K09_CHOOSE_OPTION_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_option: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K09_CHOOSE_OPTION_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::choose_option: missing string tag op"))?;
    if tag != "choose_option" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_option: expected op choose_option, got {tag}"
        )));
    }
    serde_json::from_value::<ChooseOptionSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::choose_option: invalid spec: {err}"))
    })
}

pub fn parse_replacement_draw_result_opponent_top_face_down_linked_play_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1Spec> {
    require_schema_v6(schema_version, "replacement.draw.result.opponent_top_face_down_linked_play.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::replacement.draw.result.opponent_top_face_down_linked_play.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K10_REPLACEMENT_DRAW_RESULT_OPPONENT_TOP_FACE_DOWN_LINKED_PLAY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::replacement.draw.result.opponent_top_face_down_linked_play.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K10_REPLACEMENT_DRAW_RESULT_OPPONENT_TOP_FACE_DOWN_LINKED_PLAY_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::replacement.draw.result.opponent_top_face_down_linked_play.v1: missing string tag handler_id"))?;
    if tag != "replacement.draw.result.opponent_top_face_down_linked_play.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::replacement.draw.result.opponent_top_face_down_linked_play.v1: expected handler_id replacement.draw.result.opponent_top_face_down_linked_play.v1, got {tag}"
        )));
    }
    serde_json::from_value::<ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::replacement.draw.result.opponent_top_face_down_linked_play.v1: invalid spec: {err}"))
    })
}

pub fn parse_create_damage_prevention_shield_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateDamagePreventionShieldSpec> {
    require_schema_v6(schema_version, "create_damage_prevention_shield")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_damage_prevention_shield: expected JSON object")
    })?;
    if !has_exact_keys(obj, K11_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_damage_prevention_shield: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K11_CREATE_DAMAGE_PREVENTION_SHIELD_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_damage_prevention_shield: missing string tag op"))?;
    if tag != "create_damage_prevention_shield" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_damage_prevention_shield: expected op create_damage_prevention_shield, got {tag}"
        )));
    }
    serde_json::from_value::<CreateDamagePreventionShieldSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_damage_prevention_shield: invalid spec: {err}"))
    })
}

pub fn parse_create_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateTokenSpec> {
    require_schema_v6(schema_version, "create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K12_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K12_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_token: missing string tag op"))?;
    if tag != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: expected op create_token, got {tag}"
        )));
    }
    serde_json::from_value::<CreateTokenSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_token: invalid spec: {err}"))
    })
}

pub fn parse_announced_revealed_permanents_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AnnouncedRevealedPermanentsSpec> {
    require_schema_v6(schema_version, "announced_revealed_permanents")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::announced_revealed_permanents: expected JSON object")
    })?;
    if !has_exact_keys(obj, K13_ANNOUNCED_REVEALED_PERMANENTS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::announced_revealed_permanents: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K13_ANNOUNCED_REVEALED_PERMANENTS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::announced_revealed_permanents: missing string tag op"))?;
    if tag != "announced_revealed_permanents" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::announced_revealed_permanents: expected op announced_revealed_permanents, got {tag}"
        )));
    }
    serde_json::from_value::<AnnouncedRevealedPermanentsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::announced_revealed_permanents: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters2Spec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K14_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K14_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::place_counters: missing string tag op"))?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: expected op place_counters, got {tag}"
        )));
    }
    serde_json::from_value::<PlaceCounters2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LoseLifeSpec> {
    require_schema_v6(schema_version, "lose_life")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::lose_life: expected JSON object")
    })?;
    if !has_exact_keys(obj, K15_LOSE_LIFE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::lose_life: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K15_LOSE_LIFE_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::lose_life: missing string tag op"))?;
    if tag != "lose_life" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::lose_life: expected op lose_life, got {tag}"
        )));
    }
    serde_json::from_value::<LoseLifeSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::lose_life: invalid spec: {err}"))
    })
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    require_schema_v6(schema_version, "creature_power_damage")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::creature_power_damage: expected JSON object")
    })?;
    if !has_exact_keys(obj, K16_CREATURE_POWER_DAMAGE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::creature_power_damage: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K16_CREATURE_POWER_DAMAGE_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::creature_power_damage: missing string tag op"))?;
    if tag != "creature_power_damage" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::creature_power_damage: expected op creature_power_damage, got {tag}"
        )));
    }
    serde_json::from_value::<CreaturePowerDamageSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::creature_power_damage: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    require_schema_v6(schema_version, "offer_optional_mana_payment")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K17_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K17_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::offer_optional_mana_payment: missing string tag op"))?;
    if tag != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPaymentSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters3Spec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K18_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K18_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::place_counters: missing string tag op"))?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: expected op place_counters, got {tag}"
        )));
    }
    serde_json::from_value::<PlaceCounters3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_offer_optional_mana_payment_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OfferOptionalManaPayment2Spec> {
    require_schema_v6(schema_version, "offer_optional_mana_payment")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::offer_optional_mana_payment: expected JSON object")
    })?;
    if !has_exact_keys(obj, K19_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::offer_optional_mana_payment: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K19_OFFER_OPTIONAL_MANA_PAYMENT_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::offer_optional_mana_payment: missing string tag op"))?;
    if tag != "offer_optional_mana_payment" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::offer_optional_mana_payment: expected op offer_optional_mana_payment, got {tag}"
        )));
    }
    serde_json::from_value::<OfferOptionalManaPayment2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::offer_optional_mana_payment: invalid spec: {err}"))
    })
}

pub fn parse_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroySpec> {
    require_schema_v6(schema_version, "destroy")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K20_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K20_DESTROY_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::destroy: missing string tag op"))?;
    if tag != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy: expected op destroy, got {tag}"
        )));
    }
    serde_json::from_value::<DestroySpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::destroy: invalid spec: {err}"))
    })
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    require_schema_v6(schema_version, "return_graveyard_card_to_owner_hand")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K21_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K21_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: missing string tag op"))?;
    if tag != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {tag}"
        )));
    }
    serde_json::from_value::<ReturnGraveyardCardToOwnerHandSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_create_token_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken2Spec> {
    require_schema_v6(schema_version, "create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K22_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K22_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_token: missing string tag op"))?;
    if tag != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: expected op create_token, got {tag}"
        )));
    }
    serde_json::from_value::<CreateToken2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_token: invalid spec: {err}"))
    })
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    require_schema_v6(schema_version, "ability.static.declaration-restriction.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::ability.static.declaration-restriction.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K23_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.static.declaration-restriction.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K23_ABILITY_STATIC_DECLARATION_RESTRICTION_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::ability.static.declaration-restriction.v1: missing string tag handler_id"))?;
    if tag != "ability.static.declaration-restriction.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.static.declaration-restriction.v1: expected handler_id ability.static.declaration-restriction.v1, got {tag}"
        )));
    }
    serde_json::from_value::<AbilityStaticDeclarationRestrictionV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::ability.static.declaration-restriction.v1: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters4Spec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K24_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K24_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::place_counters: missing string tag op"))?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: expected op place_counters, got {tag}"
        )));
    }
    serde_json::from_value::<PlaceCounters4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_return_graveyard_card_to_owner_hand_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHand2Spec> {
    require_schema_v6(schema_version, "return_graveyard_card_to_owner_hand")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: expected JSON object")
    })?;
    if !has_exact_keys(obj, K25_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K25_RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: missing string tag op"))?;
    if tag != "return_graveyard_card_to_owner_hand" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: expected op return_graveyard_card_to_owner_hand, got {tag}"
        )));
    }
    serde_json::from_value::<ReturnGraveyardCardToOwnerHand2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::return_graveyard_card_to_owner_hand: invalid spec: {err}"))
    })
}

pub fn parse_destroy_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Destroy2Spec> {
    require_schema_v6(schema_version, "destroy")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::destroy: expected JSON object")
    })?;
    if !has_exact_keys(obj, K26_DESTROY_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K26_DESTROY_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::destroy: missing string tag op"))?;
    if tag != "destroy" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy: expected op destroy, got {tag}"
        )));
    }
    serde_json::from_value::<Destroy2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::destroy: invalid spec: {err}"))
    })
}

pub fn parse_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DrawSpec> {
    require_schema_v6(schema_version, "draw")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K27_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K27_DRAW_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::draw: missing string tag op"))?;
    if tag != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: expected op draw, got {tag}"
        )));
    }
    serde_json::from_value::<DrawSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::draw: invalid spec: {err}"))
    })
}

pub fn parse_draw_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw2Spec> {
    require_schema_v6(schema_version, "draw")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K28_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K28_DRAW_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::draw: missing string tag op"))?;
    if tag != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: expected op draw, got {tag}"
        )));
    }
    serde_json::from_value::<Draw2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::draw: invalid spec: {err}"))
    })
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    require_schema_v6(schema_version, "destroy_targets")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::destroy_targets: expected JSON object")
    })?;
    if !has_exact_keys(obj, K29_DESTROY_TARGETS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy_targets: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K29_DESTROY_TARGETS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::destroy_targets: missing string tag op"))?;
    if tag != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::destroy_targets: expected op destroy_targets, got {tag}"
        )));
    }
    serde_json::from_value::<DestroyTargetsSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::destroy_targets: invalid spec: {err}"))
    })
}

pub fn parse_place_counters_5_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PlaceCounters5Spec> {
    require_schema_v6(schema_version, "place_counters")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::place_counters: expected JSON object")
    })?;
    if !has_exact_keys(obj, K30_PLACE_COUNTERS_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K30_PLACE_COUNTERS_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::place_counters: missing string tag op"))?;
    if tag != "place_counters" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::place_counters: expected op place_counters, got {tag}"
        )));
    }
    serde_json::from_value::<PlaceCounters5Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::place_counters: invalid spec: {err}"))
    })
}

pub fn parse_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MillSpec> {
    require_schema_v6(schema_version, "mill")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K31_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K31_MILL_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::mill: missing string tag op"))?;
    if tag != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::mill: expected op mill, got {tag}"
        )));
    }
    serde_json::from_value::<MillSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::mill: invalid spec: {err}"))
    })
}

pub fn parse_draw_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Draw3Spec> {
    require_schema_v6(schema_version, "draw")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::draw: expected JSON object")
    })?;
    if !has_exact_keys(obj, K32_DRAW_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K32_DRAW_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::draw: missing string tag op"))?;
    if tag != "draw" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::draw: expected op draw, got {tag}"
        )));
    }
    serde_json::from_value::<Draw3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::draw: invalid spec: {err}"))
    })
}

pub fn parse_create_token_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken3Spec> {
    require_schema_v6(schema_version, "create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K33_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K33_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_token: missing string tag op"))?;
    if tag != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: expected op create_token, got {tag}"
        )));
    }
    serde_json::from_value::<CreateToken3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_token: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTriggerSpec> {
    require_schema_v6(schema_version, "delayed_trigger")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::delayed_trigger: expected JSON object")
    })?;
    if !has_exact_keys(obj, K34_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::delayed_trigger: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K34_DELAYED_TRIGGER_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::delayed_trigger: missing string tag op"))?;
    if tag != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::delayed_trigger: expected op delayed_trigger, got {tag}"
        )));
    }
    serde_json::from_value::<DelayedTriggerSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::delayed_trigger: invalid spec: {err}"))
    })
}

pub fn parse_mill_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<Mill2Spec> {
    require_schema_v6(schema_version, "mill")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::mill: expected JSON object")
    })?;
    if !has_exact_keys(obj, K35_MILL_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::mill: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K35_MILL_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::mill: missing string tag op"))?;
    if tag != "mill" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::mill: expected op mill, got {tag}"
        )));
    }
    serde_json::from_value::<Mill2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::mill: invalid spec: {err}"))
    })
}

pub fn parse_continuous_characteristics_chosen_designation_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ContinuousCharacteristicsChosenDesignationV1Spec> {
    require_schema_v6(schema_version, "continuous.characteristics.chosen-designation.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::continuous.characteristics.chosen-designation.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K36_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::continuous.characteristics.chosen-designation.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K36_CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::continuous.characteristics.chosen-designation.v1: missing string tag handler_id"))?;
    if tag != "continuous.characteristics.chosen-designation.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::continuous.characteristics.chosen-designation.v1: expected handler_id continuous.characteristics.chosen-designation.v1, got {tag}"
        )));
    }
    serde_json::from_value::<ContinuousCharacteristicsChosenDesignationV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::continuous.characteristics.chosen-designation.v1: invalid spec: {err}"))
    })
}

pub fn parse_choose_damage_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ChooseDamageSourceSpec> {
    require_schema_v6(schema_version, "choose_damage_source")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::choose_damage_source: expected JSON object")
    })?;
    if !has_exact_keys(obj, K37_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_damage_source: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K37_CHOOSE_DAMAGE_SOURCE_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::choose_damage_source: missing string tag op"))?;
    if tag != "choose_damage_source" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::choose_damage_source: expected op choose_damage_source, got {tag}"
        )));
    }
    serde_json::from_value::<ChooseDamageSourceSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::choose_damage_source: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3Spec> {
    require_schema_v6(schema_version, "ability.activated.mana.selected-cost.v3")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K38_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K38_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: missing string tag handler_id"))?;
    if tag != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: expected handler_id ability.activated.mana.selected-cost.v3, got {tag}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV3Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: invalid spec: {err}"))
    })
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    require_schema_v6(schema_version, "modify_stats_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::modify_stats_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K39_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::modify_stats_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K39_MODIFY_STATS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::modify_stats_until_end_of_turn: missing string tag op"))?;
    if tag != "modify_stats_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::modify_stats_until_end_of_turn: expected op modify_stats_until_end_of_turn, got {tag}"
        )));
    }
    serde_json::from_value::<ModifyStatsUntilEndOfTurnSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::modify_stats_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_apply_source_characteristics_until_end_of_turn_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn2Spec> {
    require_schema_v6(schema_version, "apply_source_characteristics_until_end_of_turn")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: expected JSON object")
    })?;
    if !has_exact_keys(obj, K40_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K40_APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: missing string tag op"))?;
    if tag != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: expected op apply_source_characteristics_until_end_of_turn, got {tag}"
        )));
    }
    serde_json::from_value::<ApplySourceCharacteristicsUntilEndOfTurn2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::apply_source_characteristics_until_end_of_turn: invalid spec: {err}"))
    })
}

pub fn parse_create_token_4_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateToken4Spec> {
    require_schema_v6(schema_version, "create_token")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::create_token: expected JSON object")
    })?;
    if !has_exact_keys(obj, K41_CREATE_TOKEN_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K41_CREATE_TOKEN_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::create_token: missing string tag op"))?;
    if tag != "create_token" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::create_token: expected op create_token, got {tag}"
        )));
    }
    serde_json::from_value::<CreateToken4Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::create_token: invalid spec: {err}"))
    })
}

pub fn parse_delayed_trigger_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedTrigger2Spec> {
    require_schema_v6(schema_version, "delayed_trigger")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::delayed_trigger: expected JSON object")
    })?;
    if !has_exact_keys(obj, K42_DELAYED_TRIGGER_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::delayed_trigger: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K42_DELAYED_TRIGGER_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::delayed_trigger: missing string tag op"))?;
    if tag != "delayed_trigger" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::delayed_trigger: expected op delayed_trigger, got {tag}"
        )));
    }
    serde_json::from_value::<DelayedTrigger2Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::delayed_trigger: invalid spec: {err}"))
    })
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<RegenerateSpec> {
    require_schema_v6(schema_version, "regenerate")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::regenerate: expected JSON object")
    })?;
    if !has_exact_keys(obj, K43_REGENERATE_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::regenerate: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K43_REGENERATE_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::regenerate: missing string tag op"))?;
    if tag != "regenerate" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::regenerate: expected op regenerate, got {tag}"
        )));
    }
    serde_json::from_value::<RegenerateSpec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::regenerate: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_public_quantity_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    require_schema_v6(schema_version, "ability.activated.mana.public-quantity.v1")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.public-quantity.v1: expected JSON object")
    })?;
    if !has_exact_keys(obj, K44_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.public-quantity.v1: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K44_ABILITY_ACTIVATED_MANA_PUBLIC_QUANTITY_V1_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.public-quantity.v1: missing string tag handler_id"))?;
    if tag != "ability.activated.mana.public-quantity.v1" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.public-quantity.v1: expected handler_id ability.activated.mana.public-quantity.v1, got {tag}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaPublicQuantityV1Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::ability.activated.mana.public-quantity.v1: invalid spec: {err}"))
    })
}

pub fn parse_ability_activated_mana_selected_cost_v3_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV32Spec> {
    require_schema_v6(schema_version, "ability.activated.mana.selected-cost.v3")?;
    let obj = node.as_object().ok_or_else(|| {
        LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: expected JSON object")
    })?;
    if !has_exact_keys(obj, K45_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS) {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: unexpected key set {:?}, expected {:?}",
            obj.keys().collect::<Vec<_>>(),
            K45_ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_EXACT_KEYS
        )));
    }
    let tag = obj
        .get("handler_id")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: missing string tag handler_id"))?;
    if tag != "ability.activated.mana.selected-cost.v3" {
        return Err(LoweringError::native(format!(
            "w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: expected handler_id ability.activated.mana.selected-cost.v3, got {tag}"
        )));
    }
    serde_json::from_value::<AbilityActivatedManaSelectedCostV32Spec>(node.clone()).map_err(|err| {
        LoweringError::native(format!("w8_bulk_2_9_22::ability.activated.mana.selected-cost.v3: invalid spec: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2922Spec {
    ContinuousCharacteristicsFixedPublicStateV1(ContinuousCharacteristicsFixedPublicStateV1Spec),
    PermissionCastSelfZonePublicStateV1(PermissionCastSelfZonePublicStateV1Spec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    DestroyAll(DestroyAllSpec),
    PlaceCounters(PlaceCountersSpec),
    ChooseFixedAttackingTokenDestinations(ChooseFixedAttackingTokenDestinationsSpec),
    CreateCompiledEmblem(CreateCompiledEmblemSpec),
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    ChooseOption(ChooseOptionSpec),
    ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1(ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1Spec),
    CreateDamagePreventionShield(CreateDamagePreventionShieldSpec),
    CreateToken(CreateTokenSpec),
    AnnouncedRevealedPermanents(AnnouncedRevealedPermanentsSpec),
    PlaceCounters2(PlaceCounters2Spec),
    LoseLife(LoseLifeSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    PlaceCounters3(PlaceCounters3Spec),
    OfferOptionalManaPayment2(OfferOptionalManaPayment2Spec),
    Destroy(DestroySpec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    CreateToken2(CreateToken2Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    PlaceCounters4(PlaceCounters4Spec),
    ReturnGraveyardCardToOwnerHand2(ReturnGraveyardCardToOwnerHand2Spec),
    Destroy2(Destroy2Spec),
    Draw(DrawSpec),
    Draw2(Draw2Spec),
    DestroyTargets(DestroyTargetsSpec),
    PlaceCounters5(PlaceCounters5Spec),
    Mill(MillSpec),
    Draw3(Draw3Spec),
    CreateToken3(CreateToken3Spec),
    DelayedTrigger(DelayedTriggerSpec),
    Mill2(Mill2Spec),
    ContinuousCharacteristicsChosenDesignationV1(ContinuousCharacteristicsChosenDesignationV1Spec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    ApplySourceCharacteristicsUntilEndOfTurn2(ApplySourceCharacteristicsUntilEndOfTurn2Spec),
    CreateToken4(CreateToken4Spec),
    DelayedTrigger2(DelayedTrigger2Spec),
    Regenerate(RegenerateSpec),
    AbilityActivatedManaPublicQuantityV1(AbilityActivatedManaPublicQuantityV1Spec),
    AbilityActivatedManaSelectedCostV32(AbilityActivatedManaSelectedCostV32Spec),
}

pub fn dispatch_w8_bulk_2_9_22(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2922Spec>> {
    require_schema_v6(schema_version, key)?;
    let parsed = match key {
        "continuous.characteristics.fixed-public-state.v1" => W8Bulk2922Spec::ContinuousCharacteristicsFixedPublicStateV1(parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version, value)?),
        "permission.cast.self-zone-public-state.v1" => W8Bulk2922Spec::PermissionCastSelfZonePublicStateV1(parse_permission_cast_self_zone_public_state_v1_spec(schema_version, value)?),
        "apply_source_characteristics_until_end_of_turn" => W8Bulk2922Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?),
        "destroy_all" => W8Bulk2922Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?),
        "place_counters" => W8Bulk2922Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?),
        "choose_fixed_attacking_token_destinations" => W8Bulk2922Spec::ChooseFixedAttackingTokenDestinations(parse_choose_fixed_attacking_token_destinations_spec(schema_version, value)?),
        "create_compiled_emblem" => W8Bulk2922Spec::CreateCompiledEmblem(parse_create_compiled_emblem_spec(schema_version, value)?),
        "modification.cast-cost.targeted-fixed.v1" => W8Bulk2922Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, value)?),
        "choose_option" => W8Bulk2922Spec::ChooseOption(parse_choose_option_spec(schema_version, value)?),
        "replacement.draw.result.opponent_top_face_down_linked_play.v1" => W8Bulk2922Spec::ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1(parse_replacement_draw_result_opponent_top_face_down_linked_play_v1_spec(schema_version, value)?),
        "create_damage_prevention_shield" => W8Bulk2922Spec::CreateDamagePreventionShield(parse_create_damage_prevention_shield_spec(schema_version, value)?),
        "create_token" => W8Bulk2922Spec::CreateToken(parse_create_token_spec(schema_version, value)?),
        "announced_revealed_permanents" => W8Bulk2922Spec::AnnouncedRevealedPermanents(parse_announced_revealed_permanents_spec(schema_version, value)?),
        "lose_life" => W8Bulk2922Spec::LoseLife(parse_lose_life_spec(schema_version, value)?),
        "creature_power_damage" => W8Bulk2922Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?),
        "offer_optional_mana_payment" => W8Bulk2922Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?),
        "destroy" => W8Bulk2922Spec::Destroy(parse_destroy_spec(schema_version, value)?),
        "return_graveyard_card_to_owner_hand" => W8Bulk2922Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, value)?),
        "ability.static.declaration-restriction.v1" => W8Bulk2922Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?),
        "draw" => W8Bulk2922Spec::Draw(parse_draw_spec(schema_version, value)?),
        "destroy_targets" => W8Bulk2922Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, value)?),
        "mill" => W8Bulk2922Spec::Mill(parse_mill_spec(schema_version, value)?),
        "delayed_trigger" => W8Bulk2922Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, value)?),
        "continuous.characteristics.chosen-designation.v1" => W8Bulk2922Spec::ContinuousCharacteristicsChosenDesignationV1(parse_continuous_characteristics_chosen_designation_v1_spec(schema_version, value)?),
        "choose_damage_source" => W8Bulk2922Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3" => W8Bulk2922Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, value)?),
        "modify_stats_until_end_of_turn" => W8Bulk2922Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?),
        "regenerate" => W8Bulk2922Spec::Regenerate(parse_regenerate_spec(schema_version, value)?),
        "ability.activated.mana.public-quantity.v1" => W8Bulk2922Spec::AbilityActivatedManaPublicQuantityV1(parse_ability_activated_mana_public_quantity_v1_spec(schema_version, value)?),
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

    #[test]
    fn parses_group_01_to_05() {
        let n1: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Flying\"], \"power\": 3, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"controller_completed_a_dungeon\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}").expect("valid corpus json");
        let s1 = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &n1).expect("parse_continuous_characteristics_fixed_public_state_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "continuous.characteristics.fixed-public-state.v1", &n1).expect("dispatch"), Some(W8Bulk2922Spec::ContinuousCharacteristicsFixedPublicStateV1(_))));
        let _ = s1;
        let n2: Value = serde_json::from_str("{\"event\": \"cast.zone.permission\", \"handler_id\": \"permission.cast.self-zone-public-state.v1\", \"schema_version\": 2, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"controller_life_gained_this_turn\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"source_zone\": \"graveyard\"}").expect("valid corpus json");
        let s2 = parse_permission_cast_self_zone_public_state_v1_spec(6, &n2).expect("parse_permission_cast_self_zone_public_state_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "permission.cast.self-zone-public-state.v1", &n2).expect("dispatch"), Some(W8Bulk2922Spec::PermissionCastSelfZonePublicStateV1(_))));
        let _ = s2;
        let n3: Value = serde_json::from_str("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 3, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 3}").expect("valid corpus json");
        let s3 = parse_apply_source_characteristics_until_end_of_turn_spec(6, &n3).expect("parse_apply_source_characteristics_until_end_of_turn_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "apply_source_characteristics_until_end_of_turn", &n3).expect("dispatch"), Some(W8Bulk2922Spec::ApplySourceCharacteristicsUntilEndOfTurn(_))));
        let _ = s3;
        let n4: Value = serde_json::from_str("{\"followup\": {\"effect\": {\"amount\": 2, \"op\": \"lose_life\", \"player\": \"$controller\"}, \"schema_version\": 1, \"scope\": {\"controller_relation\": \"any\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": null}}, \"op\": \"destroy_all\", \"set\": {\"controller_relation\": \"target_player\", \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"$target.0\"}, \"source\": \"$source\"}").expect("valid corpus json");
        let s4 = parse_destroy_all_spec(6, &n4).expect("parse_destroy_all_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "destroy_all", &n4).expect("dispatch"), Some(W8Bulk2922Spec::DestroyAll(_))));
        let _ = s4;
        let n5: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid corpus json");
        let s5 = parse_place_counters_spec(6, &n5).expect("parse_place_counters_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "place_counters", &n5).expect("dispatch"), Some(W8Bulk2922Spec::PlaceCounters(_))));
        let _ = s5;
    }

    #[test]
    fn parses_group_06_to_10() {
        let n6: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [\"Flying\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Bird\"}, \"name\": \"Bird Token\", \"op\": \"choose_fixed_attacking_token_destinations\", \"player\": \"$controller\", \"quantity\": 1, \"tapped\": true, \"token_entry_version\": 1}").expect("valid corpus json");
        let s6 = parse_choose_fixed_attacking_token_destinations_spec(6, &n6).expect("parse_choose_fixed_attacking_token_destinations_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "choose_fixed_attacking_token_destinations", &n6).expect("dispatch"), Some(W8Bulk2922Spec::ChooseFixedAttackingTokenDestinations(_))));
        let _ = s6;
        let n7: Value = serde_json::from_str("{\"controller\": \"$controller\", \"emblem\": {\"abilities\": [{\"capabilities\": [\"library.search.fixed_to_battlefield\", \"object.emblem.compiled_abilities\", \"trigger.effect.fixed_event\", \"trigger.placement.apnap\"], \"event\": \"step.begin\", \"kind\": \"triggered\", \"semantic_key\": \"e22824cf-07a1-4c83-b6c4-9d8fcff3892f:trigger:front:n3:granted:emblem:1\", \"text\": \"At the beginning of your end step, search your library for a permanent card, put it onto the battlefield, then shuffle.\"}], \"oracle_id\": \"e22824cf-07a1-4c83-b6c4-9d8fcff3892f\", \"schema_version\": 1}, \"op\": \"create_compiled_emblem\"}").expect("valid corpus json");
        let s7 = parse_create_compiled_emblem_spec(6, &n7).expect("parse_create_compiled_emblem_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "create_compiled_emblem", &n7).expect("dispatch"), Some(W8Bulk2922Spec::CreateCompiledEmblem(_))));
        let _ = s7;
        let n8: Value = serde_json::from_str("{\"event\": \"cast.cost.modify\", \"handler_id\": \"modification.cast-cost.targeted-fixed.v1\", \"modifier\": {\"caster_relation\": \"source_controller\", \"generic\": -2, \"schema_version\": 3, \"subject\": \"spell_target\", \"target_schema\": {\"categories\": [\"permanent\"], \"count\": 1, \"types_any\": [\"creature\"], \"zones\": [\"battlefield\"]}}, \"schema_version\": 1}").expect("valid corpus json");
        let s8 = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &n8).expect("parse_modification_cast_cost_targeted_fixed_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "modification.cast-cost.targeted-fixed.v1", &n8).expect("dispatch"), Some(W8Bulk2922Spec::ModificationCastCostTargetedFixedV1(_))));
        let _ = s8;
        let n9: Value = serde_json::from_str("{\"op\": \"choose_option\", \"options\": [{\"id\": \"artifact\", \"label\": \"Artifact\"}, {\"id\": \"battle\", \"label\": \"Battle\"}, {\"id\": \"creature\", \"label\": \"Creature\"}, {\"id\": \"enchantment\", \"label\": \"Enchantment\"}, {\"id\": \"land\", \"label\": \"Land\"}, {\"id\": \"planeswalker\", \"label\": \"Planeswalker\"}], \"own_graveyard_type_choice_version\": 1, \"player\": \"$controller\", \"prompt\": \"Choose a permanent type.\", \"then_by_choice\": {\"artifact\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"artifact\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}], \"battle\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"battle\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}], \"creature\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}], \"enchantment\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"enchantment\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}], \"land\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"land\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}], \"planeswalker\": [{\"op\": \"move_public_zone_set\", \"set\": {\"battlefield_controller\": null, \"battlefield_tapped\": false, \"destination\": \"hand\", \"exclude_source\": false, \"origin\": \"graveyard\", \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": false, \"types_all\": [\"planeswalker\"], \"types_any\": [], \"zones\": [\"graveyard\"]}, \"relation_axis\": \"owner\", \"schema_version\": 2, \"seat_relation\": \"actor\", \"target_seat\": null}, \"source\": \"$source\"}]}}").expect("valid corpus json");
        let s9 = parse_choose_option_spec(6, &n9).expect("parse_choose_option_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "choose_option", &n9).expect("dispatch"), Some(W8Bulk2922Spec::ChooseOption(_))));
        let _ = s9;
        let n10: Value = serde_json::from_str("{\"condition\": {\"affected_player_relation\": \"any_player\"}, \"event\": \"draw\", \"handler_id\": \"replacement.draw.result.opponent_top_face_down_linked_play.v1\", \"modification\": {\"ability_pair\": \"ability-exile:f53ccbb4e78fdd9b6680cf9e\", \"operation\": \"exile_opponent_top_face_down_linked_play\"}, \"requires_complete_card_program\": true, \"schema_version\": 1}").expect("valid corpus json");
        let s10 = parse_replacement_draw_result_opponent_top_face_down_linked_play_v1_spec(6, &n10).expect("parse_replacement_draw_result_opponent_top_face_down_linked_play_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "replacement.draw.result.opponent_top_face_down_linked_play.v1", &n10).expect("dispatch"), Some(W8Bulk2922Spec::ReplacementDrawResultOpponentTopFaceDownLinkedPlayV1(_))));
        let _ = s10;
    }

    #[test]
    fn parses_group_11_to_15() {
        let n11: Value = serde_json::from_str("{\"aftermath\": [{\"fixed_amount\": 0, \"kind\": \"gain_life\", \"per_prevented\": 1, \"player\": \"$controller\"}], \"damage_kind\": \"any\", \"duration\": \"until_end_of_turn\", \"mode\": \"all\", \"op\": \"create_damage_prevention_shield\", \"scope\": {\"excluded_source_ref\": null, \"excluded_target_ref\": null, \"source_characteristics_all\": [\"creature\"], \"source_characteristics_any\": [], \"source_characteristics_none\": [], \"source_colors_any\": [], \"source_colors_none\": [], \"source_controller_relation\": \"any\", \"source_ref\": null, \"target_characteristics_all\": [], \"target_characteristics_any\": [], \"target_characteristics_none\": [], \"target_controller_relation\": \"any\", \"target_kinds\": [], \"target_ref\": null}, \"source\": \"$source\", \"subject\": \"*\"}").expect("valid corpus json");
        let s11 = parse_create_damage_prevention_shield_spec(6, &n11).expect("parse_create_damage_prevention_shield_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "create_damage_prevention_shield", &n11).expect("dispatch"), Some(W8Bulk2922Spec::CreateDamagePreventionShield(_))));
        let _ = s11;
        let n12: Value = serde_json::from_str("{\"controller\": \"$controller\", \"copy_spec\": {\"cleanup\": \"none\", \"creation_origin\": \"embalm\", \"exception\": {\"add_ability_fragments\": [], \"add_card_types\": [], \"add_keywords\": [], \"add_subtypes\": [\"zombie\"], \"colors\": [\"W\"], \"creature_subtypes\": null, \"power\": null, \"remove_legendary\": false, \"remove_mana_cost\": true, \"schema_version\": 2, \"toughness\": null}, \"keyword_duration\": \"zone_object\", \"origin\": \"source\", \"schema_version\": 2, \"temporary_keywords\": []}, \"op\": \"create_token\", \"quantity\": 1}").expect("valid corpus json");
        let s12 = parse_create_token_spec(6, &n12).expect("parse_create_token_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "create_token", &n12).expect("dispatch"), Some(W8Bulk2922Spec::CreateToken(_))));
        let _ = s12;
        let n13: Value = serde_json::from_str("{\"amount\": {\"coefficient\": 1, \"kind\": \"cast_x_effect_amount\", \"schema_version\": 1}, \"op\": \"announced_revealed_permanents\", \"player\": \"$controller\", \"schema_version\": 1}").expect("valid corpus json");
        let s13 = parse_announced_revealed_permanents_spec(6, &n13).expect("parse_announced_revealed_permanents_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "announced_revealed_permanents", &n13).expect("dispatch"), Some(W8Bulk2922Spec::AnnouncedRevealedPermanents(_))));
        let _ = s13;
        let n14: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"charge\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid corpus json");
        let s14 = parse_place_counters_2_spec(6, &n14).expect("parse_place_counters_2_spec");
        let _ = s14;
        let n15: Value = serde_json::from_str("{\"amount\": 1, \"op\": \"lose_life\", \"player\": {\"kind\": \"occurrence_controller_information\", \"schema_version\": 1}}").expect("valid corpus json");
        let s15 = parse_lose_life_spec(6, &n15).expect("parse_lose_life_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "lose_life", &n15).expect("dispatch"), Some(W8Bulk2922Spec::LoseLife(_))));
        let _ = s15;
    }

    #[test]
    fn parses_group_16_to_20() {
        let n16: Value = serde_json::from_str("{\"kind\": \"fight\", \"op\": \"creature_power_damage\", \"source\": \"$source\", \"source_lki\": \"$context.creature_power_damage_source_lki\", \"target\": \"$target.0\", \"target_must_be_creature\": true}").expect("valid corpus json");
        let s16 = parse_creature_power_damage_spec(6, &n16).expect("parse_creature_power_damage_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "creature_power_damage", &n16).expect("dispatch"), Some(W8Bulk2922Spec::CreaturePowerDamage(_))));
        let _ = s16;
        let n17: Value = serde_json::from_str("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 1, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 1, \"U\": 1, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}").expect("valid corpus json");
        let s17 = parse_offer_optional_mana_payment_spec(6, &n17).expect("parse_offer_optional_mana_payment_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "offer_optional_mana_payment", &n17).expect("dispatch"), Some(W8Bulk2922Spec::OfferOptionalManaPayment(_))));
        let _ = s17;
        let n18: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid corpus json");
        let s18 = parse_place_counters_3_spec(6, &n18).expect("parse_place_counters_3_spec");
        let _ = s18;
        let n19: Value = serde_json::from_str("{\"op\": \"offer_optional_mana_payment\", \"payment\": {\"amount\": 1, \"kind\": \"mana\", \"predicate\": null, \"requirements\": {\"B\": 0, \"C\": 0, \"G\": 1, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"schema_version\": 2}, \"player\": \"$controller\", \"schema_version\": 3, \"source\": \"$source.zone_object\"}").expect("valid corpus json");
        let s19 = parse_offer_optional_mana_payment_2_spec(6, &n19).expect("parse_offer_optional_mana_payment_2_spec");
        let _ = s19;
        let n20: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("valid corpus json");
        let s20 = parse_destroy_spec(6, &n20).expect("parse_destroy_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "destroy", &n20).expect("dispatch"), Some(W8Bulk2922Spec::Destroy(_))));
        let _ = s20;
    }

    #[test]
    fn parses_group_21_to_25() {
        let n21: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"return_graveyard_card_to_owner_hand\"}").expect("valid corpus json");
        let s21 = parse_return_graveyard_card_to_owner_hand_spec(6, &n21).expect("parse_return_graveyard_card_to_owner_hand_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "return_graveyard_card_to_owner_hand", &n21).expect("dispatch"), Some(W8Bulk2922Spec::ReturnGraveyardCardToOwnerHand(_))));
        let _ = s21;
        let n22: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"B\"], \"literal_token_name_version\": 1, \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Zombie Druid\"}, \"controller\": \"$controller\", \"name\": \"Zombie Druid Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid corpus json");
        let s22 = parse_create_token_2_spec(6, &n22).expect("parse_create_token_2_spec");
        let _ = s22;
        let n23: Value = serde_json::from_str("{\"event\": \"combat.declaration\", \"fragment\": {\"kind\": \"declaration_restriction\", \"value\": {\"applies_when_condition\": true, \"condition\": null, \"count\": 1, \"declarations\": [\"attack\"], \"includes_planeswalkers\": false, \"matching\": {\"additional_stats\": [], \"colors_any\": [\"B\", \"G\"], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"mode\": \"minimum_matching_selections\", \"opposing\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"option_relation\": null, \"scope\": \"self\", \"subject\": {\"additional_stats\": [], \"colors_any\": [], \"colors_none\": [], \"enchanted\": null, \"goaded\": null, \"has_any_counter\": null, \"keywords_any\": [], \"keywords_none\": [], \"stat\": null, \"subtypes_any\": [], \"subtypes_none\": [], \"supertypes_any\": [], \"supertypes_none\": [], \"tapped\": null, \"token\": null, \"types_any\": [], \"types_none\": []}, \"template_id\": \"intrinsic-matching-companion-minimum-v1\"}}, \"handler_id\": \"ability.static.declaration-restriction.v1\", \"schema_version\": 1}").expect("valid corpus json");
        let s23 = parse_ability_static_declaration_restriction_v1_spec(6, &n23).expect("parse_ability_static_declaration_restriction_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "ability.static.declaration-restriction.v1", &n23).expect("dispatch"), Some(W8Bulk2922Spec::AbilityStaticDeclarationRestrictionV1(_))));
        let _ = s23;
        let n24: Value = serde_json::from_str("{\"amount\": 3, \"card\": \"$target.0\", \"counter\": \"+1/+1\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid corpus json");
        let s24 = parse_place_counters_4_spec(6, &n24).expect("parse_place_counters_4_spec");
        let _ = s24;
        let n25: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"return_graveyard_card_to_owner_hand\"}").expect("valid corpus json");
        let s25 = parse_return_graveyard_card_to_owner_hand_2_spec(6, &n25).expect("parse_return_graveyard_card_to_owner_hand_2_spec");
        let _ = s25;
    }

    #[test]
    fn parses_group_26_to_30() {
        let n26: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"destroy\"}").expect("valid corpus json");
        let s26 = parse_destroy_2_spec(6, &n26).expect("parse_destroy_2_spec");
        let _ = s26;
        let n27: Value = serde_json::from_str("{\"count\": 2, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid corpus json");
        let s27 = parse_draw_spec(6, &n27).expect("parse_draw_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "draw", &n27).expect("dispatch"), Some(W8Bulk2922Spec::Draw(_))));
        let _ = s27;
        let n28: Value = serde_json::from_str("{\"count\": {\"binding_id\": null, \"characteristic\": null, \"coefficient\": 1, \"counter_name\": \"+1/+1\", \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"source_characteristic\", \"schema_version\": 2}, \"op\": \"draw\", \"player\": \"$context.player\", \"private\": true, \"upkeep_source_counter_draw\": 1}").expect("valid corpus json");
        let s28 = parse_draw_2_spec(6, &n28).expect("parse_draw_2_spec");
        let _ = s28;
        let n29: Value = serde_json::from_str("{\"cards\": \"$targets\", \"maximum_targets\": 3, \"op\": \"destroy_targets\"}").expect("valid corpus json");
        let s29 = parse_destroy_targets_spec(6, &n29).expect("parse_destroy_targets_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "destroy_targets", &n29).expect("dispatch"), Some(W8Bulk2922Spec::DestroyTargets(_))));
        let _ = s29;
        let n30: Value = serde_json::from_str("{\"amount\": 1, \"card\": \"$source.zone_object\", \"counter\": \"charge\", \"note_paid_mana_type\": \"$context.paid_mana_type_to_note\", \"op\": \"place_counters\", \"source\": \"$source\"}").expect("valid corpus json");
        let s30 = parse_place_counters_5_spec(6, &n30).expect("parse_place_counters_5_spec");
        let _ = s30;
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31: Value = serde_json::from_str("{\"count\": 3, \"op\": \"mill\", \"player\": \"$controller\"}").expect("valid corpus json");
        let s31 = parse_mill_spec(6, &n31).expect("parse_mill_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "mill", &n31).expect("dispatch"), Some(W8Bulk2922Spec::Mill(_))));
        let _ = s31;
        let n32: Value = serde_json::from_str("{\"count\": 1, \"op\": \"draw\", \"player\": \"$controller\", \"private\": true}").expect("valid corpus json");
        let s32 = parse_draw_3_spec(6, &n32).expect("parse_draw_3_spec");
        let _ = s32;
        let n33: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Human Soldier\"}, \"controller\": \"$controller\", \"name\": \"Human Soldier Token\", \"op\": \"create_token\", \"quantity\": 2}").expect("valid corpus json");
        let s33 = parse_create_token_3_spec(6, &n33).expect("parse_create_token_3_spec");
        let _ = s33;
        let n34: Value = serde_json::from_str("{\"controller\": \"$controller\", \"next_cast_copy\": {\"copies\": 1, \"maximum_mana_value\": null, \"schema_version\": 1, \"scope\": \"any\"}, \"op\": \"delayed_trigger\"}").expect("valid corpus json");
        let s34 = parse_delayed_trigger_spec(6, &n34).expect("parse_delayed_trigger_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "delayed_trigger", &n34).expect("dispatch"), Some(W8Bulk2922Spec::DelayedTrigger(_))));
        let _ = s34;
        let n35: Value = serde_json::from_str("{\"count\": {\"divisor\": 2, \"kind\": \"half_quantity\", \"rounding\": \"down\", \"schema_version\": 1}, \"op\": \"mill\", \"player\": \"$target.0\"}").expect("valid corpus json");
        let s35 = parse_mill_2_spec(6, &n35).expect("parse_mill_2_spec");
        let _ = s35;
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36: Value = serde_json::from_str("{\"body\": {\"condition\": {\"exclude_source\": false, \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"target_controller\": \"source_controller\"}, \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.anthem.fixed-query.v2\", \"modifier\": {\"power\": 2, \"toughness\": 2}, \"schema_version\": 2}, \"designation\": \"creature_type\", \"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.chosen-designation.v1\", \"schema_version\": 1}").expect("valid corpus json");
        let s36 = parse_continuous_characteristics_chosen_designation_v1_spec(6, &n36).expect("parse_continuous_characteristics_chosen_designation_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "continuous.characteristics.chosen-designation.v1", &n36).expect("dispatch"), Some(W8Bulk2922Spec::ContinuousCharacteristicsChosenDesignationV1(_))));
        let _ = s36;
        let n37: Value = serde_json::from_str("{\"op\": \"choose_damage_source\", \"prompt\": \"Choose the source whose damage will be prevented.\", \"shield\": {\"duration\": \"until_end_of_turn\", \"mode\": \"next_instance\", \"op\": \"create_damage_prevention_shield\", \"source\": \"$source\", \"subject\": \"*\"}, \"source_predicate\": {\"colors_all\": [], \"colors_any\": [\"B\"], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\", \"command\", \"exile\", \"graveyard\", \"stack\"]}}").expect("valid corpus json");
        let s37 = parse_choose_damage_source_spec(6, &n37).expect("parse_choose_damage_source_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "choose_damage_source", &n37).expect("dispatch"), Some(W8Bulk2922Spec::ChooseDamageSource(_))));
        let _ = s37;
        let n38: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab2\", \"choices\": [{\"another\": true, \"card_type\": null, \"count\": 1, \"kind\": \"tap\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": \"$source\", \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": false, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"cost_text\": \"{T}, Tap an untapped creature you control\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 1, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Tap an untapped creature you control: Add one mana of any color.\", \"sacrifice_source\": false, \"tap_source\": true}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}").expect("valid corpus json");
        let s38 = parse_ability_activated_mana_selected_cost_v3_spec(6, &n38).expect("parse_ability_activated_mana_selected_cost_v3_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "ability.activated.mana.selected-cost.v3", &n38).expect("dispatch"), Some(W8Bulk2922Spec::AbilityActivatedManaSelectedCostV3(_))));
        let _ = s38;
        let n39: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"modify_stats_until_end_of_turn\", \"power\": -4, \"toughness\": -4}").expect("valid corpus json");
        let s39 = parse_modify_stats_until_end_of_turn_spec(6, &n39).expect("parse_modify_stats_until_end_of_turn_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "modify_stats_until_end_of_turn", &n39).expect("dispatch"), Some(W8Bulk2922Spec::ModifyStatsUntilEndOfTurn(_))));
        let _ = s39;
        let n40: Value = serde_json::from_str("{\"base_power\": null, \"base_toughness\": null, \"card\": \"$source.zone_object\", \"keywords\": [], \"op\": \"apply_source_characteristics_until_end_of_turn\", \"power\": 1, \"set_card_types\": null, \"set_colors\": null, \"set_subtypes\": null, \"toughness\": 1}").expect("valid corpus json");
        let s40 = parse_apply_source_characteristics_until_end_of_turn_2_spec(6, &n40).expect("parse_apply_source_characteristics_until_end_of_turn_2_spec");
        let _ = s40;
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41: Value = serde_json::from_str("{\"characteristics\": {\"ability_fragments\": [{\"kind\": \"query_power_toughness_definition\", \"value\": {\"define_power\": true, \"define_toughness\": true, \"quantity\": {\"counter_name\": null, \"exclude_attached_object\": false, \"exclude_source\": false, \"query\": {\"colors_all\": [], \"colors_any\": [], \"controller\": null, \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": null, \"owner\": null, \"subtypes_all\": [\"spirit\"], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"schema_version\": 1, \"scope\": \"controller_zone\"}, \"schema_version\": 1}}], \"colors\": [\"W\"], \"literal_token_name_version\": 1, \"power\": \"*\", \"toughness\": \"*\", \"type_line\": \"Token Creature — Spirit Cleric\"}, \"controller\": \"$controller\", \"name\": \"Spirit Cleric Token\", \"op\": \"create_token\", \"quantity\": 1}").expect("valid corpus json");
        let s41 = parse_create_token_4_spec(6, &n41).expect("parse_create_token_4_spec");
        let _ = s41;
        let n42: Value = serde_json::from_str("{\"fixed_combats_after_main\": 3, \"op\": \"delayed_trigger\"}").expect("valid corpus json");
        let s42 = parse_delayed_trigger_2_spec(6, &n42).expect("parse_delayed_trigger_2_spec");
        let _ = s42;
        let n43: Value = serde_json::from_str("{\"card\": \"$target.0\", \"op\": \"regenerate\"}").expect("valid corpus json");
        let s43 = parse_regenerate_spec(6, &n43).expect("parse_regenerate_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "regenerate", &n43).expect("dispatch"), Some(W8Bulk2922Spec::Regenerate(_))));
        let _ = s43;
        let n44: Value = serde_json::from_str("{\"ability\": {\"costs\": {\"ability_id\": \"ab1\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 1, \"kind\": \"sacrifice_one\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"predicate_union\": {\"predicates\": [{\"colors_all\": [\"B\"], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}, {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [], \"supertypes_all\": [], \"tapped\": null, \"token\": null, \"types_all\": [\"artifact\", \"creature\"], \"types_any\": [], \"zones\": [\"battlefield\"]}], \"schema_version\": 2}, \"zone\": \"battlefield\"}], \"cost_text\": \"{T}, Sacrifice a black or artifact creature\", \"effect_text\": \"Add an amount of {B} equal to the sacrificed creature's mana value.\", \"life_payment\": 0, \"line_index\": 0, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"{T}, Sacrifice a black or artifact creature: Add an amount of {B} equal to the sacrificed creature's mana value.\", \"sacrifice_source\": false, \"tap_source\": true}, \"output\": {\"amount\": {\"binding_id\": null, \"characteristic\": \"mana_value\", \"coefficient\": 1, \"history_fact\": null, \"kind\": \"scalar_effect_amount\", \"origin\": \"paid_sacrifice_mana_value\", \"schema_version\": 12}, \"colors\": [\"B\"], \"kind\": \"public_quantity_mana\", \"restriction\": null, \"schema_version\": 3, \"selection\": \"fixed\"}}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.public-quantity.v1\", \"schema_version\": 1}").expect("valid corpus json");
        let s44 = parse_ability_activated_mana_public_quantity_v1_spec(6, &n44).expect("parse_ability_activated_mana_public_quantity_v1_spec");
        assert!(matches!(dispatch_w8_bulk_2_9_22(6, "ability.activated.mana.public-quantity.v1", &n44).expect("dispatch"), Some(W8Bulk2922Spec::AbilityActivatedManaPublicQuantityV1(_))));
        let _ = s44;
        let n45: Value = serde_json::from_str("{\"ability\": {\"ability_id\": \"ab3\", \"choices\": [{\"another\": false, \"card_type\": null, \"count\": 2, \"kind\": \"tap\", \"predicate\": {\"colors_all\": [], \"colors_any\": [], \"controller\": \"$actor\", \"exclude_ref\": null, \"excluded_types\": [], \"include_phased_out\": false, \"keywords_all\": [], \"known_to_actor\": true, \"owner\": null, \"subtypes_all\": [\"food\"], \"supertypes_all\": [], \"tapped\": false, \"token\": null, \"types_all\": [], \"types_any\": [], \"zones\": [\"battlefield\"]}, \"zone\": \"battlefield\"}], \"cost_text\": \"Tap two untapped Foods you control\", \"effect_text\": \"Add one mana of any color.\", \"life_payment\": 0, \"line_index\": 2, \"mana_cost\": {\"B\": 0, \"C\": 0, \"G\": 0, \"GENERIC\": 0, \"R\": 0, \"U\": 0, \"W\": 0}, \"modes\": [{\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 1}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 1, \"W\": 0}}, {\"bundle\": {\"B\": 1, \"C\": 0, \"G\": 0, \"R\": 0, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 0, \"R\": 1, \"U\": 0, \"W\": 0}}, {\"bundle\": {\"B\": 0, \"C\": 0, \"G\": 1, \"R\": 0, \"U\": 0, \"W\": 0}}], \"oracle_line\": \"Tap two untapped Foods you control: Add one mana of any color.\", \"sacrifice_source\": false, \"tap_source\": false}, \"event\": \"activate\", \"handler_id\": \"ability.activated.mana.selected-cost.v3\", \"schema_version\": 3}").expect("valid corpus json");
        let s45 = parse_ability_activated_mana_selected_cost_v3_2_spec(6, &n45).expect("parse_ability_activated_mana_selected_cost_v3_2_spec");
        let _ = s45;
    }

    #[test]
    fn rejects_old_schema_extra_missing_keys_and_wrong_tag() {
        let valid: Value = serde_json::from_str("{\"event\": \"characteristics.evaluate\", \"handler_id\": \"continuous.characteristics.fixed-public-state.v1\", \"modifier\": {\"add_abilities\": [\"Flying\"], \"power\": 3, \"toughness\": 0}, \"schema_version\": 1, \"source_condition\": {\"amount\": 1, \"counter_name\": null, \"fact\": \"controller_completed_a_dungeon\", \"fact_parameter\": null, \"kind\": \"public_fact_at_least\", \"predicate\": null, \"quantity\": null, \"schema_version\": 4}, \"target\": {\"exclude_source\": false, \"kind\": \"source\", \"predicate\": null, \"target_controller\": null, \"types_all\": []}}").expect("valid corpus json");
        assert!(parse_continuous_characteristics_fixed_public_state_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_2_9_22(5, "continuous.characteristics.fixed-public-state.v1", &valid).is_err());
        let mut extra = valid.clone();
        extra.as_object_mut().expect("object").insert("__unexpected".to_string(), Value::Bool(true));
        assert!(parse_continuous_characteristics_fixed_public_state_v1_spec(6, &extra).is_err());
        let mut missing = valid.clone();
        missing.as_object_mut().expect("object").remove("event");
        assert!(parse_continuous_characteristics_fixed_public_state_v1_spec(6, &missing).is_err());
        let mut wrong_tag = valid.clone();
        wrong_tag.as_object_mut().expect("object").insert("handler_id".to_string(), Value::String("__wrong_tag".to_string()));
        assert!(parse_continuous_characteristics_fixed_public_state_v1_spec(6, &wrong_tag).is_err());
        assert!(dispatch_w8_bulk_2_9_22(6, "__nonexistent_key", &valid).expect("ok none").is_none());
    }
}
