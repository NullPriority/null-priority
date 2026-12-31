//! W8_HOOKLIST:
//! Additive Wave 8W zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 15)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `0` or `1`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8w_11_bulk_2_9_15.json`).
//!
//! Covered families (45 total):
//!  1. `counter_unless_pay` (020503f5-0915-4cd5-a617-1c7bde045e10) -> `CounterUnlessPaySpec`
//!  2. `grant_target_graveyard_flashback` (02070488-9203-4304-9392-a111d20218c5) -> `GrantTargetGraveyardFlashbackSpec`
//!  3. `counter_opponent_abilities` (02095128-82cd-4531-b47e-471307746f81) -> `CounterOpponentAbilitiesSpec`
//!  4. `place_counters` (0209dc74-ac49-4deb-907a-e9fa49d27a0f) -> `PlaceCountersSpec`
//!  5. `replacement.zone.dynamic-self-entry-counter.v1` (020d0c91-da68-40da-8561-5522377f3d07) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//!  6. `apply_if_public_condition` (020de6d7-f5a2-4036-ad25-451e5977b4d4) -> `ApplyIfPublicConditionSpec`
//!  7. `linked_exile_return` (0214805d-d207-42da-a25f-2a8e1990904e) -> `LinkedExileReturnSpec`
//!  8. `place_counters__021b495d` (021b495d-236f-4274-988d-2dfd7103c9ef) -> `PlaceCounters021b495dSpec`
//!  9. `place_counters__021e4165` (021e4165-2f02-4bd4-86ca-cb7bf4c9e23d) -> `PlaceCounters021e4165Spec`
//! 10. `ability.activated.mana.fixed-output.v1` (0222414f-98b5-458a-a0fd-831a66cd8b07) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 11. `create_token` (02238355-9c84-4ae0-b850-269f460144a8) -> `CreateTokenSpec`
//! 12. `etb_divided_damage_per_controller_power` (022624eb-c9d7-4110-bcc3-465c8d48fcd7) -> `EtbDividedDamagePerControllerPowerSpec`
//! 13. `choose_damage_source` (022dae2e-7fc3-486e-9168-59652d9ab21c) -> `ChooseDamageSourceSpec`
//! 14. `damage_fixed_set` (0230fdda-d916-457e-9dfd-61783fcf4652) -> `DamageFixedSetSpec`
//! 15. `create_token__0232418d` (0232418d-1c52-4573-b488-c62345ca1c8d) -> `CreateToken0232418dSpec`
//! 16. `modification.cast-cost.targeted-fixed.v1` (0237cccc-3161-4d91-8e69-e3d315dcb246) -> `ModificationCastCostTargetedFixedV1Spec`
//! 17. `return_graveyard_card_to_owner_hand` (02393093-e970-40a0-848b-9cd758450cbb) -> `ReturnGraveyardCardToOwnerHandSpec`
//! 18. `apply_if_public_condition__023f9e20` (023f9e20-51fc-493d-a7aa-c9fcbdc7cd04) -> `ApplyIfPublicCondition023f9e20Spec`
//! 19. `damage_fixed_set__025939a0` (025939a0-424a-41bf-8fc9-2ef9ea5485f7) -> `DamageFixedSet025939a0Spec`
//! 20. `fixed_library_selection` (02598a35-1b11-4abe-89cd-fc44c8c36c15) -> `FixedLibrarySelectionSpec`
//! 21. `search` (0259f063-3e3f-4e07-9066-f748d4819829) -> `SearchSpec`
//! 22. `ability.activated.mana.fixed-output.v1__025bbfc8` (025bbfc8-bccd-4062-b758-7f9e1f8ad420) -> `AbilityActivatedManaFixedOutputV1025bbfc8Spec`
//! 23. `replacement.zone.keyword-counter-entry-choice.v1` (0264b059-75cb-41e6-9e51-262ac22b4c60) -> `ReplacementZoneKeywordCounterEntryChoiceV1Spec`
//! 24. `copy_until_end_of_turn` (026b7221-0caf-4c8b-8c1b-e7de836797b7) -> `CopyUntilEndOfTurnSpec`
//! 25. `gain_control` (026ef98e-4f0a-4a6d-b74f-d17ac8b10e37) -> `GainControlSpec`
//! 26. `recycle_graveyards_into_libraries` (02746b0e-3ef9-46c0-9517-6c52c2905d0b) -> `RecycleGraveyardsIntoLibrariesSpec`
//! 27. `manifest_card` (0274f286-46a1-4028-878a-88c2146a895c) -> `ManifestCardSpec`
//! 28. `remove_counters` (02765930-e15e-4cc1-ac0d-040334a9c5bc) -> `RemoveCountersSpec`
//! 29. `regenerate` (027b0223-173f-4f8b-a38c-59bab391f472) -> `RegenerateSpec`
//! 30. `place_counters_on_targets` (02847b0d-03a1-4e30-902e-60bdf6952c58) -> `PlaceCountersOnTargetsSpec`
//! 31. `life` (0287d541-3f73-4c8b-9a77-87f99898758d) -> `LifeSpec`
//! 32. `ability.static.controller-player-target-protection.v1` (028bc726-0e86-4c53-9648-625153ae4b01) -> `AbilityStaticControllerPlayerTargetProtectionV1Spec`
//! 33. `draw` (028dcef2-3de9-4dde-ba17-f9e077b3190d) -> `DrawSpec`
//! 34. `draw__028f2c1d` (028f2c1d-9c1d-4ac3-adf4-644b5166502b) -> `Draw028f2c1dSpec`
//! 35. `phase_out_permanent` (02a7d95a-0a45-4aa3-b5b8-01c0b36462d8) -> `PhaseOutPermanentSpec`
//! 36. `delayed_trigger` (02a8a5cc-62ce-4ae5-aa7d-760124af7d7b) -> `DelayedTriggerSpec`
//! 37. `exile_public_graveyard_card` (02af53c1-83e6-447f-908b-2757c8aa445c) -> `ExilePublicGraveyardCardSpec`
//! 38. `encore_tokens` (02b6900b-219f-4832-8f93-6ef27ee76c0c) -> `EncoreTokensSpec`
//! 39. `create_token__02be0b99` (02be0b99-d40b-4287-989b-12eb2701115c) -> `CreateToken02be0b99Spec`
//! 40. `choose_creature_type` (02c4abd0-9a68-4a85-954b-3f64666c1f8d) -> `ChooseCreatureTypeSpec`
//! 41. `fixed_library_selection__02da2cbf` (02da2cbf-50d6-4c37-8a9f-40db1f7954be) -> `FixedLibrarySelection02da2cbfSpec`
//! 42. `casting.payment.grant.convoke.v1` (02dbb6f8-ef84-4156-87dc-34033e64fdb7) -> `CastingPaymentGrantConvokeV1Spec`
//! 43. `destroy` (02f062f5-8012-4440-ac12-49fc49822106) -> `DestroySpec`
//! 44. `apply_source_characteristics_until_end_of_turn` (02f8ec49-f490-408b-a76e-58e160a5a5a7) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 45. `bounce` (03008c7d-c738-473d-a968-1922b2899d1a) -> `BounceSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_15;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "counter_unless_pay" => super::w8_bulk_2_9_15::parse_counter_unless_pay_spec(ctx.schema_version, node)
//!      - "grant_target_graveyard_flashback" => super::w8_bulk_2_9_15::parse_grant_target_graveyard_flashback_spec(ctx.schema_version, node)
//!      - "counter_opponent_abilities" => super::w8_bulk_2_9_15::parse_counter_opponent_abilities_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_15::parse_place_counters_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_2_9_15::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_2_9_15::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "linked_exile_return" => super::w8_bulk_2_9_15::parse_linked_exile_return_spec(ctx.schema_version, node)
//!      - "place_counters__021b495d" => super::w8_bulk_2_9_15::parse_place_counters_021b495d_spec(ctx.schema_version, node)
//!      - "place_counters__021e4165" => super::w8_bulk_2_9_15::parse_place_counters_021e4165_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_15::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_15::parse_create_token_spec(ctx.schema_version, node)
//!      - "etb_divided_damage_per_controller_power" => super::w8_bulk_2_9_15::parse_etb_divided_damage_per_controller_power_spec(ctx.schema_version, node)
//!      - "choose_damage_source" => super::w8_bulk_2_9_15::parse_choose_damage_source_spec(ctx.schema_version, node)
//!      - "damage_fixed_set" => super::w8_bulk_2_9_15::parse_damage_fixed_set_spec(ctx.schema_version, node)
//!      - "create_token__0232418d" => super::w8_bulk_2_9_15::parse_create_token_0232418d_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.targeted-fixed.v1" => super::w8_bulk_2_9_15::parse_modification_cast_cost_targeted_fixed_v1_spec(ctx.schema_version, node)
//!      - "return_graveyard_card_to_owner_hand" => super::w8_bulk_2_9_15::parse_return_graveyard_card_to_owner_hand_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition__023f9e20" => super::w8_bulk_2_9_15::parse_apply_if_public_condition_023f9e20_spec(ctx.schema_version, node)
//!      - "damage_fixed_set__025939a0" => super::w8_bulk_2_9_15::parse_damage_fixed_set_025939a0_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_2_9_15::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "search" => super::w8_bulk_2_9_15::parse_search_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1__025bbfc8" => super::w8_bulk_2_9_15::parse_ability_activated_mana_fixed_output_v1_025bbfc8_spec(ctx.schema_version, node)
//!      - "replacement.zone.keyword-counter-entry-choice.v1" => super::w8_bulk_2_9_15::parse_replacement_zone_keyword_counter_entry_choice_v1_spec(ctx.schema_version, node)
//!      - "copy_until_end_of_turn" => super::w8_bulk_2_9_15::parse_copy_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "gain_control" => super::w8_bulk_2_9_15::parse_gain_control_spec(ctx.schema_version, node)
//!      - "recycle_graveyards_into_libraries" => super::w8_bulk_2_9_15::parse_recycle_graveyards_into_libraries_spec(ctx.schema_version, node)
//!      - "manifest_card" => super::w8_bulk_2_9_15::parse_manifest_card_spec(ctx.schema_version, node)
//!      - "remove_counters" => super::w8_bulk_2_9_15::parse_remove_counters_spec(ctx.schema_version, node)
//!      - "regenerate" => super::w8_bulk_2_9_15::parse_regenerate_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_2_9_15::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_15::parse_life_spec(ctx.schema_version, node)
//!      - "ability.static.controller-player-target-protection.v1" => super::w8_bulk_2_9_15::parse_ability_static_controller_player_target_protection_v1_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_15::parse_draw_spec(ctx.schema_version, node)
//!      - "draw__028f2c1d" => super::w8_bulk_2_9_15::parse_draw_028f2c1d_spec(ctx.schema_version, node)
//!      - "phase_out_permanent" => super::w8_bulk_2_9_15::parse_phase_out_permanent_spec(ctx.schema_version, node)
//!      - "delayed_trigger" => super::w8_bulk_2_9_15::parse_delayed_trigger_spec(ctx.schema_version, node)
//!      - "exile_public_graveyard_card" => super::w8_bulk_2_9_15::parse_exile_public_graveyard_card_spec(ctx.schema_version, node)
//!      - "encore_tokens" => super::w8_bulk_2_9_15::parse_encore_tokens_spec(ctx.schema_version, node)
//!      - "create_token__02be0b99" => super::w8_bulk_2_9_15::parse_create_token_02be0b99_spec(ctx.schema_version, node)
//!      - "choose_creature_type" => super::w8_bulk_2_9_15::parse_choose_creature_type_spec(ctx.schema_version, node)
//!      - "fixed_library_selection__02da2cbf" => super::w8_bulk_2_9_15::parse_fixed_library_selection_02da2cbf_spec(ctx.schema_version, node)
//!      - "casting.payment.grant.convoke.v1" => super::w8_bulk_2_9_15::parse_casting_payment_grant_convoke_v1_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_15::parse_destroy_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_15::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "bounce" => super::w8_bulk_2_9_15::parse_bounce_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_15_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_15_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_15_SCHEMA_VERSION}, got {schema_version}"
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
const COUNTER_UNLESS_PAY_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const GRANT_TARGET_GRAVEYARD_FLASHBACK_KEYS: &[&str] = &["card", "op", "schema_version"];
const COUNTER_OPPONENT_ABILITIES_KEYS: &[&str] = &["op", "player", "schema_version"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "player", "prefix_mechanic_ids"];
const LINKED_EXILE_RETURN_KEYS: &[&str] = &["binding_id", "cards", "op", "phase", "spec"];
const PLACE_COUNTERS_021B495D_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const PLACE_COUNTERS_021E4165_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const ETB_DIVIDED_DAMAGE_PER_CONTROLLER_POWER_KEYS: &[&str] = &["etb_divided_damage_per_controller_power_version", "op"];
const CHOOSE_DAMAGE_SOURCE_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const DAMAGE_FIXED_SET_KEYS: &[&str] = &["amount", "fixed_target_controller_damage", "op", "source"];
const CREATE_TOKEN_0232418D_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const MODIFICATION_CAST_COST_TARGETED_FIXED_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version"];
const RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS: &[&str] = &["card", "op"];
const APPLY_IF_PUBLIC_CONDITION_023F9E20_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "player", "prefix_mechanic_ids", "schema_version"];
const DAMAGE_FIXED_SET_025939A0_KEYS: &[&str] = &["amount", "announced_allocation", "op", "source"];
const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["attacking_entry", "entry_tapped", "indestructible_eot", "look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selected_reveal", "selection_policy"];
const SEARCH_KEYS: &[&str] = &["count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_025BBFC8_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_KEYWORD_COUNTER_ENTRY_CHOICE_V1_KEYS: &[&str] = &["counter_names", "event", "handler_id", "rule_id", "schema_version"];
const COPY_UNTIL_END_OF_TURN_KEYS: &[&str] = &["op", "scope", "target", "temporary_creature_copy_set_version"];
const GAIN_CONTROL_KEYS: &[&str] = &["card", "controller", "duration", "duration_source", "op", "source"];
const RECYCLE_GRAVEYARDS_INTO_LIBRARIES_KEYS: &[&str] = &["op", "player", "recycling"];
const MANIFEST_CARD_KEYS: &[&str] = &["mode", "op", "player"];
const REMOVE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const REGENERATE_KEYS: &[&str] = &["card", "op"];
const PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["end_combat_block_counterparts", "op"];
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];
const ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_KEYS: &[&str] = &["event", "handler_id", "keyword", "schema_version"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const DRAW_028F2C1D_KEYS: &[&str] = &["count", "draw_off_turn_cast_controller", "op", "player", "private"];
const PHASE_OUT_PERMANENT_KEYS: &[&str] = &["op", "schema_version", "subject"];
const DELAYED_TRIGGER_KEYS: &[&str] = &["fixed_combats_after_main", "op"];
const EXILE_PUBLIC_GRAVEYARD_CARD_KEYS: &[&str] = &["card", "op"];
const ENCORE_TOKENS_KEYS: &[&str] = &["copy_snapshot", "copy_source_logical_object_id", "op", "source_zone"];
const CREATE_TOKEN_02BE0B99_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const CHOOSE_CREATURE_TYPE_KEYS: &[&str] = &["card", "excluded", "op", "schema_version"];
const FIXED_LIBRARY_SELECTION_02DA2CBF_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const CASTING_PAYMENT_GRANT_CONVOKE_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const DESTROY_KEYS: &[&str] = &["card", "op"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const BOUNCE_KEYS: &[&str] = &["card", "op"];

// ---------------------------------------------------------------------------
// Typed Specs (45 families, #[serde(deny_unknown_fields)])
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: Value,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardFlashbackSpec {
    pub card: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterOpponentAbilitiesSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub condition: Value,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<Value>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExileReturnSpec {
    pub binding_id: String,
    pub cards: String,
    pub op: String,
    pub phase: String,
    pub spec: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters021b495dSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters021e4165Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbDividedDamagePerControllerPowerSpec {
    pub etb_divided_damage_per_controller_power_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub shield: Value,
    pub source_predicate: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSetSpec {
    pub amount: i64,
    pub fixed_target_controller_damage: Value,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken0232418dSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition023f9e20Spec {
    pub cast_fact: Value,
    pub condition: Value,
    pub effects: Vec<Value>,
    pub mechanic_ids: Vec<Value>,
    pub op: String,
    pub player: String,
    pub prefix_mechanic_ids: Vec<Value>,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFixedSet025939a0Spec {
    pub amount: Value,
    pub announced_allocation: bool,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub attacking_entry: bool,
    pub entry_tapped: bool,
    pub indestructible_eot: bool,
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1025bbfc8Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneKeywordCounterEntryChoiceV1Spec {
    pub counter_names: Vec<Value>,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyUntilEndOfTurnSpec {
    pub op: String,
    pub scope: String,
    pub target: String,
    pub temporary_creature_copy_set_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GainControlSpec {
    pub card: String,
    pub controller: String,
    pub duration: String,
    pub duration_source: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManifestCardSpec {
    pub mode: String,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub end_combat_block_counterparts: Value,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticControllerPlayerTargetProtectionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub keyword: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw028f2c1dSpec {
    pub count: i64,
    pub draw_off_turn_cast_controller: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub fixed_combats_after_main: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardCardSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EncoreTokensSpec {
    pub copy_snapshot: String,
    pub copy_source_logical_object_id: String,
    pub op: String,
    pub source_zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken02be0b99Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureTypeSpec {
    pub card: String,
    pub excluded: Option<Value>,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelection02da2cbfSpec {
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

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingPaymentGrantConvokeV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

// ---------------------------------------------------------------------------
// Public Schema-v6 Parsers (45 families)
// ---------------------------------------------------------------------------

pub fn parse_counter_unless_pay_spec(schema_version: u16, value: &Value) -> LoweringResult<CounterUnlessPaySpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_UNLESS_PAY_KEYS,
        ("op", "counter_unless_pay"),
        "counter_unless_pay",
    )
}

pub fn parse_grant_target_graveyard_flashback_spec(schema_version: u16, value: &Value) -> LoweringResult<GrantTargetGraveyardFlashbackSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GRANT_TARGET_GRAVEYARD_FLASHBACK_KEYS,
        ("op", "grant_target_graveyard_flashback"),
        "grant_target_graveyard_flashback",
    )
}

pub fn parse_counter_opponent_abilities_spec(schema_version: u16, value: &Value) -> LoweringResult<CounterOpponentAbilitiesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_OPPONENT_ABILITIES_KEYS,
        ("op", "counter_opponent_abilities"),
        "counter_opponent_abilities",
    )
}

pub fn parse_place_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_DYNAMIC_SELF_ENTRY_COUNTER_V1_KEYS,
        ("handler_id", "replacement.zone.dynamic-self-entry-counter.v1"),
        "replacement.zone.dynamic-self-entry-counter.v1",
    )
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, value: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition",
    )
}

pub fn parse_linked_exile_return_spec(schema_version: u16, value: &Value) -> LoweringResult<LinkedExileReturnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LINKED_EXILE_RETURN_KEYS,
        ("op", "linked_exile_return"),
        "linked_exile_return",
    )
}

pub fn parse_place_counters_021b495d_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceCounters021b495dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_021B495D_KEYS,
        ("op", "place_counters"),
        "place_counters__021b495d",
    )
}

pub fn parse_place_counters_021e4165_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceCounters021e4165Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_021E4165_KEYS,
        ("op", "place_counters"),
        "place_counters__021e4165",
    )
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

pub fn parse_create_token_spec(schema_version: u16, value: &Value) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

pub fn parse_etb_divided_damage_per_controller_power_spec(schema_version: u16, value: &Value) -> LoweringResult<EtbDividedDamagePerControllerPowerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ETB_DIVIDED_DAMAGE_PER_CONTROLLER_POWER_KEYS,
        ("op", "etb_divided_damage_per_controller_power"),
        "etb_divided_damage_per_controller_power",
    )
}

