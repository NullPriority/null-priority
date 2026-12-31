//! W8_HOOKLIST:
//! Additive Wave 8X-7 zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 25)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `4` or `5`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_07_bulk_2_9_25.json`).
//!
//! Covered families (45 total):
//!  1. `apply_source_characteristics_until_end_of_turn` (4337f35b-baab-4640-9e1c-05f61c49bbdd) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//!  2. `destroy_all` (4339f621-8502-4433-a37a-654591ca1b43) -> `DestroyAllSpec`
//!  3. `resolve_stack_counter_followup` (43402a6c-9fba-4a80-90b3-14bac05c574b) -> `ResolveStackCounterFollowupSpec`
//!  4. `self_zone_move` (4344abeb-47ab-4638-b50f-dd502f14c1af) -> `SelfZoneMoveSpec`
//!  5. `cast_x_nonland_entry` (4345c359-b9d6-43c8-997f-e00746e6e318) -> `CastXNonlandEntrySpec`
//!  6. `offer_optional_effect` (434e58f4-4237-454f-a2d0-61885c9aafaa) -> `OfferOptionalEffectSpec`
//!  7. `connive` (436501ca-0998-43fc-975f-87c2d34caab3) -> `ConniveSpec`
//!  8. `destroy` (43654381-c55c-4d6d-abfd-12932ceb5a4a) -> `DestroySpec`
//!  9. `continuous.characteristics.conditional-creature-type-removal.v1` (43674fdf-496f-42dc-8a0a-5c42a7c7d910) -> `ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec`
//! 10. `untap` (4369adc8-d8e0-4d51-b2a9-7e4a8dfd9f8f) -> `UntapSpec`
//! 11. `destroy_targets` (436b5989-9b8c-4e03-a82e-046837c891ca) -> `DestroyTargetsSpec`
//! 12. `choose_myriad_token_destinations` (4371d5bc-1760-477b-822e-6d4999fb0a6b) -> `ChooseMyriadTokenDestinationsSpec`
//! 13. `draw` (4372205f-45e6-49c7-b1fd-13a41e20d4de) -> `DrawSpec`
//! 14. `ability.activated.self-zone-move.v1` (4374b6b1-e691-4823-802d-8de8530aa461) -> `AbilityActivatedSelfZoneMoveV1Spec`
//! 15. `public_library_piles` (437b2dab-15e0-4b9a-a204-58622d37a3b3) -> `PublicLibraryPilesSpec`
//! 16. `activation.catalog.pinned.v1` (4380df08-7be4-48ca-9783-d644fd2ea27d) -> `ActivationCatalogPinnedV1Spec`
//! 17. `move_if_in_zone` (438be2fa-5f8d-42ff-894a-671ba4221196) -> `MoveIfInZoneSpec`
//! 18. `regenerate` (4390e251-e154-4ef8-9929-0c78aa2c8f10) -> `RegenerateSpec`
//! 19. `fixed_hand_inspection` (43975c07-103c-4664-b7e6-55bb29d85183) -> `FixedHandInspectionSpec`
//! 20. `ability.activated.mana.fixed-output.v1` (439de49b-1091-4688-9ffb-80a025df31c2) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 21. `ability.activated.mana.fixed-output.v1__43a86d36` (43a86d36-9653-4498-a533-8b30b919cdbf) -> `AbilityActivatedManaFixedOutputV143a86d36Spec`
//! 22. `offer_optional_mana_payment` (43abe1f3-7b92-411a-bf93-e158f949685c) -> `OfferOptionalManaPaymentSpec`
//! 23. `schedule_turn_skip` (43af5041-a4bd-4b61-b1a1-bdea916afc59) -> `ScheduleTurnSkipSpec`
//! 24. `gain_control` (43b5e462-d860-473d-828f-6c513fc7768a) -> `GainControlSpec`
//! 25. `activation.catalog.pinned.v1__43b8456a` (43b8456a-3333-4936-a09c-324327619c36) -> `ActivationCatalogPinnedV143b8456aSpec`
//! 26. `replacement.life.gain.multiplier.v1` (43c31a03-2bbd-49a6-8b78-c5f3cab04a07) -> `ReplacementLifeGainMultiplierV1Spec`
//! 27. `permission.cast.classic-flash-cleanup.v1` (43c88fcd-aac9-4741-8fd6-31ac81c5bb6f) -> `PermissionCastClassicFlashCleanupV1Spec`
//! 28. `damage_fixed_set` (43de944b-e630-45f0-bce4-c66803e8b5c1) -> `DamageFixedSetSpec`
//! 29. `modification.cast-cost.fixed-query.v1` (43f2969e-46eb-4fd4-8b2d-ff81aafcc24a) -> `ModificationCastCostFixedQueryV1Spec`
//! 30. `drain_opponent` (43f81514-e812-4e17-9b1a-704c136d8ffd) -> `DrainOpponentSpec`
//! 31. `put_self_counter_if_damaged_opponent_this_turn` (43f89524-4b22-4707-9aba-6eb4c01d75dc) -> `PutSelfCounterIfDamagedOpponentThisTurnSpec`
//! 32. `modification.cast-cost.targeted-fixed.v1` (43fb0f35-8eea-4344-9415-6ecb8aa46491) -> `ModificationCastCostTargetedFixedV1Spec`
//! 33. `offer_optional_mana_payment__43fbfeec` (43fbfeec-bcaf-48b8-befe-b7346fec5a3a) -> `OfferOptionalManaPayment43fbfeecSpec`
//! 34. `activation.catalog.pinned.v1__43fea418` (43fea418-db6f-4953-89d1-6873b2ca41a8) -> `ActivationCatalogPinnedV143fea418Spec`
//! 35. `replacement.token.quantity.v1` (43febbcd-ecbe-4edb-ad90-7fc6dc381d05) -> `ReplacementTokenQuantityV1Spec`
//! 36. `activation.catalog.pinned.v1__44074791` (44074791-da32-498b-879f-22192b94a9b0) -> `ActivationCatalogPinnedV144074791Spec`
//! 37. `return_graveyard_card_to_owner_hand` (44154004-e50e-45d1-bde0-ba6e3354067c) -> `ReturnGraveyardCardToOwnerHandSpec`
//! 38. `ability.static.query-characteristic-modifier.v1` (441b51b0-ecd0-466d-9ca8-e754eb563aec) -> `AbilityStaticQueryCharacteristicModifierV1Spec`
//! 39. `modify_stats_until_end_of_turn` (44570849-b2b0-47a8-9d77-f7c738896a0a) -> `ModifyStatsUntilEndOfTurnSpec`
//! 40. `offer_optional_effect__44594004` (44594004-52e7-4ce6-8eb0-61f72fd9c73b) -> `OfferOptionalEffect44594004Spec`
//! 41. `reanimate` (445ad01c-c899-424d-8666-ee7bb2a6e535) -> `ReanimateSpec`
//! 42. `reveal_until_library_selection` (446db5a4-21b0-44c1-b12b-d365313dd67a) -> `RevealUntilLibrarySelectionSpec`
//! 43. `damage_fixed_set__4475e9a7` (4475e9a7-4e94-4965-8e7e-211d40a98217) -> `DamageFixedSet4475e9a7Spec`
//! 44. `offer_optional_mana_payment__4477eeab` (4477eeab-a51a-4dc2-9c97-83f2551d8b54) -> `OfferOptionalManaPayment4477eeabSpec`
//! 45. `activation.catalog.pinned.v1__4478e843` (4478e843-fd25-4ad1-93f8-2dee605386fc) -> `ActivationCatalogPinnedV14478e843Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_25;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_25::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "destroy_all" => super::w8_bulk_2_9_25::parse_destroy_all_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_2_9_25::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "self_zone_move" => super::w8_bulk_2_9_25::parse_self_zone_move_spec(ctx.schema_version, node)
//!      - "cast_x_nonland_entry" => super::w8_bulk_2_9_25::parse_cast_x_nonland_entry_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_25::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "connive" => super::w8_bulk_2_9_25::parse_connive_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_25::parse_destroy_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.conditional-creature-type-removal.v1" => super::w8_bulk_2_9_25::parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_2_9_25::parse_untap_spec(ctx.schema_version, node)
//!      - "destroy_targets" => super::w8_bulk_2_9_25::parse_destroy_targets_spec(ctx.schema_version, node)
//!      - "choose_myriad_token_destinations" => super::w8_bulk_2_9_25::parse_choose_myriad_token_destinations_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_25::parse_draw_spec(ctx.schema_version, node)
//!      - "ability.activated.self-zone-move.v1" => super::w8_bulk_2_9_25::parse_ability_activated_self_zone_move_v1_spec(ctx.schema_version, node)
//!      - "public_library_piles" => super::w8_bulk_2_9_25::parse_public_library_piles_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_25::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "move_if_in_zone" => super::w8_bulk_2_9_25::parse_move_if_in_zone_spec(ctx.schema_version, node)
//!      - "regenerate" => super::w8_bulk_2_9_25::parse_regenerate_spec(ctx.schema_version, node)
//!      - "fixed_hand_inspection" => super::w8_bulk_2_9_25::parse_fixed_hand_inspection_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_25::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__43a86d36" => super::w8_bulk_2_9_25::parse_ability_activated_mana_fixed_output_v1_43a86d36_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_25::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "schedule_turn_skip" => super::w8_bulk_2_9_25::parse_schedule_turn_skip_spec(ctx.schema_version, node)
//!      - "gain_control" => super::w8_bulk_2_9_25::parse_gain_control_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__43b8456a" => super::w8_bulk_2_9_25::parse_activation_catalog_pinned_v1_43b8456a_spec(ctx.schema_version, node)
//!      - "replacement.life.gain.multiplier.v1" => super::w8_bulk_2_9_25::parse_replacement_life_gain_multiplier_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.classic-flash-cleanup.v1" => super::w8_bulk_2_9_25::parse_permission_cast_classic_flash_cleanup_v1_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_25::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.fixed-query.v1" => super::w8_bulk_2_9_25::parse_modification_cast_cost_fixed_query_v1_spec(ctx.schema_version, node)
//!      - "drain_opponent" => super::w8_bulk_2_9_25::parse_drain_opponent_spec(ctx.schema_version, node)
//!      - "put_self_counter_if_damaged_opponent_this_turn" => super::w8_bulk_2_9_25::parse_put_self_counter_if_damaged_opponent_this_turn_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.targeted-fixed.v1" => super::w8_bulk_2_9_25::parse_modification_cast_cost_targeted_fixed_v1_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment__43fbfeec" => super::w8_bulk_2_9_25::parse_offer_optional_mana_payment_43fbfeec_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__43fea418" => super::w8_bulk_2_9_25::parse_activation_catalog_pinned_v1_43fea418_spec(ctx.schema_version, node)
//!      - "replacement.token.quantity.v1" => super::w8_bulk_2_9_25::parse_replacement_token_quantity_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__44074791" => super::w8_bulk_2_9_25::parse_activation_catalog_pinned_v1_44074791_spec(ctx.schema_version, node)
//!      - "return_graveyard_card_to_owner_hand" => super::w8_bulk_2_9_25::parse_return_graveyard_card_to_owner_hand_spec(ctx.schema_version, node)
//!      - "ability.static.query-characteristic-modifier.v1" => super::w8_bulk_2_9_25::parse_ability_static_query_characteristic_modifier_v1_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_25::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "offer_optional_effect__44594004" => super::w8_bulk_2_9_25::parse_offer_optional_effect_44594004_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_2_9_25::parse_reanimate_spec(ctx.schema_version, node)
//!      - "reveal_until_library_selection" => super::w8_bulk_2_9_25::parse_reveal_until_library_selection_spec(ctx.schema_version, node)
//!      - "damage_fixed_set__4475e9a7" => super::w8_bulk_2_9_25::parse_damage_fixed_set_4475e9a7_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment__4477eeab" => super::w8_bulk_2_9_25::parse_offer_optional_mana_payment_4477eeab_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__4478e843" => super::w8_bulk_2_9_25::parse_activation_catalog_pinned_v1_4478e843_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_25_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_25_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_25_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} keys mismatch: expected {exp:?}, got {got:?}"
        )));
    }
    Ok(map)
}

