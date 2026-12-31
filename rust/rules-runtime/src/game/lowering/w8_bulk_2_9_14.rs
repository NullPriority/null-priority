//! W8_HOOKLIST:
//! Additive Wave 8V zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 14)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `e` or `f`,
//! sorted by `oracle_id` ascending, slice `[45:90]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8v_13_bulk_2_9_14.json`).
//!
//! Covered families (45 total):
//!  1. `activation.catalog.pinned.v1` (e0c00a74-bdf8-4fee-8042-42c5878e9e3c) -> `ActivationCatalogPinnedV1Spec`
//!  2. `create_token_then_counters` (e0c21b32-f672-4496-91ed-7b7f351eb539) -> `CreateTokenThenCountersSpec`
//!  3. `create_token` (e0cebb09-d10d-4b70-96be-82df0e5d52d3) -> `CreateTokenSpec`
//!  4. `gain_control_set` (e0d221da-16cd-4399-830f-eecc9a0912eb) -> `GainControlSetSpec`
//!  5. `replacement.zone.entry-designation.v1` (e0d78210-ba85-439f-bf1f-92ef80b6030d) -> `ReplacementZoneEntryDesignationV1Spec`
//!  6. `choose_objects` (e0de0121-6185-45c5-9d88-a415b07347e0) -> `ChooseObjectsSpec`
//!  7. `exchange_permanent_control` (e0eaa43f-1c46-4299-9ecd-5f4a32d292cd) -> `ExchangePermanentControlSpec`
//!  8. `mill` (e0f0f290-c83f-4d97-9f5d-786c7136b0d1) -> `MillSpec`
//!  9. `choose_cards_apnap` (e0f47fe2-9e97-400e-98c1-a80ca8be66f3) -> `ChooseCardsApnapSpec`
//! 10. `p2_b6_49_not_forgotten` (e0fa6d08-1808-4a29-b1e4-5cec9d31d798) -> `P2B649NotForgottenSpec`
//! 11. `continuous.characteristics.controller-experience.v1` (e100f9fc-b6fb-42ab-b9b3-796bede6804d) -> `ContinuousCharacteristicsControllerExperienceV1Spec`
//! 12. `exile_all` (e101b744-9175-4aa5-bf80-d6944359e538) -> `ExileAllSpec`
//! 13. `unearth` (e101edcd-34d8-4bcd-8ba6-d5941584f9fa) -> `UnearthSpec`
//! 14. `replacement.zone.entry-state.v1` (e103f422-85c0-43f8-8a2f-8b7863e503fa) -> `ReplacementZoneEntryStateV1Spec`
//! 15. `put_card_from_hand` (e1096a98-a631-43f5-97d8-325001d608b3) -> `PutCardFromHandSpec`
//! 16. `unearth__e1135564` (e1135564-ca93-4c5b-8686-cafdbaf0205e) -> `UnearthE1135564Spec`
//! 17. `activation.catalog.pinned.v1__e11591ee` (e11591ee-7074-488e-8d2f-f8c89e385a55) -> `ActivationCatalogPinnedV1E11591eeSpec`
//! 18. `damage_fixed_set` (e1169108-1bc8-42ca-a056-a9358fba10cb) -> `DamageFixedSetSpec`
//! 19. `activation.catalog.pinned.v1__e123fd7d` (e123fd7d-ace9-48a4-9510-eedcc837d8e8) -> `ActivationCatalogPinnedV1E123fd7dSpec`
//! 20. `ability.static.enchant.v1` (e12497ba-2c49-4609-befa-ebba828bedd6) -> `AbilityStaticEnchantV1Spec`
//! 21. `activation.catalog.pinned.v1__e12fb44a` (e12fb44a-524e-4603-a89c-fad8204fdb2b) -> `ActivationCatalogPinnedV1E12fb44aSpec`
//! 22. `ability.activated.mana.fixed-output.v1` (e13289e5-370b-435b-a38e-cf57c3078cec) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 23. `replacement.zone.self-entry-counter.v1` (e13c1703-1184-4a8c-9310-f11e4e673597) -> `ReplacementZoneSelfEntryCounterV1Spec`
//! 24. `create_token__e13d7600` (e13d7600-0924-42eb-9d65-aa18548624a7) -> `CreateTokenE13d7600Spec`
//! 25. `destroy_all` (e14ac0f3-00d5-4a95-990c-b7ea157bb87e) -> `DestroyAllSpec`
//! 26. `offer_optional_effect` (e154e612-4041-4fb7-903f-917588dbe58e) -> `OfferOptionalEffectSpec`
//! 27. `apply_source_characteristics_until_end_of_turn` (e15db59f-4477-4139-8e7e-741ab4584e7f) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 28. `p2_b2_06_showstopping_surprise` (e16cbcbd-b03a-404c-8d1e-0a05848181d9) -> `P2B206ShowstoppingSurpriseSpec`
//! 29. `continuous.characteristics.fixed-public-setting.v1` (e16e2199-d821-49fd-94a0-30ecebd8bd4c) -> `ContinuousCharacteristicsFixedPublicSettingV1Spec`
//! 30. `ability.static.query-power-toughness-definition.v1` (e1731049-9c1e-411f-86ae-5240c9010926) -> `AbilityStaticQueryPowerToughnessDefinitionV1Spec`
//! 31. `ability.trigger.training.v1` (e1733392-1402-458b-bbc7-673d733c731c) -> `AbilityTriggerTrainingV1Spec`
//! 32. `fixed_library_selection` (e17ea7eb-362e-4c61-97cd-537f3921bced) -> `FixedLibrarySelectionSpec`
//! 33. `regenerate` (e1899133-635d-46ff-b90d-6f8d46a1ffe1) -> `RegenerateSpec`
//! 34. `create_token__e190f086` (e190f086-ebee-447f-907f-7b37ec8824ac) -> `CreateTokenE190f086Spec`
//! 35. `resolve_stack_counter_followup` (e197104f-5382-4cb2-8afe-5ca0594629c2) -> `ResolveStackCounterFollowupSpec`
//! 36. `destroy_all__e1976b6c` (e1976b6c-7e43-4f4a-b082-f95495a1b260) -> `DestroyAllE1976b6cSpec`
//! 37. `casting.cost.splice.v1` (e19c0205-67e3-4e44-995b-751e18fdaafd) -> `CastingCostSpliceV1Spec`
//! 38. `replacement.zone.entry-state.v1__e19d5071` (e19d5071-4ea1-4883-b067-a21e553f96e0) -> `ReplacementZoneEntryStateV1E19d5071Spec`
//! 39. `activation.catalog.pinned.v1__e1a13723` (e1a13723-a6b1-4160-8eb5-f7a4860898a3) -> `ActivationCatalogPinnedV1E1a13723Spec`
//! 40. `damage` (e1a22f41-0543-4e85-8fb8-93c018b461aa) -> `DamageSpec`
//! 41. `casting.additional.paid-entry-copy.v1` (e1a2bd31-b800-47cd-8866-1b849a601b09) -> `CastingAdditionalPaidEntryCopyV1Spec`
//! 42. `replacement.zone.self-entry-counter.v1__e1a64bba` (e1a64bba-eaff-4f59-b85d-7df0b13e2e6b) -> `ReplacementZoneSelfEntryCounterV1E1a64bbaSpec`
//! 43. `activation.catalog.pinned.v1__e1afaef7` (e1afaef7-9fa3-4662-a95f-adfb0da9fd11) -> `ActivationCatalogPinnedV1E1afaef7Spec`
//! 44. `place_counters_on_targets` (e1b6cc44-41b6-43d0-9fe9-722cebb1c47b) -> `PlaceCountersOnTargetsSpec`
//! 45. `activation.price.zero-cycling-alt-cost.v1` (e1b8a89a-b308-4fc5-ada7-61de6e21b7f9) -> `ActivationPriceZeroCyclingAltCostV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_14;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "create_token_then_counters" => super::w8_bulk_2_9_14::parse_create_token_then_counters_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_14::parse_create_token_spec(ctx.schema_version, node)
//!      - "gain_control_set" => super::w8_bulk_2_9_14::parse_gain_control_set_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-designation.v1" => super::w8_bulk_2_9_14::parse_replacement_zone_entry_designation_v1_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_2_9_14::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "exchange_permanent_control" => super::w8_bulk_2_9_14::parse_exchange_permanent_control_spec(ctx.schema_version, node)
//!      - "mill" => super::w8_bulk_2_9_14::parse_mill_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_14::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "p2_b6_49_not_forgotten" => super::w8_bulk_2_9_14::parse_p2_b6_49_not_forgotten_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.controller-experience.v1" => super::w8_bulk_2_9_14::parse_continuous_characteristics_controller_experience_v1_spec(ctx.schema_version, node)
//!      - "exile_all" => super::w8_bulk_2_9_14::parse_exile_all_spec(ctx.schema_version, node)
//!      - "unearth" => super::w8_bulk_2_9_14::parse_unearth_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-state.v1" => super::w8_bulk_2_9_14::parse_replacement_zone_entry_state_v1_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_2_9_14::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "unearth__e1135564" => super::w8_bulk_2_9_14::parse_unearth_e1135564_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__e11591ee" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_e11591ee_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_14::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__e123fd7d" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_e123fd7d_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1" => super::w8_bulk_2_9_14::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__e12fb44a" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_e12fb44a_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_14::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.self-entry-counter.v1" => super::w8_bulk_2_9_14::parse_replacement_zone_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "create_token__e13d7600" => super::w8_bulk_2_9_14::parse_create_token_e13d7600_spec(ctx.schema_version, node)
//!      - "destroy_all" => super::w8_bulk_2_9_14::parse_destroy_all_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_14::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_14::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "p2_b2_06_showstopping_surprise" => super::w8_bulk_2_9_14::parse_p2_b2_06_showstopping_surprise_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-setting.v1" => super::w8_bulk_2_9_14::parse_continuous_characteristics_fixed_public_setting_v1_spec(ctx.schema_version, node)
//!      - "ability.static.query-power-toughness-definition.v1" => super::w8_bulk_2_9_14::parse_ability_static_query_power_toughness_definition_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.training.v1" => super::w8_bulk_2_9_14::parse_ability_trigger_training_v1_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_2_9_14::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "regenerate" => super::w8_bulk_2_9_14::parse_regenerate_spec(ctx.schema_version, node)
//!      - "create_token__e190f086" => super::w8_bulk_2_9_14::parse_create_token_e190f086_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_2_9_14::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "destroy_all__e1976b6c" => super::w8_bulk_2_9_14::parse_destroy_all_e1976b6c_spec(ctx.schema_version, node)
//!      - "casting.cost.splice.v1" => super::w8_bulk_2_9_14::parse_casting_cost_splice_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-state.v1__e19d5071" => super::w8_bulk_2_9_14::parse_replacement_zone_entry_state_v1_e19d5071_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__e1a13723" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_e1a13723_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_14::parse_damage_spec(ctx.schema_version, node)
//!      - "casting.additional.paid-entry-copy.v1" => super::w8_bulk_2_9_14::parse_casting_additional_paid_entry_copy_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.self-entry-counter.v1__e1a64bba" => super::w8_bulk_2_9_14::parse_replacement_zone_self_entry_counter_v1_e1a64bba_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__e1afaef7" => super::w8_bulk_2_9_14::parse_activation_catalog_pinned_v1_e1afaef7_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_2_9_14::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "activation.price.zero-cycling-alt-cost.v1" => super::w8_bulk_2_9_14::parse_activation_price_zero_cycling_alt_cost_v1_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_14_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_14_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_14_SCHEMA_VERSION}, got {schema_version}"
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
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CREATE_TOKEN_THEN_COUNTERS_KEYS: &[&str] = &["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const GAIN_CONTROL_SET_KEYS: &[&str] = &["controller", "duration", "op", "predicate", "source", "steps"];
const REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const CHOOSE_OBJECTS_KEYS: &[&str] = &["bounded_hand_cast", "op", "player"];
const EXCHANGE_PERMANENT_CONTROL_KEYS: &[&str] = &["left", "op", "right", "schema_version", "scope"];
const MILL_KEYS: &[&str] = &["count", "op", "scope"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"];
const P2_B6_49_NOT_FORGOTTEN_KEYS: &[&str] = &["op", "p2_b6_49_version", "player"];
const CONTINUOUS_CHARACTERISTICS_CONTROLLER_EXPERIENCE_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "scope"];
const EXILE_ALL_KEYS: &[&str] = &["airbend_selected_permanents", "cards", "op"];
const UNEARTH_KEYS: &[&str] = &["action", "op"];
const REPLACEMENT_ZONE_ENTRY_STATE_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "instruction", "schema_version", "source_relation", "subject"];
const PUT_CARD_FROM_HAND_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const UNEARTH_E1135564_KEYS: &[&str] = &["action", "op"];
const ACTIVATION_CATALOG_PINNED_V1_E11591EE_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DAMAGE_FIXED_SET_KEYS: &[&str] = &["amount", "fixed_target_role_damage", "op", "source"];
const ACTIVATION_CATALOG_PINNED_V1_E123FD7D_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_E12FB44A_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const CREATE_TOKEN_E13D7600_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const DESTROY_ALL_KEYS: &[&str] = &["followup", "op", "set", "source"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const P2_B2_06_SHOWSTOPPING_SURPRISE_KEYS: &[&str] = &["op", "p2_b2_06_version", "target"];
const CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];
const ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_TRIGGER_TRAINING_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["entry_tapped", "look_count", "mana_value_limit", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const REGENERATE_KEYS: &[&str] = &["card", "op"];
const CREATE_TOKEN_E190F086_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity", "token_cleanup"];
const RESOLVE_STACK_COUNTER_FOLLOWUP_KEYS: &[&str] = &["op", "result", "schema_version", "stack"];
const DESTROY_ALL_E1976B6C_KEYS: &[&str] = &["op", "set", "source"];
const CASTING_COST_SPLICE_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version", "splice"];
const REPLACEMENT_ZONE_ENTRY_STATE_V1_E19D5071_KEYS: &[&str] = &["condition", "event", "handler_id", "instruction", "schema_version", "source_relation", "subject"];
const ACTIVATION_CATALOG_PINNED_V1_E1A13723_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const CASTING_ADDITIONAL_PAID_ENTRY_COPY_V1_KEYS: &[&str] = &["event", "handler_id", "paid_copy", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_E1A64BBA_KEYS: &[&str] = &["amount", "counter_name", "event", "handler_id", "optional", "rule_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_E1AFAEF7_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const ACTIVATION_PRICE_ZERO_CYCLING_ALT_COST_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "schema_version", "threshold"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `activation.catalog.pinned.v1` (e0c00a74-bdf8-4fee-8042-42c5878e9e3c, `ability:ab2`)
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

//  2. `create_token_then_counters` (e0c21b32-f672-4496-91ed-7b7f351eb539, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenCountersSpec {
    pub amount: Value,
    pub controller: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub token: Value,
    pub token_mechanics: Value,
}

pub fn parse_create_token_then_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenThenCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_THEN_COUNTERS_KEYS,
        ("op", "create_token_then_counters"),
        "create_token_then_counters",
    )
}