pub fn parse_choose_damage_source_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseDamageSourceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_DAMAGE_SOURCE_KEYS,
        ("op", "choose_damage_source"),
        "choose_damage_source",
    )
}

pub fn parse_damage_fixed_set_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageFixedSetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_FIXED_SET_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set",
    )
}

pub fn parse_create_token_0232418d_spec(schema_version: u16, value: &Value) -> LoweringResult<CreateToken0232418dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_0232418D_KEYS,
        ("op", "create_token"),
        "create_token__0232418d",
    )
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_CAST_COST_TARGETED_FIXED_V1_KEYS,
        ("handler_id", "modification.cast-cost.targeted-fixed.v1"),
        "modification.cast-cost.targeted-fixed.v1",
    )
}

pub fn parse_return_graveyard_card_to_owner_hand_spec(schema_version: u16, value: &Value) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETURN_GRAVEYARD_CARD_TO_OWNER_HAND_KEYS,
        ("op", "return_graveyard_card_to_owner_hand"),
        "return_graveyard_card_to_owner_hand",
    )
}

pub fn parse_apply_if_public_condition_023f9e20_spec(schema_version: u16, value: &Value) -> LoweringResult<ApplyIfPublicCondition023f9e20Spec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_023F9E20_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition__023f9e20",
    )
}