fn parse_strict_typed<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    expected_keys: &[&str],
    expected_tag: (&str, &str),
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    let tag_val = map
        .get(expected_tag.0)
        .and_then(Value::as_str)
        .unwrap_or_default();
    if tag_val != expected_tag.1 {
        return Err(LoweringError::native(format!(
            "{label} expected {}={:?}, got {tag_val:?}",
            expected_tag.0, expected_tag.1
        )));
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const DESTROY_ALL_KEYS: &[&str] = &["op", "set", "source"];
const RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["followups", "op", "schema_version", "stack"];
const SELF_ZONE_MOVE_KEYS: &[&str] = &["destination", "fixed_source_sacrifice_version", "op", "origin", "source_form", "tapped"];
const CAST_X_NONLAND_ENTRY_KEYS: &[&str] = &["op", "player", "schema_version"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const CONNIVE_KEYS: &[&str] = &["card", "op", "player", "spec"];
const DESTROY_KEYS: &[&str] = &["card", "op"];
const CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const UNTAP_KEYS: &[&str] = &["card", "op"];
const DESTROY_TARGETS_KEYS: &[&str] = &["cards", "maximum_targets", "op", "target_roles"];
const CHOOSE_MYRIAD_TOKEN_DESTINATIONS_KEYS: &[&str] = &["copy_of", "copy_snapshot", "defending_player", "op", "player"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS: &[&str] = &["event", "handler_id", "move", "requires_complete_card_program", "schema_version"];
const PUBLIC_LIBRARY_PILES_KEYS: &[&str] = &["look_count", "op", "opponent_role", "player", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MOVE_IF_IN_ZONE_KEYS: &[&str] = &["card", "components", "composition", "destination", "event_hand_return_version", "expected_zone_change_counter", "from", "op", "owner"];
const REGENERATE_KEYS: &[&str] = &["card", "op"];
const FIXED_HAND_INSPECTION_KEYS: &[&str] = &["action", "inspection", "op", "player", "predicate", "target"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_43A86D36_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["effects", "op", "payment", "player", "schema_version"];
const SCHEDULE_TURN_SKIP_KEYS: &[&str] = &["op", "player", "spec"];
const GAIN_CONTROL_KEYS: &[&str] = &["card", "controller", "duration", "op", "source"];
const ACTIVATION_CATALOG_PINNED_V1_43B8456A_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_LIFE_GAIN_MULTIPLIER_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const DAMAGE_FIXED_SET_KEYS: &[&str] = &["op", "rolled_creature_damage_table", "source"];
const MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const DRAIN_OPPONENT_KEYS: &[&str] = &["amount", "op", "target"];
const PUT_SELF_COUNTER_IF_DAMAGED_OPPONENT_THIS_TURN_KEYS: &[&str] = &["end_step_damaged_opponent_counter", "end_step_damaged_opponent_counter_version", "op"];
const MODIFICATION_CAST_COST_TARGETED_FIXED_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_43FBFEEC_KEYS: &[&str] = &["op", "player", "schema_version", "source", "upkeep_graveyard_library_cost"];
const ACTIVATION_CATALOG_PINNED_V1_43FEA418_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REPLACEMENT_TOKEN_QUANTITY_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "multiplier", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_44074791_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS: &[&str] = &["card", "expected_zone_change_counter", "op", "schema_version"];
const ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const OFFER_OPTIONAL_EFFECT_44594004_KEYS: &[&str] = &["effects", "op", "player"];
const REANIMATE_KEYS: &[&str] = &["card", "controller", "followup", "op", "schema_version", "tapped"];
const REVEAL_UNTIL_LIBRARY_SELECTION_KEYS: &[&str] = &["entry_tapped", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];
const DAMAGE_FIXED_SET_4475E9A7_KEYS: &[&str] = &["amount", "op", "source", "target_and_controlled_creatures_version"];
const OFFER_OPTIONAL_MANA_PAYMENT_4477EEAB_KEYS: &[&str] = &["op", "payment", "player", "reflexive_program", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_4478E843_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `apply_source_characteristics_until_end_of_turn` (4337f35b-baab-4640-9e1c-05f61c49bbdd, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

//  2. `destroy_all` (4339f621-8502-4433-a37a-654591ca1b43, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_destroy_all_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroyAllSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_ALL_KEYS,
        ("op", "destroy_all"),
        "destroy_all",
    )
}

//  3. `resolve_stack_counter_followup` (43402a6c-9fba-4a80-90b3-14bac05c574b, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub followups: Value,
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

pub fn parse_resolve_stack_counter_followup_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS,
        ("op", "resolve_stack_counter_followup"),
        "resolve_stack_counter_followup",
    )
}

//  4. `self_zone_move` (4344abeb-47ab-4638-b50f-dd502f14c1af, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub fixed_source_sacrifice_version: i64,
    pub op: String,
    pub origin: String,
    pub source_form: String,
    pub tapped: bool,
}

pub fn parse_self_zone_move_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SelfZoneMoveSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SELF_ZONE_MOVE_KEYS,
        ("op", "self_zone_move"),
        "self_zone_move",
    )
}