//  3. `create_token` (e0cebb09-d10d-4b70-96be-82df0e5d52d3, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: Value,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

//  4. `gain_control_set` (e0d221da-16cd-4399-830f-eecc9a0912eb, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GainControlSetSpec {
    pub controller: String,
    pub duration: String,
    pub op: String,
    pub predicate: Value,
    pub source: String,
    pub steps: Value,
}

pub fn parse_gain_control_set_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<GainControlSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GAIN_CONTROL_SET_KEYS,
        ("op", "gain_control_set"),
        "gain_control_set",
    )
}

//  5. `replacement.zone.entry-designation.v1` (e0d78210-ba85-439f-bf1f-92ef80b6030d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_designation_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneEntryDesignationV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_KEYS,
        ("handler_id", "replacement.zone.entry-designation.v1"),
        "replacement.zone.entry-designation.v1",
    )
}

//  6. `choose_objects` (e0de0121-6185-45c5-9d88-a415b07347e0, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub bounded_hand_cast: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_choose_objects_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseObjectsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_OBJECTS_KEYS,
        ("op", "choose_objects"),
        "choose_objects",
    )
}

//  7. `exchange_permanent_control` (e0eaa43f-1c46-4299-9ecd-5f4a32d292cd, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExchangePermanentControlSpec {
    pub left: String,
    pub op: String,
    pub right: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_exchange_permanent_control_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExchangePermanentControlSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXCHANGE_PERMANENT_CONTROL_KEYS,
        ("op", "exchange_permanent_control"),
        "exchange_permanent_control",
    )
}