pub fn parse_damage_fixed_set_025939a0_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageFixedSet025939a0Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_FIXED_SET_025939A0_KEYS,
        ("op", "damage_fixed_set"),
        "damage_fixed_set__025939a0",
    )
}

pub fn parse_fixed_library_selection_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_LIBRARY_SELECTION_KEYS,
        ("op", "fixed_library_selection"),
        "fixed_library_selection",
    )
}

pub fn parse_search_spec(schema_version: u16, value: &Value) -> LoweringResult<SearchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_KEYS,
        ("op", "search"),
        "search",
    )
}

pub fn parse_ability_activated_mana_fixed_output_v1_025bbfc8_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1025bbfc8Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_025BBFC8_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1__025bbfc8",
    )
}

pub fn parse_replacement_zone_keyword_counter_entry_choice_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneKeywordCounterEntryChoiceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_KEYWORD_COUNTER_ENTRY_CHOICE_V1_KEYS,
        ("handler_id", "replacement.zone.keyword-counter-entry-choice.v1"),
        "replacement.zone.keyword-counter-entry-choice.v1",
    )
}

pub fn parse_copy_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<CopyUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COPY_UNTIL_END_OF_TURN_KEYS,
        ("op", "copy_until_end_of_turn"),
        "copy_until_end_of_turn",
    )
}