//  5. `cast_x_nonland_entry` (4345c359-b9d6-43c8-997f-e00746e6e318, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastXNonlandEntrySpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_cast_x_nonland_entry_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastXNonlandEntrySpec> {
    parse_strict_typed(
        schema_version,
        value,
        CAST_X_NONLAND_ENTRY_KEYS,
        ("op", "cast_x_nonland_entry"),
        "cast_x_nonland_entry",
    )
}

//  6. `offer_optional_effect` (434e58f4-4237-454f-a2d0-61885c9aafaa, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

//  7. `connive` (436501ca-0998-43fc-975f-87c2d34caab3, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub card: String,
    pub op: String,
    pub player: String,
    pub spec: Value,
}

pub fn parse_connive_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ConniveSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CONNIVE_KEYS,
        ("op", "connive"),
        "connive",
    )
}

//  8. `destroy` (43654381-c55c-4d6d-abfd-12932ceb5a4a, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

pub fn parse_destroy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroySpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_KEYS,
        ("op", "destroy"),
        "destroy",
    )
}

//  9. `continuous.characteristics.conditional-creature-type-removal.v1` (43674fdf-496f-42dc-8a0a-5c42a7c7d910, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Value,
}

pub fn parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS,
        ("handler_id", "continuous.characteristics.conditional-creature-type-removal.v1"),
        "continuous.characteristics.conditional-creature-type-removal.v1",
    )
}

// 10. `untap` (4369adc8-d8e0-4d51-b2a9-7e4a8dfd9f8f, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_untap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UntapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        UNTAP_KEYS,
        ("op", "untap"),
        "untap",
    )
}

// 11. `destroy_targets` (436b5989-9b8c-4e03-a82e-046837c891ca, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetsSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
    pub target_roles: bool,
}

pub fn parse_destroy_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroyTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_TARGETS_KEYS,
        ("op", "destroy_targets"),
        "destroy_targets",
    )
}

// 12. `choose_myriad_token_destinations` (4371d5bc-1760-477b-822e-6d4999fb0a6b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseMyriadTokenDestinationsSpec {
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_myriad_token_destinations_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseMyriadTokenDestinationsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_MYRIAD_TOKEN_DESTINATIONS_KEYS,
        ("op", "choose_myriad_token_destinations"),
        "choose_myriad_token_destinations",
    )
}

// 13. `draw` (4372205f-45e6-49c7-b1fd-13a41e20d4de, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_KEYS,
        ("op", "draw"),
        "draw",
    )
}

// 14. `ability.activated.self-zone-move.v1` (4374b6b1-e691-4823-802d-8de8530aa461, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1Spec {
    pub event: String,
    pub handler_id: String,
    pub r#move: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_ability_activated_self_zone_move_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedSelfZoneMoveV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS,
        ("handler_id", "ability.activated.self-zone-move.v1"),
        "ability.activated.self-zone-move.v1",
    )
}

// 15. `public_library_piles` (437b2dab-15e0-4b9a-a204-58622d37a3b3, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicLibraryPilesSpec {
    pub look_count: i64,
    pub op: String,
    pub opponent_role: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_public_library_piles_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PublicLibraryPilesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PUBLIC_LIBRARY_PILES_KEYS,
        ("op", "public_library_piles"),
        "public_library_piles",
    )
}

// 16. `activation.catalog.pinned.v1` (4380df08-7be4-48ca-9783-d644fd2ea27d, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

// 17. `move_if_in_zone` (438be2fa-5f8d-42ff-894a-671ba4221196, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveIfInZoneSpec {
    pub card: String,
    pub components: String,
    pub composition: String,
    pub destination: String,
    pub event_hand_return_version: i64,
    pub expected_zone_change_counter: String,
    pub from: String,
    pub op: String,
    pub owner: String,
}