//  8. `mill` (e0f0f290-c83f-4d97-9f5d-786c7136b0d1, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: Value,
    pub op: String,
    pub scope: String,
}

pub fn parse_mill_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MillSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MILL_KEYS,
        ("op", "mill"),
        "mill",
    )
}

//  9. `choose_cards_apnap` (e0f47fe2-9e97-400e-98c1-a80ca8be66f3, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: String,
    pub predicate: Value,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CARDS_APNAP_KEYS,
        ("op", "choose_cards_apnap"),
        "choose_cards_apnap",
    )
}

// 10. `p2_b6_49_not_forgotten` (e0fa6d08-1808-4a29-b1e4-5cec9d31d798, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B649NotForgottenSpec {
    pub op: String,
    pub p2_b6_49_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_49_not_forgotten_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B649NotForgottenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        P2_B6_49_NOT_FORGOTTEN_KEYS,
        ("op", "p2_b6_49_not_forgotten"),
        "p2_b6_49_not_forgotten",
    )
}

// 11. `continuous.characteristics.controller-experience.v1` (e100f9fc-b6fb-42ab-b9b3-796bede6804d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsControllerExperienceV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_continuous_characteristics_controller_experience_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsControllerExperienceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_CONTROLLER_EXPERIENCE_V1_KEYS,
        ("handler_id", "continuous.characteristics.controller-experience.v1"),
        "continuous.characteristics.controller-experience.v1",
    )
}

// 12. `exile_all` (e101b744-9175-4aa5-bf80-d6944359e538, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllSpec {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub op: String,
}

pub fn parse_exile_all_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileAllSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_ALL_KEYS,
        ("op", "exile_all"),
        "exile_all",
    )
}

// 13. `unearth` (e101edcd-34d8-4bcd-8ba6-d5941584f9fa, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthSpec {
    pub action: String,
    pub op: String,
}

pub fn parse_unearth_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UnearthSpec> {
    parse_strict_typed(
        schema_version,
        value,
        UNEARTH_KEYS,
        ("op", "unearth"),
        "unearth",
    )
}

// 14. `replacement.zone.entry-state.v1` (e103f422-85c0-43f8-8a2f-8b7863e503fa, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryStateV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub instruction: Value,
    pub schema_version: i64,
    pub source_relation: String,
    pub subject: Value,
}

pub fn parse_replacement_zone_entry_state_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneEntryStateV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_ENTRY_STATE_V1_KEYS,
        ("handler_id", "replacement.zone.entry-state.v1"),
        "replacement.zone.entry-state.v1",
    )
}

// 15. `put_card_from_hand` (e1096a98-a631-43f5-97d8-325001d608b3, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpec {
    pub op: String,
    pub player: String,
    pub query: Value,
    pub tapped: bool,
}

pub fn parse_put_card_from_hand_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PutCardFromHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PUT_CARD_FROM_HAND_KEYS,
        ("op", "put_card_from_hand"),
        "put_card_from_hand",
    )
}

// 16. `unearth__e1135564` (e1135564-ca93-4c5b-8686-cafdbaf0205e, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthE1135564Spec {
    pub action: String,
    pub op: String,
}

pub fn parse_unearth_e1135564_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UnearthE1135564Spec> {
    parse_strict_typed(
        schema_version,
        value,
        UNEARTH_E1135564_KEYS,
        ("op", "unearth"),
        "unearth__e1135564",
    )
}

// 17. `activation.catalog.pinned.v1__e11591ee` (e11591ee-7074-488e-8d2f-f8c89e385a55, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1E11591eeSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_e11591ee_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1E11591eeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_E11591EE_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__e11591ee",
    )
}

// 18. `damage_fixed_set` (e1169108-1bc8-42ca-a056-a9358fba10cb, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_role_damage: Value,
    pub op: String,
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

// 19. `activation.catalog.pinned.v1__e123fd7d` (e123fd7d-ace9-48a4-9510-eedcc837d8e8, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1E123fd7dSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_e123fd7d_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1E123fd7dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_E123FD7D_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__e123fd7d",
    )
}