pub fn parse_gain_control_spec(schema_version: u16, value: &Value) -> LoweringResult<GainControlSpec> {
    parse_strict_typed(
        schema_version,
        value,
        GAIN_CONTROL_KEYS,
        ("op", "gain_control"),
        "gain_control",
    )
}

pub fn parse_recycle_graveyards_into_libraries_spec(schema_version: u16, value: &Value) -> LoweringResult<RecycleGraveyardsIntoLibrariesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RECYCLE_GRAVEYARDS_INTO_LIBRARIES_KEYS,
        ("op", "recycle_graveyards_into_libraries"),
        "recycle_graveyards_into_libraries",
    )
}

pub fn parse_manifest_card_spec(schema_version: u16, value: &Value) -> LoweringResult<ManifestCardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MANIFEST_CARD_KEYS,
        ("op", "manifest_card"),
        "manifest_card",
    )
}

pub fn parse_remove_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<RemoveCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REMOVE_COUNTERS_KEYS,
        ("op", "remove_counters"),
        "remove_counters",
    )
}

pub fn parse_regenerate_spec(schema_version: u16, value: &Value) -> LoweringResult<RegenerateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        REGENERATE_KEYS,
        ("op", "regenerate"),
        "regenerate",
    )
}

pub fn parse_place_counters_on_targets_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_ON_TARGETS_KEYS,
        ("op", "place_counters_on_targets"),
        "place_counters_on_targets",
    )
}

pub fn parse_life_spec(schema_version: u16, value: &Value) -> LoweringResult<LifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_KEYS,
        ("op", "life"),
        "life",
    )
}

pub fn parse_ability_static_controller_player_target_protection_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticControllerPlayerTargetProtectionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_CONTROLLER_PLAYER_TARGET_PROTECTION_V1_KEYS,
        ("handler_id", "ability.static.controller-player-target-protection.v1"),
        "ability.static.controller-player-target-protection.v1",
    )
}

pub fn parse_draw_spec(schema_version: u16, value: &Value) -> LoweringResult<DrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_KEYS,
        ("op", "draw"),
        "draw",
    )
}

pub fn parse_draw_028f2c1d_spec(schema_version: u16, value: &Value) -> LoweringResult<Draw028f2c1dSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_028F2C1D_KEYS,
        ("op", "draw"),
        "draw__028f2c1d",
    )
}

pub fn parse_phase_out_permanent_spec(schema_version: u16, value: &Value) -> LoweringResult<PhaseOutPermanentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PHASE_OUT_PERMANENT_KEYS,
        ("op", "phase_out_permanent"),
        "phase_out_permanent",
    )
}

pub fn parse_delayed_trigger_spec(schema_version: u16, value: &Value) -> LoweringResult<DelayedTriggerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DELAYED_TRIGGER_KEYS,
        ("op", "delayed_trigger"),
        "delayed_trigger",
    )
}

pub fn parse_exile_public_graveyard_card_spec(schema_version: u16, value: &Value) -> LoweringResult<ExilePublicGraveyardCardSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_PUBLIC_GRAVEYARD_CARD_KEYS,
        ("op", "exile_public_graveyard_card"),
        "exile_public_graveyard_card",
    )
}

pub fn parse_encore_tokens_spec(schema_version: u16, value: &Value) -> LoweringResult<EncoreTokensSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ENCORE_TOKENS_KEYS,
        ("op", "encore_tokens"),
        "encore_tokens",
    )
}

pub fn parse_create_token_02be0b99_spec(schema_version: u16, value: &Value) -> LoweringResult<CreateToken02be0b99Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_02BE0B99_KEYS,
        ("op", "create_token"),
        "create_token__02be0b99",
    )
}