pub fn parse_move_if_in_zone_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveIfInZoneSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVE_IF_IN_ZONE_KEYS,
        ("op", "move_if_in_zone"),
        "move_if_in_zone",
    )
}

// 18. `regenerate` (4390e251-e154-4ef8-9929-0c78aa2c8f10, `ability:granted:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

pub fn parse_regenerate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RegenerateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REGENERATE_KEYS,
        ("op", "regenerate"),
        "regenerate",
    )
}

// 19. `fixed_hand_inspection` (43975c07-103c-4664-b7e6-55bb29d85183, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandInspectionSpec {
    pub action: String,
    pub inspection: String,
    pub op: String,
    pub player: String,
    pub predicate: Value,
    pub target: String,
}

pub fn parse_fixed_hand_inspection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedHandInspectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_HAND_INSPECTION_KEYS,
        ("op", "fixed_hand_inspection"),
        "fixed_hand_inspection",
    )
}

// 20. `ability.activated.mana.fixed-output.v1` (439de49b-1091-4688-9ffb-80a025df31c2, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 21. `ability.activated.mana.fixed-output.v1__43a86d36` (43a86d36-9653-4498-a533-8b30b919cdbf, `ability:granted:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV143a86d36Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_43a86d36_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV143a86d36Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_43A86D36_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__43a86d36",
    )
}

// 22. `offer_optional_mana_payment` (43abe1f3-7b92-411a-bf93-e158f949685c, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub effects: Value,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

// 23. `schedule_turn_skip` (43af5041-a4bd-4b61-b1a1-bdea916afc59, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnSkipSpec {
    pub op: String,
    pub player: String,
    pub spec: Value,
}

pub fn parse_schedule_turn_skip_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleTurnSkipSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SCHEDULE_TURN_SKIP_KEYS,
        ("op", "schedule_turn_skip"),
        "schedule_turn_skip",
    )
}

// 24. `gain_control` (43b5e462-d860-473d-828f-6c513fc7768a, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub source: String,
}

pub fn parse_gain_control_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GainControlSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GAIN_CONTROL_KEYS,
        ("op", "gain_control"),
        "gain_control",
    )
}

// 25. `activation.catalog.pinned.v1__43b8456a` (43b8456a-3333-4936-a09c-324327619c36, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV143b8456aSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_43b8456a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV143b8456aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_43B8456A_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__43b8456a",
    )
}

// 26. `replacement.life.gain.multiplier.v1` (43c31a03-2bbd-49a6-8b78-c5f3cab04a07, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementLifeGainMultiplierV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_replacement_life_gain_multiplier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementLifeGainMultiplierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_LIFE_GAIN_MULTIPLIER_V1_KEYS,
        ("handler_id", "replacement.life.gain.multiplier.v1"),
        "replacement.life.gain.multiplier.v1",
    )
}

// 27. `permission.cast.classic-flash-cleanup.v1` (43c88fcd-aac9-4741-8fd6-31ac81c5bb6f, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastClassicFlashCleanupV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: Value,
    pub schema_version: i64,
}

pub fn parse_permission_cast_classic_flash_cleanup_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastClassicFlashCleanupV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_KEYS,
        ("handler_id", "permission.cast.classic-flash-cleanup.v1"),
        "permission.cast.classic-flash-cleanup.v1",
    )
}

// 28. `damage_fixed_set` (43de944b-e630-45f0-bce4-c66803e8b5c1, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub op: String,
    pub rolled_creature_damage_table: i64,
    pub source: String,
}

pub fn parse_damage_fixed_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFixedSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_FIXED_SET_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set",
    )
}

// 29. `modification.cast-cost.fixed-query.v1` (43f2969e-46eb-4fd4-8b2d-ff81aafcc24a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_modification_cast_cost_fixed_query_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModificationCastCostFixedQueryV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_CAST_COST_FIXED_QUERY_V1_KEYS,
        ("handler_id", "modification.cast-cost.fixed-query.v1"),
        "modification.cast-cost.fixed-query.v1",
    )
}

// 30. `drain_opponent` (43f81514-e812-4e17-9b1a-704c136d8ffd, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrainOpponentSpec {
    pub amount: i64,
    pub op: String,
    pub target: String,
}

pub fn parse_drain_opponent_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrainOpponentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAIN_OPPONENT_KEYS,
        ("op", "drain_opponent"),
        "drain_opponent",
    )
}

// 31. `put_self_counter_if_damaged_opponent_this_turn` (43f89524-4b22-4707-9aba-6eb4c01d75dc, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutSelfCounterIfDamagedOpponentThisTurnSpec {
    pub end_step_damaged_opponent_counter: Value,
    pub end_step_damaged_opponent_counter_version: i64,
    pub op: String,
}

pub fn parse_put_self_counter_if_damaged_opponent_this_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PutSelfCounterIfDamagedOpponentThisTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PUT_SELF_COUNTER_IF_DAMAGED_OPPONENT_THIS_TURN_KEYS,
        ("op", "put_self_counter_if_damaged_opponent_this_turn"),
        "put_self_counter_if_damaged_opponent_this_turn",
    )
}

// 32. `modification.cast-cost.targeted-fixed.v1` (43fb0f35-8eea-4344-9415-6ecb8aa46491, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_CAST_COST_TARGETED_FIXED_V1_KEYS,
        ("handler_id", "modification.cast-cost.targeted-fixed.v1"),
        "modification.cast-cost.targeted-fixed.v1",
    )
}

// 33. `offer_optional_mana_payment__43fbfeec` (43fbfeec-bcaf-48b8-befe-b7346fec5a3a, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment43fbfeecSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub source: String,
    pub upkeep_graveyard_library_cost: Value,
}

pub fn parse_offer_optional_mana_payment_43fbfeec_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPayment43fbfeecSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_43FBFEEC_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment__43fbfeec",
    )
}

// 34. `activation.catalog.pinned.v1__43fea418` (43fea418-db6f-4953-89d1-6873b2ca41a8, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV143fea418Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_43fea418_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV143fea418Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_43FEA418_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__43fea418",
    )
}

// 35. `replacement.token.quantity.v1` (43febbcd-ecbe-4edb-ad90-7fc6dc381d05, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementTokenQuantityV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub multiplier: i64,
    pub schema_version: i64,
}

pub fn parse_replacement_token_quantity_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementTokenQuantityV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_TOKEN_QUANTITY_V1_KEYS,
        ("handler_id", "replacement.token.quantity.v1"),
        "replacement.token.quantity.v1",
    )
}

// 36. `activation.catalog.pinned.v1__44074791` (44074791-da32-498b-879f-22192b94a9b0, `ability:ab4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV144074791Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_44074791_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV144074791Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_44074791_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__44074791",
    )
}

// 37. `return_graveyard_card_to_owner_hand` (44154004-e50e-45d1-bde0-ba6e3354067c, `trigger:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub expected_zone_change_counter: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS,
        ("op", "return_graveyard_card_to_owner_hand"),
        "return_graveyard_card_to_owner_hand",
    )
}