// 20. `ability.static.enchant.v1` (e12497ba-2c49-4609-befa-ebba828bedd6, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_ENCHANT_V1_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1",
    )
}

// 21. `activation.catalog.pinned.v1__e12fb44a` (e12fb44a-524e-4603-a89c-fad8204fdb2b, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1E12fb44aSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_e12fb44a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1E12fb44aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_E12FB44A_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__e12fb44a",
    )
}

// 22. `ability.activated.mana.fixed-output.v1` (e13289e5-370b-435b-a38e-cf57c3078cec, `ability:ab2`)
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

// 23. `replacement.zone.self-entry-counter.v1` (e13c1703-1184-4a8c-9310-f11e4e673597, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfEntryCounterV1Spec {
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub optional: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_self_entry_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneSelfEntryCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_KEYS,
        ("handler_id", "replacement.zone.self-entry-counter.v1"),
        "replacement.zone.self-entry-counter.v1",
    )
}

// 24. `create_token__e13d7600` (e13d7600-0924-42eb-9d65-aa18548624a7, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE13d7600Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_e13d7600_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenE13d7600Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_E13D7600_KEYS,
        ("op", "create_token"),
        "create_token__e13d7600",
    )
}

// 25. `destroy_all` (e14ac0f3-00d5-4a95-990c-b7ea157bb87e, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllSpec {
    pub followup: Value,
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

// 26. `offer_optional_effect` (e154e612-4041-4fb7-903f-917588dbe58e, `trigger:front:n1`)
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

// 27. `apply_source_characteristics_until_end_of_turn` (e15db59f-4477-4139-8e7e-741ab4584e7f, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: Value,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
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

// 28. `p2_b2_06_showstopping_surprise` (e16cbcbd-b03a-404c-8d1e-0a05848181d9, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B206ShowstoppingSurpriseSpec {
    pub op: String,
    pub p2_b2_06_version: i64,
    pub target: String,
}

pub fn parse_p2_b2_06_showstopping_surprise_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B206ShowstoppingSurpriseSpec> {
    parse_strict_typed(
        schema_version,
        value,
        P2_B2_06_SHOWSTOPPING_SURPRISE_KEYS,
        ("op", "p2_b2_06_showstopping_surprise"),
        "p2_b2_06_showstopping_surprise",
    )
}

// 29. `continuous.characteristics.fixed-public-setting.v1` (e16e2199-d821-49fd-94a0-30ecebd8bd4c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_setting_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedPublicSettingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_FIXED_PUBLIC_SETTING_V1_KEYS,
        ("handler_id", "continuous.characteristics.fixed-public-setting.v1"),
        "continuous.characteristics.fixed-public-setting.v1",
    )
}

// 30. `ability.static.query-power-toughness-definition.v1` (e1731049-9c1e-411f-86ae-5240c9010926, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_query_power_toughness_definition_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryPowerToughnessDefinitionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS,
        ("handler_id", "ability.static.query-power-toughness-definition.v1"),
        "ability.static.query-power-toughness-definition.v1",
    )
}

// 31. `ability.trigger.training.v1` (e1733392-1402-458b-bbc7-673d733c731c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerTrainingV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_training_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityTriggerTrainingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_TRIGGER_TRAINING_V1_KEYS,
        ("handler_id", "ability.trigger.training.v1"),
        "ability.trigger.training.v1",
    )
}

// 32. `fixed_library_selection` (e17ea7eb-362e-4c61-97cd-537f3921bced, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub look_count: i64,
    pub mana_value_limit: Value,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_LIBRARY_SELECTION_KEYS,
        ("op", "fixed_library_selection"),
        "fixed_library_selection",
    )
}

// 33. `regenerate` (e1899133-635d-46ff-b90d-6f8d46a1ffe1, `ability:ab2`)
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

// 34. `create_token__e190f086` (e190f086-ebee-447f-907f-7b37ec8824ac, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenE190f086Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub token_cleanup: Value,
}

pub fn parse_create_token_e190f086_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenE190f086Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_E190F086_KEYS,
        ("op", "create_token"),
        "create_token__e190f086",
    )
}

// 35. `resolve_stack_counter_followup` (e197104f-5382-4cb2-8afe-5ca0594629c2, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub op: String,
    pub result: String,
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

// 36. `destroy_all__e1976b6c` (e1976b6c-7e43-4f4a-b082-f95495a1b260, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyAllE1976b6cSpec {
    pub op: String,
    pub set: Value,
    pub source: String,
}

pub fn parse_destroy_all_e1976b6c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroyAllE1976b6cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_ALL_E1976B6C_KEYS,
        ("op", "destroy_all"),
        "destroy_all__e1976b6c",
    )
}

// 37. `casting.cost.splice.v1` (e19c0205-67e3-4e44-995b-751e18fdaafd, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostSpliceV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
    pub splice: Value,
}

pub fn parse_casting_cost_splice_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingCostSpliceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_COST_SPLICE_V1_KEYS,
        ("handler_id", "casting.cost.splice.v1"),
        "casting.cost.splice.v1",
    )
}

// 38. `replacement.zone.entry-state.v1__e19d5071` (e19d5071-4ea1-4883-b067-a21e553f96e0, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryStateV1E19d5071Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub instruction: Value,
    pub schema_version: i64,
    pub source_relation: String,
    pub subject: Value,
}

pub fn parse_replacement_zone_entry_state_v1_e19d5071_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneEntryStateV1E19d5071Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_ENTRY_STATE_V1_E19D5071_KEYS,
        ("handler_id", "replacement.zone.entry-state.v1"),
        "replacement.zone.entry-state.v1__e19d5071",
    )
}

// 39. `activation.catalog.pinned.v1__e1a13723` (e1a13723-a6b1-4160-8eb5-f7a4860898a3, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1E1a13723Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_e1a13723_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1E1a13723Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_E1A13723_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__e1a13723",
    )
}

// 40. `damage` (e1a22f41-0543-4e85-8fb8-93c018b461aa, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_KEYS,
        ("op", "damage"),
        "damage",
    )
}

// 41. `casting.additional.paid-entry-copy.v1` (e1a2bd31-b800-47cd-8866-1b849a601b09, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAdditionalPaidEntryCopyV1Spec {
    pub event: String,
    pub handler_id: String,
    pub paid_copy: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_additional_paid_entry_copy_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingAdditionalPaidEntryCopyV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_ADDITIONAL_PAID_ENTRY_COPY_V1_KEYS,
        ("handler_id", "casting.additional.paid-entry-copy.v1"),
        "casting.additional.paid-entry-copy.v1",
    )
}

// 42. `replacement.zone.self-entry-counter.v1__e1a64bba` (e1a64bba-eaff-4f59-b85d-7df0b13e2e6b, `ability:ab4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneSelfEntryCounterV1E1a64bbaSpec {
    pub amount: i64,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub optional: bool,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_self_entry_counter_v1_e1a64bba_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneSelfEntryCounterV1E1a64bbaSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_SELF_ENTRY_COUNTER_V1_E1A64BBA_KEYS,
        ("handler_id", "replacement.zone.self-entry-counter.v1"),
        "replacement.zone.self-entry-counter.v1__e1a64bba",
    )
}