pub fn parse_choose_creature_type_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseCreatureTypeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CREATURE_TYPE_KEYS,
        ("op", "choose_creature_type"),
        "choose_creature_type",
    )
}

pub fn parse_fixed_library_selection_02da2cbf_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedLibrarySelection02da2cbfSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_LIBRARY_SELECTION_02DA2CBF_KEYS,
        ("op", "fixed_library_selection"),
        "fixed_library_selection__02da2cbf",
    )
}

pub fn parse_casting_payment_grant_convoke_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CastingPaymentGrantConvokeV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_PAYMENT_GRANT_CONVOKE_V1_KEYS,
        ("handler_id", "casting.payment.grant.convoke.v1"),
        "casting.payment.grant.convoke.v1",
    )
}

pub fn parse_destroy_spec(schema_version: u16, value: &Value) -> LoweringResult<DestroySpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_KEYS,
        ("op", "destroy"),
        "destroy",
    )
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

pub fn parse_bounce_spec(schema_version: u16, value: &Value) -> LoweringResult<BounceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        BOUNCE_KEYS,
        ("op", "bounce"),
        "bounce",
    )
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2915Spec {
    CounterUnlessPay(CounterUnlessPaySpec),
    GrantTargetGraveyardFlashback(GrantTargetGraveyardFlashbackSpec),
    CounterOpponentAbilities(CounterOpponentAbilitiesSpec),
    PlaceCounters(PlaceCountersSpec),
    ReplacementZoneDynamicSelfEntryCounterV1(ReplacementZoneDynamicSelfEntryCounterV1Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    LinkedExileReturn(LinkedExileReturnSpec),
    PlaceCounters021b495d(PlaceCounters021b495dSpec),
    PlaceCounters021e4165(PlaceCounters021e4165Spec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    CreateToken(CreateTokenSpec),
    EtbDividedDamagePerControllerPower(EtbDividedDamagePerControllerPowerSpec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    DamageFixedSet(DamageFixedSetSpec),
    CreateToken0232418d(CreateToken0232418dSpec),
    ModificationCastCostTargetedFixedV1(ModificationCastCostTargetedFixedV1Spec),
    ReturnGraveyardCardToOwnerHand(ReturnGraveyardCardToOwnerHandSpec),
    ApplyIfPublicCondition023f9e20(ApplyIfPublicCondition023f9e20Spec),
    DamageFixedSet025939a0(DamageFixedSet025939a0Spec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    Search(SearchSpec),
    AbilityActivatedManaFixedOutputV1025bbfc8(AbilityActivatedManaFixedOutputV1025bbfc8Spec),
    ReplacementZoneKeywordCounterEntryChoiceV1(ReplacementZoneKeywordCounterEntryChoiceV1Spec),
    CopyUntilEndOfTurn(CopyUntilEndOfTurnSpec),
    GainControl(GainControlSpec),
    RecycleGraveyardsIntoLibraries(RecycleGraveyardsIntoLibrariesSpec),
    ManifestCard(ManifestCardSpec),
    RemoveCounters(RemoveCountersSpec),
    Regenerate(RegenerateSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    Life(LifeSpec),
    AbilityStaticControllerPlayerTargetProtectionV1(AbilityStaticControllerPlayerTargetProtectionV1Spec),
    Draw(DrawSpec),
    Draw028f2c1d(Draw028f2c1dSpec),
    PhaseOutPermanent(PhaseOutPermanentSpec),
    DelayedTrigger(DelayedTriggerSpec),
    ExilePublicGraveyardCard(ExilePublicGraveyardCardSpec),
    EncoreTokens(EncoreTokensSpec),
    CreateToken02be0b99(CreateToken02be0b99Spec),
    ChooseCreatureType(ChooseCreatureTypeSpec),
    FixedLibrarySelection02da2cbf(FixedLibrarySelection02da2cbfSpec),
    CastingPaymentGrantConvokeV1(CastingPaymentGrantConvokeV1Spec),
    Destroy(DestroySpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    Bounce(BounceSpec),
}

pub fn dispatch_w8_bulk_2_9_15(
    schema_version: u16,
    family: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2915Spec>> {
    match family {
        "counter_unless_pay" => Ok(Some(W8Bulk2915Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, value)?))),
        "grant_target_graveyard_flashback" => Ok(Some(W8Bulk2915Spec::GrantTargetGraveyardFlashback(parse_grant_target_graveyard_flashback_spec(schema_version, value)?))),
        "counter_opponent_abilities" => Ok(Some(W8Bulk2915Spec::CounterOpponentAbilities(parse_counter_opponent_abilities_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2915Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "replacement.zone.dynamic-self-entry-counter.v1" => Ok(Some(W8Bulk2915Spec::ReplacementZoneDynamicSelfEntryCounterV1(parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version, value)?))),
        "apply_if_public_condition" => Ok(Some(W8Bulk2915Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?))),
        "linked_exile_return" => Ok(Some(W8Bulk2915Spec::LinkedExileReturn(parse_linked_exile_return_spec(schema_version, value)?))),
        "place_counters__021b495d" => Ok(Some(W8Bulk2915Spec::PlaceCounters021b495d(parse_place_counters_021b495d_spec(schema_version, value)?))),
        "place_counters__021e4165" => Ok(Some(W8Bulk2915Spec::PlaceCounters021e4165(parse_place_counters_021e4165_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2915Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2915Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "etb_divided_damage_per_controller_power" => Ok(Some(W8Bulk2915Spec::EtbDividedDamagePerControllerPower(parse_etb_divided_damage_per_controller_power_spec(schema_version, value)?))),
        "choose_damage_source" => Ok(Some(W8Bulk2915Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, value)?))),
        "damage_fixed_set" => Ok(Some(W8Bulk2915Spec::DamageFixedSet(parse_damage_fixed_set_spec(schema_version, value)?))),
        "create_token__0232418d" => Ok(Some(W8Bulk2915Spec::CreateToken0232418d(parse_create_token_0232418d_spec(schema_version, value)?))),
        "modification.cast-cost.targeted-fixed.v1" => Ok(Some(W8Bulk2915Spec::ModificationCastCostTargetedFixedV1(parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version, value)?))),
        "return_graveyard_card_to_owner_hand" => Ok(Some(W8Bulk2915Spec::ReturnGraveyardCardToOwnerHand(parse_return_graveyard_card_to_owner_hand_spec(schema_version, value)?))),
        "apply_if_public_condition__023f9e20" => Ok(Some(W8Bulk2915Spec::ApplyIfPublicCondition023f9e20(parse_apply_if_public_condition_023f9e20_spec(schema_version, value)?))),
        "damage_fixed_set__025939a0" => Ok(Some(W8Bulk2915Spec::DamageFixedSet025939a0(parse_damage_fixed_set_025939a0_spec(schema_version, value)?))),
        "fixed_library_selection" => Ok(Some(W8Bulk2915Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, value)?))),
        "search" => Ok(Some(W8Bulk2915Spec::Search(parse_search_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1__025bbfc8" => Ok(Some(W8Bulk2915Spec::AbilityActivatedManaFixedOutputV1025bbfc8(parse_ability_activated_mana_fixed_output_v1_025bbfc8_spec(schema_version, value)?))),
        "replacement.zone.keyword-counter-entry-choice.v1" => Ok(Some(W8Bulk2915Spec::ReplacementZoneKeywordCounterEntryChoiceV1(parse_replacement_zone_keyword_counter_entry_choice_v1_spec(schema_version, value)?))),
        "copy_until_end_of_turn" => Ok(Some(W8Bulk2915Spec::CopyUntilEndOfTurn(parse_copy_until_end_of_turn_spec(schema_version, value)?))),
        "gain_control" => Ok(Some(W8Bulk2915Spec::GainControl(parse_gain_control_spec(schema_version, value)?))),
        "recycle_graveyards_into_libraries" => Ok(Some(W8Bulk2915Spec::RecycleGraveyardsIntoLibraries(parse_recycle_graveyards_into_libraries_spec(schema_version, value)?))),
        "manifest_card" => Ok(Some(W8Bulk2915Spec::ManifestCard(parse_manifest_card_spec(schema_version, value)?))),
        "remove_counters" => Ok(Some(W8Bulk2915Spec::RemoveCounters(parse_remove_counters_spec(schema_version, value)?))),
        "regenerate" => Ok(Some(W8Bulk2915Spec::Regenerate(parse_regenerate_spec(schema_version, value)?))),
        "place_counters_on_targets" => Ok(Some(W8Bulk2915Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?))),
        "life" => Ok(Some(W8Bulk2915Spec::Life(parse_life_spec(schema_version, value)?))),
        "ability.static.controller-player-target-protection.v1" => Ok(Some(W8Bulk2915Spec::AbilityStaticControllerPlayerTargetProtectionV1(parse_ability_static_controller_player_target_protection_v1_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2915Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "draw__028f2c1d" => Ok(Some(W8Bulk2915Spec::Draw028f2c1d(parse_draw_028f2c1d_spec(schema_version, value)?))),
        "phase_out_permanent" => Ok(Some(W8Bulk2915Spec::PhaseOutPermanent(parse_phase_out_permanent_spec(schema_version, value)?))),
        "delayed_trigger" => Ok(Some(W8Bulk2915Spec::DelayedTrigger(parse_delayed_trigger_spec(schema_version, value)?))),
        "exile_public_graveyard_card" => Ok(Some(W8Bulk2915Spec::ExilePublicGraveyardCard(parse_exile_public_graveyard_card_spec(schema_version, value)?))),
        "encore_tokens" => Ok(Some(W8Bulk2915Spec::EncoreTokens(parse_encore_tokens_spec(schema_version, value)?))),
        "create_token__02be0b99" => Ok(Some(W8Bulk2915Spec::CreateToken02be0b99(parse_create_token_02be0b99_spec(schema_version, value)?))),
        "choose_creature_type" => Ok(Some(W8Bulk2915Spec::ChooseCreatureType(parse_choose_creature_type_spec(schema_version, value)?))),
        "fixed_library_selection__02da2cbf" => Ok(Some(W8Bulk2915Spec::FixedLibrarySelection02da2cbf(parse_fixed_library_selection_02da2cbf_spec(schema_version, value)?))),
        "casting.payment.grant.convoke.v1" => Ok(Some(W8Bulk2915Spec::CastingPaymentGrantConvokeV1(parse_casting_payment_grant_convoke_v1_spec(schema_version, value)?))),
        "destroy" => Ok(Some(W8Bulk2915Spec::Destroy(parse_destroy_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2915Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "bounce" => Ok(Some(W8Bulk2915Spec::Bounce(parse_bounce_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering gates, strict keys, tags, and all 45 families)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid corpus JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        assert!(parse_counter_unless_pay_spec(5, &p).is_err());
        assert!(dispatch_w8_bulk_2_9_15(0, "counter_unless_pay", &p).is_err());
    }

    #[test]
    fn rejects_extra_key() {
        let mut p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        p.as_object_mut().unwrap().insert("__unexpected_extra__".to_string(), Value::Bool(true));
        assert!(parse_counter_unless_pay_spec(6, &p).is_err());
    }

    #[test]
    fn rejects_missing_key() {
        let mut p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        p.as_object_mut().unwrap().remove("cost");
        assert!(parse_counter_unless_pay_spec(6, &p).is_err());
    }

    #[test]
    fn rejects_wrong_tag() {
        let mut p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        p.as_object_mut().unwrap().insert("op".to_string(), Value::String("__wrong_tag__".to_string()));
        assert!(parse_counter_unless_pay_spec(6, &p).is_err());
    }

    #[test]
    fn dispatch_returns_none_for_unknown_family() {
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        assert!(dispatch_w8_bulk_2_9_15(6, "unknown.family.v999", &p).unwrap().is_none());
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target_group.clause_0.current_controller.0", "schema_version": 2, "stack": "$target_group.clause_0.0"}"##);
        let spec = parse_counter_unless_pay_spec(6, &p).expect("counter_unless_pay");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "counter_unless_pay", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CounterUnlessPay(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "grant_target_graveyard_flashback", "schema_version": 1}"##);
        let spec = parse_grant_target_graveyard_flashback_spec(6, &p).expect("grant_target_graveyard_flashback");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "grant_target_graveyard_flashback", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::GrantTargetGraveyardFlashback(spec));
        let p = sample_payload(r##"{"op": "counter_opponent_abilities", "player": "$controller", "schema_version": 1}"##);
        let spec = parse_counter_opponent_abilities_spec(6, &p).expect("counter_opponent_abilities");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "counter_opponent_abilities", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CounterOpponentAbilities(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::PlaceCounters(spec));
        let p = sample_payload(r##"{"amount_spec": {"calculation": "fixed_if_at_least", "coefficient": 4, "minimum": 1, "offset": 0, "quantity": null, "value_source": "creatures_died"}, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 1}"##);
        let spec = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &p).expect("replacement.zone.dynamic-self-entry-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "replacement.zone.dynamic-self-entry-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ReplacementZoneDynamicSelfEntryCounterV1(spec));
        let p = sample_payload(r##"{"condition": {"amount": 1, "counter_name": null, "fact": "opponent_has_greater_metric", "fact_parameter": "land_count", "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}, "effects": [{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "controller": "$controller", "name": "Treasure Token", "op": "create_token", "quantity": 1}], "mechanic_ids": ["cr-111-tokens"], "op": "apply_if_public_condition", "player": "$controller", "prefix_mechanic_ids": []}"##);
        let spec = parse_apply_if_public_condition_spec(6, &p).expect("apply_if_public_condition");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "apply_if_public_condition", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ApplyIfPublicCondition(spec));
        let p = sample_payload(r##"{"binding_id": "blink:e7bca901ade32763b038e5ca", "cards": "$targets", "op": "linked_exile_return", "phase": "exile", "spec": {"controller": "owner", "entry_counters": [], "keywords": ["First Strike"], "schema_version": 1, "tapped": false, "timing": "immediate"}}"##);
        let spec = parse_linked_exile_return_spec(6, &p).expect("linked_exile_return");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "linked_exile_return", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::LinkedExileReturn(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "fire", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_021b495d_spec(6, &p).expect("place_counters__021b495d");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "place_counters__021b495d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::PlaceCounters021b495d(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$source.zone_object", "counter": "storage", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_021e4165_spec(6, &p).expect("place_counters__021e4165");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "place_counters__021e4165", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::PlaceCounters021e4165(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["R"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Elemental"}, "controller": "$controller", "name": "Elemental Token", "op": "create_token", "quantity": 2}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CreateToken(spec));
        let p = sample_payload(r##"{"etb_divided_damage_per_controller_power_version": 1, "op": "etb_divided_damage_per_controller_power"}"##);
        let spec = parse_etb_divided_damage_per_controller_power_spec(6, &p).expect("etb_divided_damage_per_controller_power");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "etb_divided_damage_per_controller_power", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::EtbDividedDamagePerControllerPower(spec));
        let p = sample_payload(r##"{"op": "choose_damage_source", "prompt": "Choose the source whose damage will be prevented.", "shield": {"duration": "until_end_of_turn", "mode": "next_instance", "op": "create_damage_prevention_shield", "source": "$source", "subject": "$controller"}, "source_predicate": {"designation": "color", "kind": "source_entry_designation_predicate", "schema_version": 1}}"##);
        let spec = parse_choose_damage_source_spec(6, &p).expect("choose_damage_source");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "choose_damage_source", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ChooseDamageSource(spec));
        let p = sample_payload(r##"{"amount": 2, "fixed_target_controller_damage": {"controller_amount": 1, "schema_version": 1, "target_amount": 1}, "op": "damage_fixed_set", "source": "$source"}"##);
        let spec = parse_damage_fixed_set_spec(6, &p).expect("damage_fixed_set");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "damage_fixed_set", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::DamageFixedSet(spec));
        let p = sample_payload(r##"{"characteristics": {"activated_ability_profile": "two_sac_draw_card_v1", "display_text": "{2}, Sacrifice this token: Draw a card.", "literal_token_name_version": 1, "type_line": "Token Artifact — Clue"}, "controller": "$controller", "name": "Clue Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_0232418d_spec(6, &p).expect("create_token__0232418d");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "create_token__0232418d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CreateToken0232418d(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"caster_relation": "source_opponents", "generic": 2, "schema_version": 4, "spell_predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}, "subject": "public_target", "target_subject": {"controller_relation": "source_controller", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["merfolk"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "relation": "query"}}, "schema_version": 1}"##);
        let spec = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &p).expect("modification.cast-cost.targeted-fixed.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "modification.cast-cost.targeted-fixed.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ModificationCastCostTargetedFixedV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "return_graveyard_card_to_owner_hand"}"##);
        let spec = parse_return_graveyard_card_to_owner_hand_spec(6, &p).expect("return_graveyard_card_to_owner_hand");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "return_graveyard_card_to_owner_hand", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ReturnGraveyardCardToOwnerHand(spec));
        let p = sample_payload(r##"{"cast_fact": {"kind": "cast_mana_spent_units", "mana_type": "U", "schema_version": 1}, "condition": {"kind": "mana_spent_at_least", "mana_type": "U", "minimum": 1, "schema_version": 1}, "effects": [{"op": "modify_all_matching_permanents_until_end_of_turn", "power": -1, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_controllers": ["$controller"], "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "minimum_color_count": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "toughness": 0}], "mechanic_ids": ["cr-611-continuous-effects"], "op": "apply_if_public_condition", "player": "$controller", "prefix_mechanic_ids": [], "schema_version": 6}"##);
        let spec = parse_apply_if_public_condition_023f9e20_spec(6, &p).expect("apply_if_public_condition__023f9e20");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "apply_if_public_condition__023f9e20", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ApplyIfPublicCondition023f9e20(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"amount": {"amount": {"double_from": null, "increment": 0, "kind": "x"}, "schema_version": 2}, "announced_allocation": true, "op": "damage_fixed_set", "source": "$source"}"##);
        let spec = parse_damage_fixed_set_025939a0_spec(6, &p).expect("damage_fixed_set__025939a0");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "damage_fixed_set__025939a0", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::DamageFixedSet025939a0(spec));
        let p = sample_payload(r##"{"attacking_entry": true, "entry_tapped": true, "indestructible_eot": true, "look_count": 6, "maximum": 1, "minimum": 0, "op": "fixed_library_selection", "player": "$controller", "predicate_groups": [[{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["human"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["library"]}]], "public_reveal": false, "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 52, "selected_destination": "battlefield", "selected_reveal": true, "selection_policy": "up_to_matching"}"##);
        let spec = parse_fixed_library_selection_spec(6, &p).expect("fixed_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "fixed_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::FixedLibrarySelection(spec));
        let p = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "reveal": false, "schema_version": 2, "selector": {"mana_value": {"maximum": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}}, "types": ["creature"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"}"##);
        let spec = parse_search_spec(6, &p).expect("search");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "search", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Search(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{1}{G}", "effect_text": "Add one mana of any color.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{1}{G}: Add one mana of any color.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_025bbfc8_spec(6, &p).expect("ability.activated.mana.fixed-output.v1__025bbfc8");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "ability.activated.mana.fixed-output.v1__025bbfc8", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::AbilityActivatedManaFixedOutputV1025bbfc8(spec));
        let p = sample_payload(r##"{"counter_names": ["reach", "vigilance"], "event": "zone.change", "handler_id": "replacement.zone.keyword-counter-entry-choice.v1", "rule_id": "122.1b", "schema_version": 1}"##);
        let spec = parse_replacement_zone_keyword_counter_entry_choice_v1_spec(6, &p).expect("replacement.zone.keyword-counter-entry-choice.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "replacement.zone.keyword-counter-entry-choice.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ReplacementZoneKeywordCounterEntryChoiceV1(spec));
        let p = sample_payload(r##"{"op": "copy_until_end_of_turn", "scope": "all_other_creatures", "target": "$target.0", "temporary_creature_copy_set_version": 1}"##);
        let spec = parse_copy_until_end_of_turn_spec(6, &p).expect("copy_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "copy_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CopyUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"card": "$target.0", "controller": "$controller", "duration": "until_source_leaves", "duration_source": "$source.zone_object", "op": "gain_control", "source": "$source"}"##);
        let spec = parse_gain_control_spec(6, &p).expect("gain_control");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "gain_control", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::GainControl(spec));
        let p = sample_payload(r##"{"op": "recycle_graveyards_into_libraries", "player": "all", "recycling": {"include_hand": true, "schema_version": 2, "scope": "all_players"}}"##);
        let spec = parse_recycle_graveyards_into_libraries_spec(6, &p).expect("recycle_graveyards_into_libraries");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "recycle_graveyards_into_libraries", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::RecycleGraveyardsIntoLibraries(spec));
        let p = sample_payload(r##"{"mode": "top", "op": "manifest_card", "player": "$controller"}"##);
        let spec = parse_manifest_card_spec(6, &p).expect("manifest_card");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "manifest_card", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ManifestCard(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"amount": 1, "card": "$target.0", "counter": "-1/-1", "op": "remove_counters", "source": "$source"}"##);
        let spec = parse_remove_counters_spec(6, &p).expect("remove_counters");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "remove_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::RemoveCounters(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "op": "regenerate"}"##);
        let spec = parse_regenerate_spec(6, &p).expect("regenerate");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "regenerate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Regenerate(spec));
        let p = sample_payload(r##"{"end_combat_block_counterparts": {"op": "resolve_end_combat_block_counterparts", "result": "place_minus_zero_minus_two_counter", "schema_version": 1, "source": "$source"}, "op": "place_counters_on_targets"}"##);
        let spec = parse_place_counters_on_targets_spec(6, &p).expect("place_counters_on_targets");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "place_counters_on_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::PlaceCountersOnTargets(spec));
        let p = sample_payload(r##"{"delta": {"binding_id": null, "characteristic": "toughness", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "paid_activation_creature_stat", "schema_version": 13}, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Life(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "ability.static.controller-player-target-protection.v1", "keyword": "shroud", "schema_version": 1}"##);
        let spec = parse_ability_static_controller_player_target_protection_v1_spec(6, &p).expect("ability.static.controller-player-target-protection.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "ability.static.controller-player-target-protection.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::AbilityStaticControllerPlayerTargetProtectionV1(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Draw(spec));
        let p = sample_payload(r##"{"count": 1, "draw_off_turn_cast_controller": 1, "op": "draw", "player": "$context.controller", "private": true}"##);
        let spec = parse_draw_028f2c1d_spec(6, &p).expect("draw__028f2c1d");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "draw__028f2c1d", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Draw028f2c1d(spec));
        let p = sample_payload(r##"{"op": "phase_out_permanent", "schema_version": 1, "subject": "source"}"##);
        let spec = parse_phase_out_permanent_spec(6, &p).expect("phase_out_permanent");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "phase_out_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::PhaseOutPermanent(spec));
        let p = sample_payload(r##"{"fixed_combats_after_main": 7, "op": "delayed_trigger"}"##);
        let spec = parse_delayed_trigger_spec(6, &p).expect("delayed_trigger");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "delayed_trigger", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::DelayedTrigger(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"card": "$target.0", "op": "exile_public_graveyard_card"}"##);
        let spec = parse_exile_public_graveyard_card_spec(6, &p).expect("exile_public_graveyard_card");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "exile_public_graveyard_card", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ExilePublicGraveyardCard(spec));
        let p = sample_payload(r##"{"copy_snapshot": "$context.encore_copy_snapshot", "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id", "op": "encore_tokens", "source_zone": "$context.encore_source_zone"}"##);
        let spec = parse_encore_tokens_spec(6, &p).expect("encore_tokens");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "encore_tokens", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::EncoreTokens(spec));
        let p = sample_payload(r##"{"characteristics": {"ability_fragments": [{"kind": "granted_triggered", "value": {"ability_id": "trigger:front:n1:granted:token:1", "event": "creature.dies.self", "label": "When this token dies, you gain 1 life.", "schema_version": 1, "semantic_key": "02be0b99-d40b-4287-989b-12eb2701115c:trigger:front:n1:granted:token:1"}}], "colors": ["B", "G"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Pest"}, "controller": "$controller", "name": "Pest Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_02be0b99_spec(6, &p).expect("create_token__02be0b99");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "create_token__02be0b99", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CreateToken02be0b99(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "excluded": null, "op": "choose_creature_type", "schema_version": 2}"##);
        let spec = parse_choose_creature_type_spec(6, &p).expect("choose_creature_type");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "choose_creature_type", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ChooseCreatureType(spec));
        let p = sample_payload(r##"{"look_count": 5, "maximum": 2, "minimum": 0, "op": "fixed_library_selection", "player": "$controller", "predicate_groups": [[{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["library"]}], [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["enchantment"], "zones": ["library"]}]], "public_reveal": true, "remainder_destination": "graveyard", "remainder_order": "chosen", "selected_reveal": false, "selection_policy": "optional_slots"}"##);
        let spec = parse_fixed_library_selection_02da2cbf_spec(6, &p).expect("fixed_library_selection__02da2cbf");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "fixed_library_selection__02da2cbf", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::FixedLibrarySelection02da2cbf(spec));
        let p = sample_payload(r##"{"event": "cast.payment.grant", "grant": {"kind": "convoke", "origin": null, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": []}}, "handler_id": "casting.payment.grant.convoke.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_payment_grant_convoke_v1_spec(6, &p).expect("casting.payment.grant.convoke.v1");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "casting.payment.grant.convoke.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::CastingPaymentGrantConvokeV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Destroy(spec));
        let p = sample_payload(r##"{"card": "$source.zone_object", "characteristics": {"base_power": 3, "base_toughness": 3, "card_types": null, "colors": null, "creature_subtypes": null, "keywords": [], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}, "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 2}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "bounce"}"##);
        let spec = parse_bounce_spec(6, &p).expect("bounce");
        let dispatched = dispatch_w8_bulk_2_9_15(6, "bounce", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2915Spec::Bounce(spec));
    }

}