// 38. `ability.static.query-characteristic-modifier.v1` (441b51b0-ecd0-466d-9ca8-e754eb563aec, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS,
        ("handler_id", "ability.static.query-characteristic-modifier.v1"),
        "ability.static.query-characteristic-modifier.v1",
    )
}

// 39. `modify_stats_until_end_of_turn` (44570849-b2b0-47a8-9d77-f7c738896a0a, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: Value,
    pub toughness: Value,
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFY_STATS_UNTIL_END_OF_TURN_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn",
    )
}

// 40. `offer_optional_effect__44594004` (44594004-52e7-4ce6-8eb0-61f72fd9c73b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffect44594004Spec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_44594004_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffect44594004Spec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_44594004_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect__44594004",
    )
}

// 41. `reanimate` (445ad01c-c899-424d-8666-ee7bb2a6e535, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub followup: Value,
    pub op: String,
    pub schema_version: i64,
    pub tapped: bool,
}

pub fn parse_reanimate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReanimateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REANIMATE_KEYS,
        ("op", "reanimate"),
        "reanimate",
    )
}

// 42. `reveal_until_library_selection` (446db5a4-21b0-44c1-b12b-d365313dd67a, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: i64,
}

pub fn parse_reveal_until_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REVEAL_UNTIL_LIBRARY_SELECTION_KEYS,
        ("op", "reveal_until_library_selection"),
        "reveal_until_library_selection",
    )
}

// 43. `damage_fixed_set__4475e9a7` (4475e9a7-4e94-4965-8e7e-211d40a98217, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet4475e9a7Spec {
    pub amount: Value,
    pub op: String,
    pub source: String,
    pub target_and_controlled_creatures_version: i64,
}

pub fn parse_damage_fixed_set_4475e9a7_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageFixedSet4475e9a7Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_FIXED_SET_4475E9A7_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set__4475e9a7",
    )
}

// 44. `offer_optional_mana_payment__4477eeab` (4477eeab-a51a-4dc2-9c97-83f2551d8b54, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment4477eeabSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_4477eeab_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPayment4477eeabSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_4477EEAB_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment__4477eeab",
    )
}