// 43. `activation.catalog.pinned.v1__e1afaef7` (e1afaef7-9fa3-4662-a95f-adfb0da9fd11, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1E1afaef7Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_e1afaef7_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1E1afaef7Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_E1AFAEF7_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__e1afaef7",
    )
}

// 44. `place_counters_on_targets` (e1b6cc44-41b6-43d0-9fe9-722cebb1c47b, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_ON_TARGETS_KEYS,
        ("op", "place_counters_on_targets"),
        "place_counters_on_targets",
    )
}

// 45. `activation.price.zero-cycling-alt-cost.v1` (e1b8a89a-b308-4fc5-ada7-61de6e21b7f9, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPriceZeroCyclingAltCostV1Spec {
    pub condition: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub threshold: i64,
}

pub fn parse_activation_price_zero_cycling_alt_cost_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationPriceZeroCyclingAltCostV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_PRICE_ZERO_CYCLING_ALT_COST_V1_KEYS,
        ("handler_id", "activation.price.zero-cycling-alt-cost.v1"),
        "activation.price.zero-cycling-alt-cost.v1",
    )
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2914Spec {
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    CreateTokenThenCounters(CreateTokenThenCountersSpec),
    CreateToken(CreateTokenSpec),
    GainControlSet(GainControlSetSpec),
    ReplacementZoneEntryDesignationV1(ReplacementZoneEntryDesignationV1Spec),
    ChooseObjects(ChooseObjectsSpec),
    ExchangePermanentControl(ExchangePermanentControlSpec),
    Mill(MillSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    P2B649NotForgotten(P2B649NotForgottenSpec),
    ContinuousCharacteristicsControllerExperienceV1(ContinuousCharacteristicsControllerExperienceV1Spec),
    ExileAll(ExileAllSpec),
    Unearth(UnearthSpec),
    ReplacementZoneEntryStateV1(ReplacementZoneEntryStateV1Spec),
    PutCardFromHand(PutCardFromHandSpec),
    UnearthE1135564(UnearthE1135564Spec),
    ActivationCatalogPinnedV1E11591ee(ActivationCatalogPinnedV1E11591eeSpec),
    DamageFixedSet(DamageFixedSetSpec),
    ActivationCatalogPinnedV1E123fd7d(ActivationCatalogPinnedV1E123fd7dSpec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    ActivationCatalogPinnedV1E12fb44a(ActivationCatalogPinnedV1E12fb44aSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ReplacementZoneSelfEntryCounterV1(ReplacementZoneSelfEntryCounterV1Spec),
    CreateTokenE13d7600(CreateTokenE13d7600Spec),
    DestroyAll(DestroyAllSpec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    P2B206ShowstoppingSurprise(P2B206ShowstoppingSurpriseSpec),
    ContinuousCharacteristicsFixedPublicSettingV1(ContinuousCharacteristicsFixedPublicSettingV1Spec),
    AbilityStaticQueryPowerToughnessDefinitionV1(AbilityStaticQueryPowerToughnessDefinitionV1Spec),
    AbilityTriggerTrainingV1(AbilityTriggerTrainingV1Spec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    Regenerate(RegenerateSpec),
    CreateTokenE190f086(CreateTokenE190f086Spec),
    ResolveStackCounterFollowup(ResolveStackCounterFollowupSpec),
    DestroyAllE1976b6c(DestroyAllE1976b6cSpec),
    CastingCostSpliceV1(CastingCostSpliceV1Spec),
    ReplacementZoneEntryStateV1E19d5071(ReplacementZoneEntryStateV1E19d5071Spec),
    ActivationCatalogPinnedV1E1a13723(ActivationCatalogPinnedV1E1a13723Spec),
    Damage(DamageSpec),
    CastingAdditionalPaidEntryCopyV1(CastingAdditionalPaidEntryCopyV1Spec),
    ReplacementZoneSelfEntryCounterV1E1a64bba(ReplacementZoneSelfEntryCounterV1E1a64bbaSpec),
    ActivationCatalogPinnedV1E1afaef7(ActivationCatalogPinnedV1E1afaef7Spec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    ActivationPriceZeroCyclingAltCostV1(ActivationPriceZeroCyclingAltCostV1Spec),
}

pub fn dispatch_w8_bulk_2_9_14(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2914Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_14")?;
    match family_key {
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        "create_token_then_counters" => Ok(Some(W8Bulk2914Spec::CreateTokenThenCounters(parse_create_token_then_counters_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2914Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "gain_control_set" => Ok(Some(W8Bulk2914Spec::GainControlSet(parse_gain_control_set_spec(schema_version, value)?))),
        "replacement.zone.entry-designation.v1" => Ok(Some(W8Bulk2914Spec::ReplacementZoneEntryDesignationV1(parse_replacement_zone_entry_designation_v1_spec(schema_version, value)?))),
        "choose_objects" => Ok(Some(W8Bulk2914Spec::ChooseObjects(parse_choose_objects_spec(schema_version, value)?))),
        "exchange_permanent_control" => Ok(Some(W8Bulk2914Spec::ExchangePermanentControl(parse_exchange_permanent_control_spec(schema_version, value)?))),
        "mill" => Ok(Some(W8Bulk2914Spec::Mill(parse_mill_spec(schema_version, value)?))),
        "choose_cards_apnap" => Ok(Some(W8Bulk2914Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?))),
        "p2_b6_49_not_forgotten" => Ok(Some(W8Bulk2914Spec::P2B649NotForgotten(parse_p2_b6_49_not_forgotten_spec(schema_version, value)?))),
        "continuous.characteristics.controller-experience.v1" => Ok(Some(W8Bulk2914Spec::ContinuousCharacteristicsControllerExperienceV1(parse_continuous_characteristics_controller_experience_v1_spec(schema_version, value)?))),
        "exile_all" => Ok(Some(W8Bulk2914Spec::ExileAll(parse_exile_all_spec(schema_version, value)?))),
        "unearth" => Ok(Some(W8Bulk2914Spec::Unearth(parse_unearth_spec(schema_version, value)?))),
        "replacement.zone.entry-state.v1" => Ok(Some(W8Bulk2914Spec::ReplacementZoneEntryStateV1(parse_replacement_zone_entry_state_v1_spec(schema_version, value)?))),
        "put_card_from_hand" => Ok(Some(W8Bulk2914Spec::PutCardFromHand(parse_put_card_from_hand_spec(schema_version, value)?))),
        "unearth__e1135564" => Ok(Some(W8Bulk2914Spec::UnearthE1135564(parse_unearth_e1135564_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__e11591ee" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1E11591ee(parse_activation_catalog_pinned_v1_e11591ee_spec(schema_version, value)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2914Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__e123fd7d" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1E123fd7d(parse_activation_catalog_pinned_v1_e123fd7d_spec(schema_version, value)?))),
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2914Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__e12fb44a" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1E12fb44a(parse_activation_catalog_pinned_v1_e12fb44a_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2914Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "replacement.zone.self-entry-counter.v1" => Ok(Some(W8Bulk2914Spec::ReplacementZoneSelfEntryCounterV1(parse_replacement_zone_self_entry_counter_v1_spec(schema_version, value)?))),
        "create_token__e13d7600" => Ok(Some(W8Bulk2914Spec::CreateTokenE13d7600(parse_create_token_e13d7600_spec(schema_version, value)?))),
        "destroy_all" => Ok(Some(W8Bulk2914Spec::DestroyAll(parse_destroy_all_spec(schema_version, value)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2914Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2914Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "p2_b2_06_showstopping_surprise" => Ok(Some(W8Bulk2914Spec::P2B206ShowstoppingSurprise(parse_p2_b2_06_showstopping_surprise_spec(schema_version, value)?))),
        "continuous.characteristics.fixed-public-setting.v1" => Ok(Some(W8Bulk2914Spec::ContinuousCharacteristicsFixedPublicSettingV1(parse_continuous_characteristics_fixed_public_setting_v1_spec(schema_version, value)?))),
        "ability.static.query-power-toughness-definition.v1" => Ok(Some(W8Bulk2914Spec::AbilityStaticQueryPowerToughnessDefinitionV1(parse_ability_static_query_power_toughness_definition_v1_spec(schema_version, value)?))),
        "ability.trigger.training.v1" => Ok(Some(W8Bulk2914Spec::AbilityTriggerTrainingV1(parse_ability_trigger_training_v1_spec(schema_version, value)?))),
        "fixed_library_selection" => Ok(Some(W8Bulk2914Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, value)?))),
        "regenerate" => Ok(Some(W8Bulk2914Spec::Regenerate(parse_regenerate_spec(schema_version, value)?))),
        "create_token__e190f086" => Ok(Some(W8Bulk2914Spec::CreateTokenE190f086(parse_create_token_e190f086_spec(schema_version, value)?))),
        "resolve_stack_counter_followup" => Ok(Some(W8Bulk2914Spec::ResolveStackCounterFollowup(parse_resolve_stack_counter_followup_spec(schema_version, value)?))),
        "destroy_all__e1976b6c" => Ok(Some(W8Bulk2914Spec::DestroyAllE1976b6c(parse_destroy_all_e1976b6c_spec(schema_version, value)?))),
        "casting.cost.splice.v1" => Ok(Some(W8Bulk2914Spec::CastingCostSpliceV1(parse_casting_cost_splice_v1_spec(schema_version, value)?))),
        "replacement.zone.entry-state.v1__e19d5071" => Ok(Some(W8Bulk2914Spec::ReplacementZoneEntryStateV1E19d5071(parse_replacement_zone_entry_state_v1_e19d5071_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__e1a13723" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1E1a13723(parse_activation_catalog_pinned_v1_e1a13723_spec(schema_version, value)?))),
        "damage" => Ok(Some(W8Bulk2914Spec::Damage(parse_damage_spec(schema_version, value)?))),
        "casting.additional.paid-entry-copy.v1" => Ok(Some(W8Bulk2914Spec::CastingAdditionalPaidEntryCopyV1(parse_casting_additional_paid_entry_copy_v1_spec(schema_version, value)?))),
        "replacement.zone.self-entry-counter.v1__e1a64bba" => Ok(Some(W8Bulk2914Spec::ReplacementZoneSelfEntryCounterV1E1a64bba(parse_replacement_zone_self_entry_counter_v1_e1a64bba_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__e1afaef7" => Ok(Some(W8Bulk2914Spec::ActivationCatalogPinnedV1E1afaef7(parse_activation_catalog_pinned_v1_e1afaef7_spec(schema_version, value)?))),
        "place_counters_on_targets" => Ok(Some(W8Bulk2914Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?))),
        "activation.price.zero-cycling-alt-cost.v1" => Ok(Some(W8Bulk2914Spec::ActivationPriceZeroCyclingAltCostV1(parse_activation_price_zero_cycling_alt_cost_v1_spec(schema_version, value)?))),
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
        let payload = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "source_attacked_this_turn", "minimum": null}], "activation_limit": "once_per_turn", "boast": true, "builtin_semantic_key": "e0c00a74-bdf8-4fee-8042-42c5878e9e3c:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Sacrifice another creature or artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Boast — Sacrifice another creature or artifact: This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        assert!(parse_activation_catalog_pinned_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_14(0, "activation.catalog.pinned.v1", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "source_attacked_this_turn", "minimum": null}], "activation_limit": "once_per_turn", "boast": true, "builtin_semantic_key": "e0c00a74-bdf8-4fee-8042-42c5878e9e3c:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Sacrifice another creature or artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Boast — Sacrifice another creature or artifact: This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "source_attacked_this_turn", "minimum": null}], "activation_limit": "once_per_turn", "boast": true, "builtin_semantic_key": "e0c00a74-bdf8-4fee-8042-42c5878e9e3c:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Sacrifice another creature or artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Boast — Sacrifice another creature or artifact: This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_activation_catalog_pinned_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_14(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"card_type": null, "kind": "source_attacked_this_turn", "minimum": null}], "activation_limit": "once_per_turn", "boast": true, "builtin_semantic_key": "e0c00a74-bdf8-4fee-8042-42c5878e9e3c:ability:ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Sacrifice another creature or artifact", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Boast — Sacrifice another creature or artifact: This creature deals damage equal to 2 plus the sacrificed permanent's mana value to any target.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["player", "permanent"], "count": 1, "predicate": "damageable", "zones": ["player", "battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": "front:front:n1:x:3db0a0befc42f50bee7e7c4e", "coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}, "reduction": "object_count", "schema_version": 5, "scope": "controller_zone"}, "schema_version": 2}, "controller": "$controller", "op": "create_token_then_counters", "schema_version": 1, "source": "$source", "token": {"characteristics": {"colors": ["U", "G"], "literal_token_name_version": 1, "power": "0", "toughness": "0", "type_line": "Token Creature — Fractal"}, "controller": "$controller", "name": "Fractal Token", "op": "create_token", "quantity": 1}, "token_mechanics": ["cr-111-tokens"]}"##);
        let spec = parse_create_token_then_counters_spec(6, &p).expect("create_token_then_counters");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "create_token_then_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CreateTokenThenCounters(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Saproling"}, "controller": "$controller", "name": "Saproling Token", "op": "create_token", "quantity": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CreateToken(spec));
        let p = sample_payload(r##"{"controller": "$controller", "duration": "until_end_of_turn", "op": "gain_control_set", "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "source": "$source", "steps": ["gain_control", "untap", "haste"]}"##);
        let spec = parse_gain_control_set_spec(6, &p).expect("gain_control_set");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "gain_control_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::GainControlSet(spec));
        let p = sample_payload(r##"{"designation": "color", "event": "zone.change", "handler_id": "replacement.zone.entry-designation.v1", "schema_version": 1}"##);
        let spec = parse_replacement_zone_entry_designation_v1_spec(6, &p).expect("replacement.zone.entry-designation.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "replacement.zone.entry-designation.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ReplacementZoneEntryDesignationV1(spec));
        let p = sample_payload(r##"{"bounded_hand_cast": {"mana_value_limit": {"maximum": 2, "schema_version": 1}, "schema_version": 1}, "op": "choose_objects", "player": "$controller"}"##);
        let spec = parse_choose_objects_spec(6, &p).expect("choose_objects");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "choose_objects", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ChooseObjects(spec));
        let p = sample_payload(r##"{"left": "$target.0", "op": "exchange_permanent_control", "right": "$target.1", "schema_version": 1, "scope": "controller_and_opponent_land"}"##);
        let spec = parse_exchange_permanent_control_spec(6, &p).expect("exchange_permanent_control");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "exchange_permanent_control", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ExchangePermanentControl(spec));
        let p = sample_payload(r##"{"count": {"divisor": 2, "kind": "half_quantity", "rounding": "up", "schema_version": 1}, "op": "mill", "scope": "controller_opponents"}"##);
        let spec = parse_mill_spec(6, &p).expect("mill");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "mill", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::Mill(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": "opponents", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to exile.", "then": "exile", "zone": "hand"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ChooseCardsApnap(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"op": "p2_b6_49_not_forgotten", "p2_b6_49_version": 1, "player": "$controller"}"##);
        let spec = parse_p2_b6_49_not_forgotten_spec(6, &p).expect("p2_b6_49_not_forgotten");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "p2_b6_49_not_forgotten", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::P2B649NotForgotten(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.controller-experience.v1", "schema_version": 1, "scope": "source_power_toughness"}"##);
        let spec = parse_continuous_characteristics_controller_experience_v1_spec(6, &p).expect("continuous.characteristics.controller-experience.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "continuous.characteristics.controller-experience.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ContinuousCharacteristicsControllerExperienceV1(spec));
        let p = sample_payload(r##"{"airbend_selected_permanents": 4, "cards": "$targets", "op": "exile_all"}"##);
        let spec = parse_exile_all_spec(6, &p).expect("exile_all");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "exile_all", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ExileAll(spec));
        let p = sample_payload(r##"{"action": "return", "op": "unearth"}"##);
        let spec = parse_unearth_spec(6, &p).expect("unearth");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "unearth", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::Unearth(spec));
        let p = sample_payload(r##"{"condition": {"controlled_basic_types_any": [], "minimum_opponents": null}, "event": "zone.change", "handler_id": "replacement.zone.entry-state.v1", "instruction": {"optional_life": 0, "tapped": true}, "schema_version": 1, "source_relation": "affected_object", "subject": {"types_all": []}}"##);
        let spec = parse_replacement_zone_entry_state_v1_spec(6, &p).expect("replacement.zone.entry-state.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "replacement.zone.entry-state.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ReplacementZoneEntryStateV1(spec));
        let p = sample_payload(r##"{"op": "put_card_from_hand", "player": "$controller", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "tapped": false}"##);
        let spec = parse_put_card_from_hand_spec(6, &p).expect("put_card_from_hand");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "put_card_from_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::PutCardFromHand(spec));
        let p = sample_payload(r##"{"action": "return", "op": "unearth"}"##);
        let spec = parse_unearth_e1135564_spec(6, &p).expect("unearth__e1135564");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "unearth__e1135564", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::UnearthE1135564(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": "exhaust_once", "builtin_semantic_key": "e11591ee-7074-488e-8d2f-f8c89e385a55:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{5}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put two +1/+1 counters on this creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 5, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Exhaust — {5}: Put two +1/+1 counters on this creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_e11591ee_spec(6, &p).expect("activation.catalog.pinned.v1__e11591ee");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1__e11591ee", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1E11591ee(spec));
        let p = sample_payload(r##"{"amount": 4, "fixed_target_role_damage": {"amounts": [2, 2], "maximums": [1, 1], "minimums": [1, 1], "schema_version": 1}, "op": "damage_fixed_set", "source": "$source"}"##);
        let spec = parse_damage_fixed_set_spec(6, &p).expect("damage_fixed_set");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "damage_fixed_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::DamageFixedSet(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "e123fd7d-ace9-48a4-9510-eedcc837d8e8:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put a +1/+1 counter on each artifact creature and/or Vehicle you control.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Put a +1/+1 counter on each artifact creature and/or Vehicle you control.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_e123fd7d_spec(6, &p).expect("activation.catalog.pinned.v1__e123fd7d");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1__e123fd7d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1E123fd7d(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_spec(6, &p).expect("ability.static.enchant.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "ability.static.enchant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::AbilityStaticEnchantV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [{"condition": {"aggregate": {"characteristic": "power", "controller_relation": "source_controller", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "reduction": "distinct_count", "schema_version": 2}, "amount": 3, "counter_name": null, "kind": "public_power_aggregate_at_least", "schema_version": 9}, "kind": "fixed_public_state", "schema_version": 2}], "activation_limit": null, "builtin_semantic_key": "e12fb44a-524e-4603-a89c-fad8204fdb2b:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{5}{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target creature you control gets +3/+3 and gains trample until end of turn. Activate only if you control three or more creatures with different powers.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 5, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Coven — {5}{G}: Target creature you control gets +3/+3 and gains trample until end of turn. Activate only if you control three or more creatures with different powers.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller_relation": "you", "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_e12fb44a_spec(6, &p).expect("activation.catalog.pinned.v1__e12fb44a");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1__e12fb44a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1E12fb44a(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add {R}, {G}, or {W}.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}], "oracle_line": "{T}: Add {R}, {G}, or {W}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"amount": 1, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.self-entry-counter.v1", "optional": true, "rule_id": "702.98a", "schema_version": 1}"##);
        let spec = parse_replacement_zone_self_entry_counter_v1_spec(6, &p).expect("replacement.zone.self-entry-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "replacement.zone.self-entry-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ReplacementZoneSelfEntryCounterV1(spec));
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "controller": "$controller", "name": "Treasure Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_e13d7600_spec(6, &p).expect("create_token__e13d7600");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "create_token__e13d7600", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CreateTokenE13d7600(spec));
        let p = sample_payload(r##"{"followup": {"effect": {"delta": 1, "op": "life", "player": "$controller"}, "schema_version": 1, "scope": {"controller_relation": "any", "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}}, "op": "destroy_all", "set": {"controller_relation": "any", "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source"}"##);
        let spec = parse_destroy_all_spec(6, &p).expect("destroy_all");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "destroy_all", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::DestroyAll(spec));
        let p = sample_payload(r##"{"effects": [{"delta": 5, "op": "life", "player": "$controller"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 0}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"op": "p2_b2_06_showstopping_surprise", "p2_b2_06_version": 1, "target": "$target.0"}"##);
        let spec = parse_p2_b2_06_showstopping_surprise_spec(6, &p).expect("p2_b2_06_showstopping_surprise");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "p2_b2_06_showstopping_surprise", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::P2B206ShowstoppingSurprise(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-setting.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": true, "toughness": 0, "type_operations": []}, "schema_version": 1, "target": {"controller": null, "exclude_source": false, "kind": "attached", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}}}"##);
        let spec = parse_continuous_characteristics_fixed_public_setting_v1_spec(6, &p).expect("continuous.characteristics.fixed-public-setting.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "continuous.characteristics.fixed-public-setting.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ContinuousCharacteristicsFixedPublicSettingV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_power_toughness_definition", "value": {"define_power": true, "define_toughness": true, "power_adjustment": 0, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "reduction": "distinct_card_types", "schema_version": 2, "scope": "all_zones"}, "schema_version": 2, "toughness_adjustment": 1}}, "handler_id": "ability.static.query-power-toughness-definition.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_power_toughness_definition_v1_spec(6, &p).expect("ability.static.query-power-toughness-definition.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "ability.static.query-power-toughness-definition.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::AbilityStaticQueryPowerToughnessDefinitionV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "combat_keyword_trigger", "value": {"amount": 1, "kind": "training", "schema_version": 1}}, "handler_id": "ability.trigger.training.v1", "schema_version": 1}"##);
        let spec = parse_ability_trigger_training_v1_spec(6, &p).expect("ability.trigger.training.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "ability.trigger.training.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::AbilityTriggerTrainingV1(spec));
        let p = sample_payload(r##"{"entry_tapped": false, "look_count": 7, "mana_value_limit": null, "maximum": 2, "minimum": 0, "op": "fixed_library_selection", "player": "$controller", "predicate_groups": [[{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["planeswalker"], "zones": ["library"]}]], "public_reveal": false, "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 3, "selected_destination": "battlefield", "selected_reveal": false, "selection_policy": "up_to_matching"}"##);
        let spec = parse_fixed_library_selection_spec(6, &p).expect("fixed_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "fixed_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::FixedLibrarySelection(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "regenerate"}"##);
        let spec = parse_regenerate_spec(6, &p).expect("regenerate");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "regenerate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::Regenerate(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["R"], "keywords": ["Trample", "Haste"], "literal_token_name_version": 1, "power": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "toughness": "1", "type_line": "Token Creature — Elemental"}, "controller": "$controller", "name": "Elemental Token", "op": "create_token", "quantity": 1, "token_cleanup": {"action": "sacrifice", "kind": "created_token_cleanup", "schema_version": 1, "timing": "next_end_step"}}"##);
        let spec = parse_create_token_e190f086_spec(6, &p).expect("create_token__e190f086");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "create_token__e190f086", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CreateTokenE190f086(spec));
        let p = sample_payload(r##"{"op": "resolve_stack_counter_followup", "result": "hand_cast", "schema_version": 3, "stack": "$target.0"}"##);
        let spec = parse_resolve_stack_counter_followup_spec(6, &p).expect("resolve_stack_counter_followup");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "resolve_stack_counter_followup", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ResolveStackCounterFollowup(spec));
        let p = sample_payload(r##"{"op": "destroy_all", "set": {"controller_relation": "any", "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source"}"##);
        let spec = parse_destroy_all_e1976b6c_spec(6, &p).expect("destroy_all__e1976b6c");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "destroy_all__e1976b6c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::DestroyAllE1976b6c(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.cost.splice.v1", "requires_complete_card_program": true, "schema_version": 1, "splice": {"mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "quality": "arcane", "schema_version": 1, "zone_change": null}}"##);
        let spec = parse_casting_cost_splice_v1_spec(6, &p).expect("casting.cost.splice.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "casting.cost.splice.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CastingCostSpliceV1(spec));
        let p = sample_payload(r##"{"condition": {"controlled_basic_types_any": [], "minimum_opponents": null}, "event": "zone.change", "handler_id": "replacement.zone.entry-state.v1", "instruction": {"optional_life": 0, "tapped": true}, "schema_version": 1, "source_relation": "affected_object", "subject": {"types_all": []}}"##);
        let spec = parse_replacement_zone_entry_state_v1_e19d5071_spec(6, &p).expect("replacement.zone.entry-state.v1__e19d5071");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "replacement.zone.entry-state.v1__e19d5071", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ReplacementZoneEntryStateV1E19d5071(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "e1a13723-a6b1-4160-8eb5-f7a4860898a3:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "−3", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "You gain life equal to the greatest toughness among creatures you control.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": -3, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "−3: You gain life equal to the greatest toughness among creatures you control.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_e1a13723_spec(6, &p).expect("activation.catalog.pinned.v1__e1a13723");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1__e1a13723", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1E1a13723(spec));
        let p = sample_payload(r##"{"amount": 2, "op": "damage", "source": "$source", "target": "$target.0"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::Damage(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.additional.paid-entry-copy.v1", "paid_copy": {"instance_id": "front:n1", "keyword": "offspring", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 1, "U": 0, "W": 0}, "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_additional_paid_entry_copy_v1_spec(6, &p).expect("casting.additional.paid-entry-copy.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "casting.additional.paid-entry-copy.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::CastingAdditionalPaidEntryCopyV1(spec));
        let p = sample_payload(r##"{"amount": 4, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.self-entry-counter.v1", "optional": false, "rule_id": "614.1c", "schema_version": 1}"##);
        let spec = parse_replacement_zone_self_entry_counter_v1_e1a64bba_spec(6, &p).expect("replacement.zone.self-entry-counter.v1__e1a64bba");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "replacement.zone.self-entry-counter.v1__e1a64bba", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ReplacementZoneSelfEntryCounterV1E1a64bba(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "e1afaef7-9fa3-4662-a95f-adfb0da9fd11:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{U}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Creatures your opponents control attack this turn if able.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{U}, {T}: Creatures your opponents control attack this turn if able.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_e1afaef7_spec(6, &p).expect("activation.catalog.pinned.v1__e1afaef7");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.catalog.pinned.v1__e1afaef7", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationCatalogPinnedV1E1afaef7(spec));
        let p = sample_payload(r##"{"amount": 1, "cards": "$targets", "counter": "-1/-1", "maximum_targets": 1, "op": "place_counters_on_targets", "source": "$source"}"##);
        let spec = parse_place_counters_on_targets_spec(6, &p).expect("place_counters_on_targets");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "place_counters_on_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::PlaceCountersOnTargets(spec));
        let p = sample_payload(r##"{"condition": "hand_size_at_least", "event": "characteristics.evaluate", "handler_id": "activation.price.zero-cycling-alt-cost.v1", "schema_version": 1, "threshold": 7}"##);
        let spec = parse_activation_price_zero_cycling_alt_cost_v1_spec(6, &p).expect("activation.price.zero-cycling-alt-cost.v1");
        let dispatched = dispatch_w8_bulk_2_9_14(6, "activation.price.zero-cycling-alt-cost.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2914Spec::ActivationPriceZeroCyclingAltCostV1(spec));
    }

}