// 45. `activation.catalog.pinned.v1__4478e843` (4478e843-fd25-4ad1-93f8-2dee605386fc, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14478e843Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_4478e843_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV14478e843Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_4478E843_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__4478e843",
    )
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2925Spec {
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    DestroyAll(DestroyAllSpec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    SelfZoneMove(SelfZoneMoveSpec),
    CastXNonlandEntry(CastXNonlandEntrySpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    Connive(ConniveSpec),
    Destroy(DestroySpec),
    ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec),
    Untap(UntapSpec),
    DestroyTargets(DestroyTargetsSpec),
    ChooseMyriadTokenDestinations(ChooseMyriadTokenDestinationsSpec),
    Draw(DrawSpec),
    AbilityActivatedSelfZoneMoveV1(AbilityActivatedSelfZoneMoveV1Spec),
    PublicLibraryPiles(PublicLibraryPilesSpec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    MoveIfInZone(MoveIfInZoneSpec),
    Regenerate(RegenerateSpec),
    FixedHandInspection(FixedHandInspectionSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    AbilityActivatedManaFixedOutputV143a86d36(AbilityActivatedManaFixedOutputV143a86d36Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    ScheduleTurnSkip(ScheduleTurnSkipSpec),
    GainControl(GainControlSpec),
    ActivationCatalogPinnedV143b8456a(ActivationCatalogPinnedV143b8456aSpec),
    ReplacementLifeGainMultiplierV1(ReplacementLifeGainMultiplierV1Spec),
    PermissionCastClassicFlashCleanupV1(PermissionCastClassicFlashCleanupV1Spec),
    DamageFixedSet(DamageFixedSetSpec),
    ModificationCastCostFixedQueryV1(ModificationCastCostFixedQueryV1Spec),
    DrainOpponent(DrainOpponentSpec),
    PutSelfCounterIfDamagedOpponentThisTurn(PutSelfCounterIfDamagedOpponentThisTurnSpec),
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    OfferOptionalManaPayment43fbfeec(OfferOptionalManaPayment43fbfeecSpec),
    ActivationCatalogPinnedV143fea418(ActivationCatalogPinnedV143fea418Spec),
    ReplacementTokenQuantityV1(ReplacementTokenQuantityV1Spec),
    ActivationCatalogPinnedV144074791(ActivationCatalogPinnedV144074791Spec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    OfferOptionalEffect44594004(OfferOptionalEffect44594004Spec),
    Reanimate(ReanimateSpec),
    RevealUntilLibrarySelection(RevealUntilLibrarySelectionSpec),
    DamageFixedSet4475e9a7(DamageFixedSet4475e9a7Spec),
    OfferOptionalManaPayment4477eeab(OfferOptionalManaPayment4477eeabSpec),
    ActivationCatalogPinnedV14478e843(ActivationCatalogPinnedV14478e843Spec),
}

pub fn dispatch_w8_bulk_2_9_25(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2925Spec>> {
    require_schema_v6(schema_version, "dispatch_w8_bulk_2_9_25")?;
    match key {
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2925Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "destroy_all" => Ok(Some(W8Bulk2925Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?))),
        "resolve_stack_counter_followup" => Ok(Some(W8Bulk2925Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, value)?))),
        "self_zone_move" => Ok(Some(W8Bulk2925Spec::SelfZoneMove(parse_self_zone_move_spec(schema_version, value)?))),
        "cast_x_nonland_entry" => Ok(Some(W8Bulk2925Spec::CastXNonlandEntry(parse_cast_x_nonland_entry_spec(schema_version, value)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2925Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?))),
        "connive" => Ok(Some(W8Bulk2925Spec::Connive(parse_connive_spec(schema_version, value)?))),
        "destroy" => Ok(Some(W8Bulk2925Spec::Destroy(parse_destroy_spec(schema_version, value)?))),
        "continuous.characteristics.conditional-creature-type-removal.v1" => Ok(Some(W8Bulk2925Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version, value)?))),
        "untap" => Ok(Some(W8Bulk2925Spec::Untap(parse_untap_spec(schema_version, value)?))),
        "destroy_targets" => Ok(Some(W8Bulk2925Spec::DestroyTargets(parse_destroy_targets_spec(schema_version, value)?))),
        "choose_myriad_token_destinations" => Ok(Some(W8Bulk2925Spec::ChooseMyriadTokenDestinations(parse_choose_myriad_token_destinations_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2925Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "ability.activated.self-zone-move.v1" => Ok(Some(W8Bulk2925Spec::AbilityActivatedSelfZoneMoveV1(parse_ability_activated_self_zone_move_v1_spec(schema_version, value)?))),
        "public_library_piles" => Ok(Some(W8Bulk2925Spec::PublicLibraryPiles(parse_public_library_piles_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2925Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        "move_if_in_zone" => Ok(Some(W8Bulk2925Spec::MoveIfInZone(parse_move_if_in_zone_spec(schema_version, value)?))),
        "regenerate" => Ok(Some(W8Bulk2925Spec::Regenerate(parse_regenerate_spec(schema_version, value)?))),
        "fixed_hand_inspection" => Ok(Some(W8Bulk2925Spec::FixedHandInspection(parse_fixed_hand_inspection_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2925Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1__43a86d36" => Ok(Some(W8Bulk2925Spec::AbilityActivatedManaFixedOutputV143a86d36(parse_ability_activated_mana_fixed_output_v1_43a86d36_spec(schema_version, value)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2925Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?))),
        "schedule_turn_skip" => Ok(Some(W8Bulk2925Spec::ScheduleTurnSkip(parse_schedule_turn_skip_spec(schema_version, value)?))),
        "gain_control" => Ok(Some(W8Bulk2925Spec::GainControl(parse_gain_control_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__43b8456a" => Ok(Some(W8Bulk2925Spec::ActivationCatalogPinnedV143b8456a(parse_activation_catalog_pinned_v1_43b8456a_spec(schema_version, value)?))),
        "replacement.life.gain.multiplier.v1" => Ok(Some(W8Bulk2925Spec::ReplacementLifeGainMultiplierV1(parse_replacement_life_gain_multiplier_v1_spec(schema_version, value)?))),
        "permission.cast.classic-flash-cleanup.v1" => Ok(Some(W8Bulk2925Spec::PermissionCastClassicFlashCleanupV1(parse_permission_cast_classic_flash_cleanup_v1_spec(schema_version, value)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2925Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?))),
        "modification.cast-cost.fixed-query.v1" => Ok(Some(W8Bulk2925Spec::ModificationCastCostFixedQueryV1(parse_modification_cast_cost_fixed_query_v1_spec(schema_version, value)?))),
        "drain_opponent" => Ok(Some(W8Bulk2925Spec::DrainOpponent(parse_drain_opponent_spec(schema_version, value)?))),
        "put_self_counter_if_damaged_opponent_this_turn" => Ok(Some(W8Bulk2925Spec::PutSelfCounterIfDamagedOpponentThisTurn(parse_put_self_counter_if_damaged_opponent_this_turn_spec(schema_version, value)?))),
        "modification.cast-cost.targeted-fixed.v1" => Ok(Some(W8Bulk2925Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, value)?))),
        "offer_optional_mana_payment__43fbfeec" => Ok(Some(W8Bulk2925Spec::OfferOptionalManaPayment43fbfeec(parse_offer_optional_mana_payment_43fbfeec_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__43fea418" => Ok(Some(W8Bulk2925Spec::ActivationCatalogPinnedV143fea418(parse_activation_catalog_pinned_v1_43fea418_spec(schema_version, value)?))),
        "replacement.token.quantity.v1" => Ok(Some(W8Bulk2925Spec::ReplacementTokenQuantityV1(parse_replacement_token_quantity_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__44074791" => Ok(Some(W8Bulk2925Spec::ActivationCatalogPinnedV144074791(parse_activation_catalog_pinned_v1_44074791_spec(schema_version, value)?))),
        "return_graveyard_card_to_owner_hand" => Ok(Some(W8Bulk2925Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, value)?))),
        "ability.static.query-characteristic-modifier.v1" => Ok(Some(W8Bulk2925Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2925Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?))),
        "offer_optional_effect__44594004" => Ok(Some(W8Bulk2925Spec::OfferOptionalEffect44594004(parse_offer_optional_effect_44594004_spec(schema_version, value)?))),
        "reanimate" => Ok(Some(W8Bulk2925Spec::Reanimate(parse_reanimate_spec(schema_version, value)?))),
        "reveal_until_library_selection" => Ok(Some(W8Bulk2925Spec::RevealUntilLibrarySelection(parse_reveal_until_library_selection_spec(schema_version, value)?))),
        "damage_fixed_set__4475e9a7" => Ok(Some(W8Bulk2925Spec::DamageFixedSet4475e9a7(parse_damage_fixed_set_4475e9a7_spec(schema_version, value)?))),
        "offer_optional_mana_payment__4477eeab" => Ok(Some(W8Bulk2925Spec::OfferOptionalManaPayment4477eeab(parse_offer_optional_mana_payment_4477eeab_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__4478e843" => Ok(Some(W8Bulk2925Spec::ActivationCatalogPinnedV14478e843(parse_activation_catalog_pinned_v1_4478e843_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 total)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded sample JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let payload = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 5, "base_toughness": 3, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Soldier"], "keywords": ["Trample"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_25(0, "apply_source_characteristics_until_end_of_turn", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
        assert_eq!(dispatch_w8_bulk_2_9_25(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 5, "base_toughness": 3, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Soldier"], "keywords": ["Trample"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_missing_required_field() {
        let mut payload = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 5, "base_toughness": 3, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Soldier"], "keywords": ["Trample"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        payload.as_object_mut().unwrap().remove("card");
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 5, "base_toughness": 3, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Soldier"], "keywords": ["Trample"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        payload.as_object_mut().unwrap().insert("op".to_string(), json!("__wrong_tag__"));
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &payload).is_err());
        assert!(parse_apply_source_characteristics_until_end_of_turn_spec(6, &json!([1, 2, 3])).is_err());
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"protection_color": null, "settings": {"base_power": 5, "base_toughness": 3, "card_types": ["Creature"], "colors": null, "creature_subtypes": ["Soldier"], "keywords": ["Trample"], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 17}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"op": "destroy_all", "set": {"schema_version": 1, "scope": "equipment_on_creature", "selection_kind": "attached_permanent_destruction", "target_ref": "$target.0"}, "source": "$source"}"##);
        let spec = parse_destroy_all_spec(6, &p).expect("destroy_all");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "destroy_all", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::DestroyAll(spec));
        let p = sample_payload(r##"{"followups": [{"count": 4, "op": "mill", "player": "$target.current_controller.0"}], "op": "resolve_stack_counter_followup", "schema_version": 1, "stack": "$target.0"}"##);
        let spec = parse_resolve_stack_counter_followup_spec(6, &p).expect("resolve_stack_counter_followup");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "resolve_stack_counter_followup", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ResolveStackCounterFollowup(spec));
        let p = sample_payload(r##"{"destination": "graveyard", "fixed_source_sacrifice_version": 1, "op": "self_zone_move", "origin": "battlefield", "source_form": "permanent", "tapped": false}"##);
        let spec = parse_self_zone_move_spec(6, &p).expect("self_zone_move");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "self_zone_move", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::SelfZoneMove(spec));
        let p = sample_payload(r##"{"op": "cast_x_nonland_entry", "player": "$controller", "schema_version": 1}"##);
        let spec = parse_cast_x_nonland_entry_spec(6, &p).expect("cast_x_nonland_entry");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "cast_x_nonland_entry", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::CastXNonlandEntry(spec));
        let p = sample_payload(r##"{"effects": [{"delta": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "event_object_characteristic", "schema_version": 1}, "op": "life", "player": "$controller"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"card": "$source", "op": "connive", "player": "$source.connive_controller", "spec": {"count": 1, "schema_version": 1}}"##);
        let spec = parse_connive_spec(6, &p).expect("connive");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "connive", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Connive(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Destroy(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.conditional-creature-type-removal.v1", "schema_version": 1, "source_condition": {"amount": 4, "counter_name": null, "kind": "query_count_at_most", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": ["G"], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "reduction": "devotion", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}}"##);
        let spec = parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(6, &p).expect("continuous.characteristics.conditional-creature-type-removal.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "continuous.characteristics.conditional-creature-type-removal.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"card": "$source.zone_object", "op": "untap"}"##);
        let spec = parse_untap_spec(6, &p).expect("untap");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "untap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Untap(spec));
        let p = sample_payload(r##"{"cards": "$targets", "maximum_targets": 2, "op": "destroy_targets", "target_roles": true}"##);
        let spec = parse_destroy_targets_spec(6, &p).expect("destroy_targets");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "destroy_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::DestroyTargets(spec));
        let p = sample_payload(r##"{"copy_of": "$source", "copy_snapshot": "$context.myriad_copy_snapshot", "defending_player": "$context.defending_player", "op": "choose_myriad_token_destinations", "player": "$controller"}"##);
        let spec = parse_choose_myriad_token_destinations_spec(6, &p).expect("choose_myriad_token_destinations");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "choose_myriad_token_destinations", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ChooseMyriadTokenDestinations(spec));
        let p = sample_payload(r##"{"count": 4, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Draw(spec));
        let p = sample_payload(r##"{"event": "activate", "handler_id": "ability.activated.self-zone-move.v1", "move": {"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": null, "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{W}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Return this Aura to its owner's hand.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{W}: Return this Aura to its owner's hand.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "destination": "hand", "origin": "battlefield", "requires_complete_card_program": false, "schema_version": 1, "source_form": "aura", "tapped": false}, "requires_complete_card_program": false, "schema_version": 1}"##);
        let spec = parse_ability_activated_self_zone_move_v1_spec(6, &p).expect("ability.activated.self-zone-move.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "ability.activated.self-zone-move.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::AbilityActivatedSelfZoneMoveV1(spec));
        let p = sample_payload(r##"{"look_count": 5, "op": "public_library_piles", "opponent_role": "divider", "player": "$controller", "schema_version": 1}"##);
        let spec = parse_public_library_piles_spec(6, &p).expect("public_library_piles");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "public_library_piles", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::PublicLibraryPiles(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "4380df08-7be4-48ca-9783-d644fd2ea27d:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card, then discard a card. If you discarded an instant or sorcery card this way, each opponent loses 1 life and you gain 1 life.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Draw a card, then discard a card. If you discarded an instant or sorcery card this way, each opponent loses 1 life and you gain 1 life.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"card": "$context.card", "components": "$context.event_library_components", "composition": "$context.composition", "destination": "hand", "event_hand_return_version": 1, "expected_zone_change_counter": "$context.card_zone_change_counter", "from": "$context.to", "op": "move_if_in_zone", "owner": "$context.owner"}"##);
        let spec = parse_move_if_in_zone_spec(6, &p).expect("move_if_in_zone");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "move_if_in_zone", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::MoveIfInZone(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "op": "regenerate"}"##);
        let spec = parse_regenerate_spec(6, &p).expect("regenerate");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "regenerate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Regenerate(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"action": "discard", "inspection": "reveal", "op": "fixed_hand_inspection", "player": "$controller", "predicate": {"excluded_supertypes": [], "mana_value_max": null, "mana_value_min": null, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}}, "target": "$target.0"}"##);
        let spec = parse_fixed_hand_inspection_spec(6, &p).expect("fixed_hand_inspection");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "fixed_hand_inspection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::FixedHandInspection(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "public_query_count", "maximum": null, "minimum": 1, "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["swamp"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}}], "cost_text": "{T}", "effect_text": "Add {W} or {B}. Activate only if you control a Swamp.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {W} or {B}. Activate only if you control a Swamp.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "cost_text": "{T}", "effect_text": "Add two mana of any one color.", "life_payment": 0, "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add two mana of any one color.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_43a86d36_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__43a86d36");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "ability.activated.mana.fixed-output.v1__43a86d36", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::AbilityActivatedManaFixedOutputV143a86d36(spec));
        let p = sample_payload(r##"{"effects": [{"actor": "$controller", "count": 3, "hidden": true, "op": "choose_cards_apnap", "players": ["$context.defending_player"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"}], "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "source_sacrifice", "predicate": null, "requirements": null, "schema_version": 7, "source_ref": "$source.zone_object"}, "player": "$controller", "schema_version": 2}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"op": "schedule_turn_skip", "player": "$target.0", "spec": {"boundary": "combat", "count": 1, "scope": "this_turn"}}"##);
        let spec = parse_schedule_turn_skip_spec(6, &p).expect("schedule_turn_skip");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "schedule_turn_skip", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ScheduleTurnSkip(spec));
        let p = sample_payload(r##"{"card": "$target.0", "controller": "$controller", "duration": "zone_object", "op": "gain_control", "source": "$source"}"##);
        let spec = parse_gain_control_spec(6, &p).expect("gain_control");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "gain_control", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::GainControl(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "announced_x_symbols": 1, "builtin_semantic_key": "43b8456a-3333-4936-a09c-324327619c36:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{X}{B/G}, {T}, Sacrifice another creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Search your library for a creature card with mana value X or less, put it onto the battlefield, then shuffle. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_cost_options": [{"id": "complex-1", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 1, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-2", "life_payment": 0, "requirements": {"B": 1, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "schema_version": 1, "snow_payment": 0}], "mana_spend_restriction": null, "oracle_line": "{X}{B/G}, {T}, Sacrifice another creature: Search your library for a creature card with mana value X or less, put it onto the battlefield, then shuffle. Activate only as a sorcery.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_43b8456a_spec(6, &p).expect("activation.catalog.pinned.v1__43b8456a");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "activation.catalog.pinned.v1__43b8456a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ActivationCatalogPinnedV143b8456a(spec));
        let p = sample_payload(r##"{"condition": {"affected_player_relation": "source_controller"}, "event": "life.change", "handler_id": "replacement.life.gain.multiplier.v1", "modification": {"multiplier": 2}, "schema_version": 1}"##);
        let spec = parse_replacement_life_gain_multiplier_v1_spec(6, &p).expect("replacement.life.gain.multiplier.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "replacement.life.gain.multiplier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ReplacementLifeGainMultiplierV1(spec));
        let p = sample_payload(r##"{"event": "cast.permission", "handler_id": "permission.cast.classic-flash-cleanup.v1", "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"}, "schema_version": 1}"##);
        let spec = parse_permission_cast_classic_flash_cleanup_v1_spec(6, &p).expect("permission.cast.classic-flash-cleanup.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "permission.cast.classic-flash-cleanup.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::PermissionCastClassicFlashCleanupV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"op": "damage_fixed_set", "rolled_creature_damage_table": 1, "source": "$source"}"##);
        let spec = parse_damage_fixed_set_spec(6, &p).expect("damage_fixed_set");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "damage_fixed_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::DamageFixedSet(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.fixed-query.v1", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"B": 1}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": ["B"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 3}"##);
        let spec = parse_modification_cast_cost_fixed_query_v1_spec(6, &p).expect("modification.cast-cost.fixed-query.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "modification.cast-cost.fixed-query.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ModificationCastCostFixedQueryV1(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "drain_opponent", "target": "$target.0"}"##);
        let spec = parse_drain_opponent_spec(6, &p).expect("drain_opponent");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "drain_opponent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::DrainOpponent(spec));
        let p = sample_payload(r##"{"end_step_damaged_opponent_counter": {"amount": 1, "controller": "$controller", "counter_name": "+1/+1", "require_combat": false}, "end_step_damaged_opponent_counter_version": 1, "op": "put_self_counter_if_damaged_opponent_this_turn"}"##);
        let spec = parse_put_self_counter_if_damaged_opponent_this_turn_spec(6, &p).expect("put_self_counter_if_damaged_opponent_this_turn");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "put_self_counter_if_damaged_opponent_this_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::PutSelfCounterIfDamagedOpponentThisTurn(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"generic": -3, "schema_version": 2, "subject": "spell_target", "target_schema": {"categories": ["permanent"], "count": 1, "state_predicate": {"counter_name": null, "entered_this_turn": false, "minimum_counter_count": null, "tapped": true}, "types_any": ["creature"], "zones": ["battlefield"]}}, "schema_version": 1}"##);
        let spec = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &p).expect("modification.cast-cost.targeted-fixed.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "modification.cast-cost.targeted-fixed.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ModificationCastCostTargetedFixedV1(spec));
        let p = sample_payload(r##"{"op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 11, "source": "$source.zone_object", "upkeep_graveyard_library_cost": {"schema_version": 1, "unit_size": 2}}"##);
        let spec = parse_offer_optional_mana_payment_43fbfeec_spec(6, &p).expect("offer_optional_mana_payment__43fbfeec");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "offer_optional_mana_payment__43fbfeec", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::OfferOptionalManaPayment43fbfeec(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "43fea418-db6f-4953-89d1-6873b2ca41a8:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{R}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals damage equal to the number of Goblins that entered the battlefield under your control this turn to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{R}, {T}: This creature deals damage equal to the number of Goblins that entered the battlefield under your control this turn to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_43fea418_spec(6, &p).expect("activation.catalog.pinned.v1__43fea418");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "activation.catalog.pinned.v1__43fea418", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ActivationCatalogPinnedV143fea418(spec));
        let p = sample_payload(r##"{"condition": {"event_controller": "source_controller"}, "event": "token.create", "handler_id": "replacement.token.quantity.v1", "multiplier": 2, "schema_version": 1}"##);
        let spec = parse_replacement_token_quantity_v1_spec(6, &p).expect("replacement.token.quantity.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "replacement.token.quantity.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ReplacementTokenQuantityV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab4", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "44074791-da32-498b-879f-22192b94a9b0:ability:ab4", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{C}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Exile enchanted creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 3, "loyalty_delta": null, "mana": {"B": 0, "C": 1, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{C}: Exile enchanted creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_44074791_spec(6, &p).expect("activation.catalog.pinned.v1__44074791");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "activation.catalog.pinned.v1__44074791", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ActivationCatalogPinnedV144074791(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"card": "$context.card", "expected_zone_change_counter": "$context.card_zone_change_counter", "op": "return_graveyard_card_to_owner_hand", "schema_version": 2}"##);
        let spec = parse_return_graveyard_card_to_owner_hand_spec(6, &p).expect("return_graveyard_card_to_owner_hand");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "return_graveyard_card_to_owner_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ReturnGraveyardCardToOwnerHand(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_characteristic_modifier", "value": {"add_abilities": [], "calculation": "per_matching_object", "minimum_count": 0, "power": 1, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1, "toughness": 1}}, "handler_id": "ability.static.query-characteristic-modifier.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_characteristic_modifier_v1_spec(6, &p).expect("ability.static.query-characteristic-modifier.v1");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "ability.static.query-characteristic-modifier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::AbilityStaticQueryCharacteristicModifierV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "reduction": "distinct_basic_land_types", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}, "toughness": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "reduction": "distinct_basic_land_types", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"effects": [{"effects": [{"count": 1, "op": "draw", "player": "$controller", "private": true}], "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "discard", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": "$controller", "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "requirements": null, "schema_version": 8}, "player": "$controller", "schema_version": 2}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_44594004_spec(6, &p).expect("offer_optional_effect__44594004");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "offer_optional_effect__44594004", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::OfferOptionalEffect44594004(spec));
        let p = sample_payload(r##"{"card": "$target.0", "controller": "$controller", "followup": {"departure": "exile", "end_step": "next", "exile_on_leave": true, "haste_duration": "zone_object", "power_boost": 0}, "op": "reanimate", "schema_version": 5, "tapped": false}"##);
        let spec = parse_reanimate_spec(6, &p).expect("reanimate");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "reanimate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::Reanimate(spec));
        let p = sample_payload(r##"{"entry_tapped": true, "op": "reveal_until_library_selection", "player": "$controller", "predicate_groups": [[{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["land"], "zones": ["library"]}]], "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 1, "selected_destination": "battlefield", "selection": "matching", "stop_count": 1}"##);
        let spec = parse_reveal_until_library_selection_spec(6, &p).expect("reveal_until_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "reveal_until_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::RevealUntilLibrarySelection(spec));
        let p = sample_payload(r##"{"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "damage_fixed_set", "source": "$source", "target_and_controlled_creatures_version": 1}"##);
        let spec = parse_damage_fixed_set_4475e9a7_spec(6, &p).expect("damage_fixed_set__4475e9a7");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "damage_fixed_set__4475e9a7", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::DamageFixedSet4475e9a7(spec));
        let p = sample_payload(r##"{"op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "sacrifice", "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact"], "zones": ["battlefield"]}, "requirements": null, "schema_version": 2}, "player": "$controller", "reflexive_program": {"effects": [{"amount": 3, "op": "damage", "source": "$source", "target": "$target.0"}], "kind": "reflexive_trigger_program", "mechanic_ids": ["cr-120-damage", "cr-115-targets"], "schema_version": 1, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}}, "schema_version": 4}"##);
        let spec = parse_offer_optional_mana_payment_4477eeab_spec(6, &p).expect("offer_optional_mana_payment__4477eeab");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "offer_optional_mana_payment__4477eeab", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::OfferOptionalManaPayment4477eeab(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "4478e843-fd25-4ad1-93f8-2dee605386fc:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Regenerate target green creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{G}: Regenerate target green creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "colors_any": ["G"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_4478e843_spec(6, &p).expect("activation.catalog.pinned.v1__4478e843");
        let dispatched = dispatch_w8_bulk_2_9_25(6, "activation.catalog.pinned.v1__4478e843", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2925Spec::ActivationCatalogPinnedV14478e843(spec));
    }

}
