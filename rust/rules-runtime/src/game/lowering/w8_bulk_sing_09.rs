//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `0`/`1`,
//! slice `[45:90]` skipping `w8_bulk_sing_01` and existing `w8_*` handlers),
//! joined against `corpus_enriched_jsonl` (see
//! `w8_reports/w8u_01_bulk_sing_09.json`).
//!
//! Covered singleton specs (45 distinct handler_ids, 45 unique cards):
//!  1. `ability.activated.mana.public-quantity.v1` (oracle `0452be2a...`) -> `AbilityActivatedManaPublicQuantityV1Spec`
//!  2. `printed-keyword-list-v1` (oracle `0464176d...`) -> `PrintedKeywordListV1Spec`
//!  3. `give_control` (oracle `049d1fb2...`) -> `GiveControlSpec`
//!  4. `lose_life` (oracle `04d0d20f...`) -> `LoseLifeSpec`
//!  5. `choose_option` (oracle `050dac46...`) -> `ChooseOptionSpec`
//!  6. `fixed-typed-effect-source-combat-damage-player-trigger-v1` (oracle `051ff7e0...`) -> `FixedTypedEffectSourceCombatDamagePlayerTrigSpec`
//!  7. `replacement.zone.graveyard-exile-token-trigger.v1` (oracle `0523e271...`) -> `ReplacementZoneGraveyardExileTokenTriggerV1Spec`
//!  8. `incubate` (oracle `0566ab5d...`) -> `IncubateSpec`
//!  9. `grant_target_graveyard_flashback` (oracle `056b651e...`) -> `GrantTargetGraveyardFlashbackSpec`
//! 10. `choose_cards_apnap` (oracle `0632f0f9...`) -> `ChooseCardsApnapSpec`
//! 11. `fixed-nonrepeating-modal-cf43e8e009b840a8-v1` (oracle `06343800...`) -> `FixedNonrepeatingModalCf43e8e009b840a8V1Spec`
//! 12. `extort` (oracle `06b1fd96...`) -> `ExtortSpec`
//! 13. `fixed-nonrepeating-modal-264ee1079b9f3a1e-v1` (oracle `06bea0b2...`) -> `FixedNonrepeatingModal264ee1079b9f3a1eV1Spec`
//! 14. `combat.block.self-counter-prohibition.v1` (oracle `0715167b...`) -> `CombatBlockSelfCounterProhibitionV1Spec`
//! 15. `fixed-entwine-modal-926070dde54e7e0e-v1` (oracle `074e467e...`) -> `FixedEntwineModal926070dde54e7e0eV1Spec`
//! 16. `discard_draw_up_to` (oracle `0788fdd2...`) -> `DiscardDrawUpToSpec`
//! 17. `variable_library_selection` (oracle `079b1f07...`) -> `VariableLibrarySelectionSpec`
//! 18. `fixed-entwine-plunge-into-darkness-v1` (oracle `07a39452...`) -> `FixedEntwinePlungeIntoDarknessV1Spec`
//! 19. `offer_temporary_occurrence_copy` (oracle `08528c5e...`) -> `OfferTemporaryOccurrenceCopySpec`
//! 20. `place_controller_power_above_base_counters` (oracle `087b2490...`) -> `PlaceControllerPowerAboveBaseCountersSpec`
//! 21. `replacement.zone.graveyard-exile.v1` (oracle `087f9ad7...`) -> `ReplacementZoneGraveyardExileV1Spec`
//! 22. `ability.static.self-cast-restriction.v1` (oracle `08c7a6f5...`) -> `AbilityStaticSelfCastRestrictionV1Spec`
//! 23. `continuous.characteristics.fixed-query-grant.v1` (oracle `08de884f...`) -> `ContinuousCharacteristicsFixedQueryGrantV1Spec`
//! 24. `choose_myriad_token_destinations` (oracle `09189f67...`) -> `ChooseMyriadTokenDestinationsSpec`
//! 25. `modification.activation-cost.targeted-generic.v2` (oracle `093b1d8d...`) -> `ModificationActivationCostTargetedGenericV2Spec`
//! 26. `look_top_shared_type_reveal` (oracle `095ec64c...`) -> `LookTopSharedTypeRevealSpec`
//! 27. `fixed-spree-modal-97d7f5de7a4d651d-v1` (oracle `09669283...`) -> `FixedSpreeModal97d7f5de7a4d651dV1Spec`
//! 28. `ability.static.trigger-participation.v2` (oracle `0972d46e...`) -> `AbilityStaticTriggerParticipationV2Spec`
//! 29. `fixed-choose-one-modal-8946b6b061bad9fc-v1` (oracle `09a688c1...`) -> `FixedChooseOneModal8946b6b061bad9fcV1Spec`
//! 30. `place_player_counters` (oracle `09ecb8df...`) -> `PlacePlayerCountersSpec`
//! 31. `choose_owner_library_position` (oracle `09eec5a2...`) -> `ChooseOwnerLibraryPositionSpec`
//! 32. `permission.cast.self-zone-controlled-subtype.v1` (oracle `09ff28b1...`) -> `PermissionCastSelfZoneControlledSubtypeV1Spec`
//! 33. `choose_creature_mana_parity_exile` (oracle `0a11a3a8...`) -> `ChooseCreatureManaParityExileSpec`
//! 34. `modification.cast-cost.optional-life-color.v1` (oracle `0a1dc797...`) -> `ModificationCastCostOptionalLifeColorV1Spec`
//! 35. `replacement.zone.entry-card-name.v1` (oracle `0a1f4892...`) -> `ReplacementZoneEntryCardNameV1Spec`
//! 36. `return_graveyard_targets_to_owner_hand` (oracle `0a25a72e...`) -> `ReturnGraveyardTargetsToOwnerHandSpec`
//! 37. `continuous.characteristics.fixed-public-setting.v1` (oracle `0ac723bf...`) -> `ContinuousCharacteristicsFixedPublicSettingVSpec`
//! 38. `schedule_fixed_object_action` (oracle `0acadb47...`) -> `ScheduleFixedObjectActionSpec`
//! 39. `fixed_self_counter_keyword_action` (oracle `0accfb04...`) -> `FixedSelfCounterKeywordActionSpec`
//! 40. `ability.trigger.commander-cast-copy.v1` (oracle `0af5f9f4...`) -> `AbilityTriggerCommanderCastCopyV1Spec`
//! 41. `fixed-spree-modal-287f9bc836e69a2c-v1` (oracle `0b23d9aa...`) -> `FixedSpreeModal287f9bc836e69a2cV1Spec`
//! 42. `galvanoth_upkeep_look_top_cast_instant_sorcery` (oracle `0b4fa1ba...`) -> `GalvanothUpkeepLookTopCastInstantSorcerySpec`
//! 43. `ability.static.ascend.v1` (oracle `0b6db929...`) -> `AbilityStaticAscendV1Spec`
//! 44. `gutter_grime_death_slime_token` (oracle `0b8adb9e...`) -> `GutterGrimeDeathSlimeTokenSpec`
//! 45. `fixed-choose-one-modal-764376e6cd992691-v1` (oracle `0c061a1b...`) -> `FixedChooseOneModal764376e6cd992691V1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_09;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "ability.activated.mana.public-quantity.v1" => super::w8_bulk_sing_09::parse_ability_activated_mana_public_quantity_v1_spec(ctx.schema_version, node)
//!      - "printed-keyword-list-v1" => super::w8_bulk_sing_09::parse_printed_keyword_list_v1_spec(ctx.schema_version, node)
//!      - "give_control" => super::w8_bulk_sing_09::parse_give_control_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_sing_09::parse_lose_life_spec(ctx.schema_version, node)
//!      - "choose_option" => super::w8_bulk_sing_09::parse_choose_option_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-source-combat-damage-player-trigger-v1" => super::w8_bulk_sing_09::parse_fixed_typed_effect_source_combat_damage_player_t_spec(ctx.schema_version, node)
//!      - "replacement.zone.graveyard-exile-token-trigger.v1" => super::w8_bulk_sing_09::parse_replacement_zone_graveyard_exile_token_trigger_v_spec(ctx.schema_version, node)
//!      - "incubate" => super::w8_bulk_sing_09::parse_incubate_spec(ctx.schema_version, node)
//!      - "grant_target_graveyard_flashback" => super::w8_bulk_sing_09::parse_grant_target_graveyard_flashback_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_sing_09::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "fixed-nonrepeating-modal-cf43e8e009b840a8-v1" => super::w8_bulk_sing_09::parse_fixed_nonrepeating_modal_cf43e8e009b840a8_v1_spec(ctx.schema_version, node)
//!      - "extort" => super::w8_bulk_sing_09::parse_extort_spec(ctx.schema_version, node)
//!      - "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1" => super::w8_bulk_sing_09::parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(ctx.schema_version, node)
//!      - "combat.block.self-counter-prohibition.v1" => super::w8_bulk_sing_09::parse_combat_block_self_counter_prohibition_v1_spec(ctx.schema_version, node)
//!      - "fixed-entwine-modal-926070dde54e7e0e-v1" => super::w8_bulk_sing_09::parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(ctx.schema_version, node)
//!      - "discard_draw_up_to" => super::w8_bulk_sing_09::parse_discard_draw_up_to_spec(ctx.schema_version, node)
//!      - "variable_library_selection" => super::w8_bulk_sing_09::parse_variable_library_selection_spec(ctx.schema_version, node)
//!      - "fixed-entwine-plunge-into-darkness-v1" => super::w8_bulk_sing_09::parse_fixed_entwine_plunge_into_darkness_v1_spec(ctx.schema_version, node)
//!      - "offer_temporary_occurrence_copy" => super::w8_bulk_sing_09::parse_offer_temporary_occurrence_copy_spec(ctx.schema_version, node)
//!      - "place_controller_power_above_base_counters" => super::w8_bulk_sing_09::parse_place_controller_power_above_base_counters_spec(ctx.schema_version, node)
//!      - "replacement.zone.graveyard-exile.v1" => super::w8_bulk_sing_09::parse_replacement_zone_graveyard_exile_v1_spec(ctx.schema_version, node)
//!      - "ability.static.self-cast-restriction.v1" => super::w8_bulk_sing_09::parse_ability_static_self_cast_restriction_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-query-grant.v1" => super::w8_bulk_sing_09::parse_continuous_characteristics_fixed_query_grant_v1_spec(ctx.schema_version, node)
//!      - "choose_myriad_token_destinations" => super::w8_bulk_sing_09::parse_choose_myriad_token_destinations_spec(ctx.schema_version, node)
//!      - "modification.activation-cost.targeted-generic.v2" => super::w8_bulk_sing_09::parse_modification_activation_cost_targeted_generic_v2_spec(ctx.schema_version, node)
//!      - "look_top_shared_type_reveal" => super::w8_bulk_sing_09::parse_look_top_shared_type_reveal_spec(ctx.schema_version, node)
//!      - "fixed-spree-modal-97d7f5de7a4d651d-v1" => super::w8_bulk_sing_09::parse_fixed_spree_modal_97d7f5de7a4d651d_v1_spec(ctx.schema_version, node)
//!      - "ability.static.trigger-participation.v2" => super::w8_bulk_sing_09::parse_ability_static_trigger_participation_v2_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-8946b6b061bad9fc-v1" => super::w8_bulk_sing_09::parse_fixed_choose_one_modal_8946b6b061bad9fc_v1_spec(ctx.schema_version, node)
//!      - "place_player_counters" => super::w8_bulk_sing_09::parse_place_player_counters_spec(ctx.schema_version, node)
//!      - "choose_owner_library_position" => super::w8_bulk_sing_09::parse_choose_owner_library_position_spec(ctx.schema_version, node)
//!      - "permission.cast.self-zone-controlled-subtype.v1" => super::w8_bulk_sing_09::parse_permission_cast_self_zone_controlled_subtype_v1_spec(ctx.schema_version, node)
//!      - "choose_creature_mana_parity_exile" => super::w8_bulk_sing_09::parse_choose_creature_mana_parity_exile_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.optional-life-color.v1" => super::w8_bulk_sing_09::parse_modification_cast_cost_optional_life_color_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-card-name.v1" => super::w8_bulk_sing_09::parse_replacement_zone_entry_card_name_v1_spec(ctx.schema_version, node)
//!      - "return_graveyard_targets_to_owner_hand" => super::w8_bulk_sing_09::parse_return_graveyard_targets_to_owner_hand_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-setting.v1" => super::w8_bulk_sing_09::parse_continuous_characteristics_fixed_public_setting_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action" => super::w8_bulk_sing_09::parse_schedule_fixed_object_action_spec(ctx.schema_version, node)
//!      - "fixed_self_counter_keyword_action" => super::w8_bulk_sing_09::parse_fixed_self_counter_keyword_action_spec(ctx.schema_version, node)
//!      - "ability.trigger.commander-cast-copy.v1" => super::w8_bulk_sing_09::parse_ability_trigger_commander_cast_copy_v1_spec(ctx.schema_version, node)
//!      - "fixed-spree-modal-287f9bc836e69a2c-v1" => super::w8_bulk_sing_09::parse_fixed_spree_modal_287f9bc836e69a2c_v1_spec(ctx.schema_version, node)
//!      - "galvanoth_upkeep_look_top_cast_instant_sorcery" => super::w8_bulk_sing_09::parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(ctx.schema_version, node)
//!      - "ability.static.ascend.v1" => super::w8_bulk_sing_09::parse_ability_static_ascend_v1_spec(ctx.schema_version, node)
//!      - "gutter_grime_death_slime_token" => super::w8_bulk_sing_09::parse_gutter_grime_death_slime_token_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-764376e6cd992691-v1" => super::w8_bulk_sing_09::parse_fixed_choose_one_modal_764376e6cd992691_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_09_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_09_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_09_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn expect_object<'a>(value: &'a Value, handler_id: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{handler_id}: expected JSON object")))
}

fn verify_handler_id(obj: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let got = obj.get("handler_id").and_then(Value::as_str).unwrap_or("");
    if got != expected {
        return Err(LoweringError::native(format!(
            "expected handler_id `{expected}`, got `{got}`"
        )));
    }
    Ok(())
}

fn check_exact_keys(obj: &Map<String, Value>, expected: &[&str], handler_id: &str) -> LoweringResult<()> {
    if !has_exact_keys(obj, expected) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{handler_id}: unexpected keys {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn parse_strict_node<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    handler_id: &str,
    expected_keys: &[&str],
) -> LoweringResult<T> {
    require_schema_v6(schema_version, handler_id)?;
    let obj = expect_object(value, handler_id)?;
    verify_handler_id(obj, handler_id)?;
    check_exact_keys(obj, expected_keys, handler_id)?;
    serde_json::from_value::<T>(value.clone())
        .map_err(|err| LoweringError::native(format!("{handler_id}: invalid spec payload: {err}")))
}

// ---------------------------------------------------------------------------
// Typed Strict Specs & Validators (45 Singleton Handlers)
// ---------------------------------------------------------------------------

// [01] ability.activated.mana.public-quantity.v1 (template: activated-mana-public-quantity-v1)
const KEYS_01: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaPublicQuantityV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_public_quantity_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaPublicQuantityV1Spec> {
    parse_strict_node::<AbilityActivatedManaPublicQuantityV1Spec>(schema_version, value, "ability.activated.mana.public-quantity.v1", KEYS_01)
}

// [02] printed-keyword-list-v1 (template: printed-keyword-list-v1)
const KEYS_02: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    parse_strict_node::<PrintedKeywordListV1Spec>(schema_version, value, "printed-keyword-list-v1", KEYS_02)
}

// [03] give_control (template: fixed-target-recipient-control-v1)
const KEYS_03: &[&str] = &["card", "controller", "handler_id", "op", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSpec {
    pub card: String,
    pub controller: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_give_control_spec(schema_version: u16, value: &Value) -> LoweringResult<GiveControlSpec> {
    parse_strict_node::<GiveControlSpec>(schema_version, value, "give_control", KEYS_03)
}

// [04] lose_life (template: fixed-typed-effect-step-trigger-v1)
const KEYS_04: &[&str] = &["amount", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_lose_life_spec(schema_version: u16, value: &Value) -> LoweringResult<LoseLifeSpec> {
    parse_strict_node::<LoseLifeSpec>(schema_version, value, "lose_life", KEYS_04)
}

// [05] choose_option (template: fixed-typed-effect-step-trigger-v1)
const KEYS_05: &[&str] = &["entry_return_payment_version", "handler_id", "op", "options", "player", "prompt", "schema_version", "then_by_choice"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub entry_return_payment_version: i64,
    pub handler_id: String,
    pub op: String,
    pub options: Vec<Value>,
    pub player: String,
    pub prompt: String,
    pub schema_version: u16,
    pub then_by_choice: Value,
}

pub fn parse_choose_option_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseOptionSpec> {
    parse_strict_node::<ChooseOptionSpec>(schema_version, value, "choose_option", KEYS_05)
}

// [06] fixed-typed-effect-source-combat-damage-player-trigger-v1 (template: fixed-typed-effect-source-combat-damage-player-trigger-v1)
const KEYS_06: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTrigSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_typed_effect_source_combat_damage_player_t_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedTypedEffectSourceCombatDamagePlayerTrigSpec> {
    parse_strict_node::<FixedTypedEffectSourceCombatDamagePlayerTrigSpec>(schema_version, value, "fixed-typed-effect-source-combat-damage-player-trigger-v1", KEYS_06)
}

// [07] replacement.zone.graveyard-exile-token-trigger.v1 (template: qualified-graveyard-exile-token-trigger-v1)
const KEYS_07: &[&str] = &["destination", "event", "handler_id", "schema_version", "subject", "token_consequence"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileTokenTriggerV1Spec {
    pub destination: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub subject: Value,
    pub token_consequence: Value,
}

pub fn parse_replacement_zone_graveyard_exile_token_trigger_v_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneGraveyardExileTokenTriggerV1Spec> {
    parse_strict_node::<ReplacementZoneGraveyardExileTokenTriggerV1Spec>(schema_version, value, "replacement.zone.graveyard-exile-token-trigger.v1", KEYS_07)
}

// [08] incubate (template: incubate-v1)
const KEYS_08: &[&str] = &["amount", "controller", "handler_id", "op", "repetitions", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IncubateSpec {
    pub amount: i64,
    pub controller: String,
    pub handler_id: String,
    pub op: String,
    pub repetitions: i64,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_incubate_spec(schema_version: u16, value: &Value) -> LoweringResult<IncubateSpec> {
    parse_strict_node::<IncubateSpec>(schema_version, value, "incubate", KEYS_08)
}

// [09] grant_target_graveyard_flashback (template: target-graveyard-printed-price-flashback-v1)
const KEYS_09: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantTargetGraveyardFlashbackSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_grant_target_graveyard_flashback_spec(schema_version: u16, value: &Value) -> LoweringResult<GrantTargetGraveyardFlashbackSpec> {
    parse_strict_node::<GrantTargetGraveyardFlashbackSpec>(schema_version, value, "grant_target_graveyard_flashback", KEYS_09)
}

// [10] choose_cards_apnap (template: fixed-typed-effect-public-attack-trigger-v1)
const KEYS_10: &[&str] = &["actor", "count", "handler_id", "op", "players", "predicate", "prompt", "schema_version", "then", "zone"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub handler_id: String,
    pub op: String,
    pub players: Vec<Value>,
    pub predicate: Value,
    pub prompt: String,
    pub schema_version: u16,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseCardsApnapSpec> {
    parse_strict_node::<ChooseCardsApnapSpec>(schema_version, value, "choose_cards_apnap", KEYS_10)
}

// [11] fixed-nonrepeating-modal-cf43e8e009b840a8-v1 (template: fixed-nonrepeating-modal-cf43e8e009b840a8-v1)
const KEYS_11: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModalCf43e8e009b840a8V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_nonrepeating_modal_cf43e8e009b840a8_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedNonrepeatingModalCf43e8e009b840a8V1Spec> {
    parse_strict_node::<FixedNonrepeatingModalCf43e8e009b840a8V1Spec>(schema_version, value, "fixed-nonrepeating-modal-cf43e8e009b840a8-v1", KEYS_11)
}

// [12] extort (template: extort-cast-payment-transfer-v1)
const KEYS_12: &[&str] = &["handler_id", "op", "player", "schema_version", "source", "stage"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExtortSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub source: String,
    pub stage: String,
}

pub fn parse_extort_spec(schema_version: u16, value: &Value) -> LoweringResult<ExtortSpec> {
    parse_strict_node::<ExtortSpec>(schema_version, value, "extort", KEYS_12)
}

// [13] fixed-nonrepeating-modal-264ee1079b9f3a1e-v1 (template: fixed-nonrepeating-modal-264ee1079b9f3a1e-v1)
const KEYS_13: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal264ee1079b9f3a1eV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedNonrepeatingModal264ee1079b9f3a1eV1Spec> {
    parse_strict_node::<FixedNonrepeatingModal264ee1079b9f3a1eV1Spec>(schema_version, value, "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1", KEYS_13)
}

// [14] combat.block.self-counter-prohibition.v1 (template: unleash-self-counter-block-prohibition-v1)
const KEYS_14: &[&str] = &["counter_name", "event", "handler_id", "minimum", "rule_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatBlockSelfCounterProhibitionV1Spec {
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub minimum: i64,
    pub rule_id: String,
    pub schema_version: u16,
}

pub fn parse_combat_block_self_counter_prohibition_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CombatBlockSelfCounterProhibitionV1Spec> {
    parse_strict_node::<CombatBlockSelfCounterProhibitionV1Spec>(schema_version, value, "combat.block.self-counter-prohibition.v1", KEYS_14)
}

// [15] fixed-entwine-modal-926070dde54e7e0e-v1 (template: fixed-entwine-modal-926070dde54e7e0e-v1)
const KEYS_15: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwineModal926070dde54e7e0eV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedEntwineModal926070dde54e7e0eV1Spec> {
    parse_strict_node::<FixedEntwineModal926070dde54e7e0eV1Spec>(schema_version, value, "fixed-entwine-modal-926070dde54e7e0e-v1", KEYS_15)
}

// [16] discard_draw_up_to (template: variable-subset-discard-draw-v3)
const KEYS_16: &[&str] = &["draw_offset", "handler_id", "maximum", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardDrawUpToSpec {
    pub draw_offset: i64,
    pub handler_id: String,
    pub maximum: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_discard_draw_up_to_spec(schema_version: u16, value: &Value) -> LoweringResult<DiscardDrawUpToSpec> {
    parse_strict_node::<DiscardDrawUpToSpec>(schema_version, value, "discard_draw_up_to", KEYS_16)
}

// [17] variable_library_selection (template: variable-library-selection-v1)
const KEYS_17: &[&str] = &["handler_id", "look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "schema_version", "selected_reveal", "selection_policy"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableLibrarySelectionSpec {
    pub handler_id: String,
    pub look_count: Value,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: u16,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

pub fn parse_variable_library_selection_spec(schema_version: u16, value: &Value) -> LoweringResult<VariableLibrarySelectionSpec> {
    parse_strict_node::<VariableLibrarySelectionSpec>(schema_version, value, "variable_library_selection", KEYS_17)
}

// [18] fixed-entwine-plunge-into-darkness-v1 (template: fixed-entwine-plunge-into-darkness-v1)
const KEYS_18: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwinePlungeIntoDarknessV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_entwine_plunge_into_darkness_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedEntwinePlungeIntoDarknessV1Spec> {
    parse_strict_node::<FixedEntwinePlungeIntoDarknessV1Spec>(schema_version, value, "fixed-entwine-plunge-into-darkness-v1", KEYS_18)
}

// [19] offer_temporary_occurrence_copy (template: fixed-typed-effect-creature-entry-trigger-v1)
const KEYS_19: &[&str] = &["copy_spec", "handler_id", "op", "player", "receiver", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferTemporaryOccurrenceCopySpec {
    pub copy_spec: Value,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub receiver: String,
    pub schema_version: u16,
}

pub fn parse_offer_temporary_occurrence_copy_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferTemporaryOccurrenceCopySpec> {
    parse_strict_node::<OfferTemporaryOccurrenceCopySpec>(schema_version, value, "offer_temporary_occurrence_copy", KEYS_19)
}

// [20] place_controller_power_above_base_counters (template: fixed-typed-effect-source-attacks-trigger-v1)
const KEYS_20: &[&str] = &["handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceControllerPowerAboveBaseCountersSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_place_controller_power_above_base_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceControllerPowerAboveBaseCountersSpec> {
    parse_strict_node::<PlaceControllerPowerAboveBaseCountersSpec>(schema_version, value, "place_controller_power_above_base_counters", KEYS_20)
}

// [21] replacement.zone.graveyard-exile.v1 (template: qualified-graveyard-exile-v1)
const KEYS_21: &[&str] = &["destination", "event", "handler_id", "schema_version", "subject"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneGraveyardExileV1Spec {
    pub destination: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub subject: Value,
}

pub fn parse_replacement_zone_graveyard_exile_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneGraveyardExileV1Spec> {
    parse_strict_node::<ReplacementZoneGraveyardExileV1Spec>(schema_version, value, "replacement.zone.graveyard-exile.v1", KEYS_21)
}

// [22] ability.static.self-cast-restriction.v1 (template: fixed-self-cast-public-condition-v2)
const KEYS_22: &[&str] = &["event", "handler_id", "intrinsic_condition_version", "schema_version", "source_condition"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticSelfCastRestrictionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub intrinsic_condition_version: i64,
    pub schema_version: u16,
    pub source_condition: Value,
}

pub fn parse_ability_static_self_cast_restriction_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticSelfCastRestrictionV1Spec> {
    parse_strict_node::<AbilityStaticSelfCastRestrictionV1Spec>(schema_version, value, "ability.static.self-cast-restriction.v1", KEYS_22)
}

// [23] continuous.characteristics.fixed-query-grant.v1 (template: continuous-fixed-query-characteristic-grant-v1)
const KEYS_23: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_characteristics_fixed_query_grant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsFixedQueryGrantV1Spec> {
    parse_strict_node::<ContinuousCharacteristicsFixedQueryGrantV1Spec>(schema_version, value, "continuous.characteristics.fixed-query-grant.v1", KEYS_23)
}

// [24] choose_myriad_token_destinations (template: fixed-myriad-trigger-v1)
const KEYS_24: &[&str] = &["copy_of", "copy_snapshot", "defending_player", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseMyriadTokenDestinationsSpec {
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_myriad_token_destinations_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseMyriadTokenDestinationsSpec> {
    parse_strict_node::<ChooseMyriadTokenDestinationsSpec>(schema_version, value, "choose_myriad_token_destinations", KEYS_24)
}

// [25] modification.activation-cost.targeted-generic.v2 (template: target-dependent-activation-cost-v2)
const KEYS_25: &[&str] = &["event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostTargetedGenericV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_modification_activation_cost_targeted_generic_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationActivationCostTargetedGenericV2Spec> {
    parse_strict_node::<ModificationActivationCostTargetedGenericV2Spec>(schema_version, value, "modification.activation-cost.targeted-generic.v2", KEYS_25)
}

// [26] look_top_shared_type_reveal (template: fixed-typed-effect-step-trigger-v1)
const KEYS_26: &[&str] = &["handler_id", "op", "player", "result", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookTopSharedTypeRevealSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub result: Value,
    pub schema_version: u16,
}

pub fn parse_look_top_shared_type_reveal_spec(schema_version: u16, value: &Value) -> LoweringResult<LookTopSharedTypeRevealSpec> {
    parse_strict_node::<LookTopSharedTypeRevealSpec>(schema_version, value, "look_top_shared_type_reveal", KEYS_26)
}

// [27] fixed-spree-modal-97d7f5de7a4d651d-v1 (template: fixed-spree-modal-97d7f5de7a4d651d-v1)
const KEYS_27: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSpreeModal97d7f5de7a4d651dV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_spree_modal_97d7f5de7a4d651d_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedSpreeModal97d7f5de7a4d651dV1Spec> {
    parse_strict_node::<FixedSpreeModal97d7f5de7a4d651dV1Spec>(schema_version, value, "fixed-spree-modal-97d7f5de7a4d651d-v1", KEYS_27)
}

// [28] ability.static.trigger-participation.v2 (template: static-trigger-participation-typed-source-event-v2)
const KEYS_28: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_trigger_participation_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticTriggerParticipationV2Spec> {
    parse_strict_node::<AbilityStaticTriggerParticipationV2Spec>(schema_version, value, "ability.static.trigger-participation.v2", KEYS_28)
}

// [29] fixed-choose-one-modal-8946b6b061bad9fc-v1 (template: fixed-choose-one-modal-8946b6b061bad9fc-v1)
const KEYS_29: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal8946b6b061bad9fcV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_8946b6b061bad9fc_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModal8946b6b061bad9fcV1Spec> {
    parse_strict_node::<FixedChooseOneModal8946b6b061bad9fcV1Spec>(schema_version, value, "fixed-choose-one-modal-8946b6b061bad9fc-v1", KEYS_29)
}

// [30] place_player_counters (template: fixed-counter-public-zone-trigger-v1)
const KEYS_30: &[&str] = &["amount", "counter", "handler_id", "op", "schema_version", "source", "subjects", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlacePlayerCountersSpec {
    pub amount: i64,
    pub counter: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub subjects: String,
    pub target: String,
}

pub fn parse_place_player_counters_spec(schema_version: u16, value: &Value) -> LoweringResult<PlacePlayerCountersSpec> {
    parse_strict_node::<PlacePlayerCountersSpec>(schema_version, value, "place_player_counters", KEYS_30)
}

// [31] choose_owner_library_position (template: fixed-owner-library-position-choice-v1)
const KEYS_31: &[&str] = &["card", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOwnerLibraryPositionSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub player: Value,
    pub schema_version: u16,
}

pub fn parse_choose_owner_library_position_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseOwnerLibraryPositionSpec> {
    parse_strict_node::<ChooseOwnerLibraryPositionSpec>(schema_version, value, "choose_owner_library_position", KEYS_31)
}

// [32] permission.cast.self-zone-controlled-subtype.v1 (template: self-graveyard-cast-controlled-subtype-v1)
const KEYS_32: &[&str] = &["controlled_subtypes_any", "event", "handler_id", "schema_version", "source_zone"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSelfZoneControlledSubtypeV1Spec {
    pub controlled_subtypes_any: Vec<Value>,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub source_zone: String,
}

pub fn parse_permission_cast_self_zone_controlled_subtype_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PermissionCastSelfZoneControlledSubtypeV1Spec> {
    parse_strict_node::<PermissionCastSelfZoneControlledSubtypeV1Spec>(schema_version, value, "permission.cast.self-zone-controlled-subtype.v1", KEYS_32)
}

// [33] choose_creature_mana_parity_exile (template: exile-creatures-by-chosen-mana-value-parity-v1)
const KEYS_33: &[&str] = &["handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCreatureManaParityExileSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_creature_mana_parity_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseCreatureManaParityExileSpec> {
    parse_strict_node::<ChooseCreatureManaParityExileSpec>(schema_version, value, "choose_creature_mana_parity_exile", KEYS_33)
}

// [34] modification.cast-cost.optional-life-color.v1 (template: optional-life-colored-reduction-v1)
const KEYS_34: &[&str] = &["cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostOptionalLifeColorV1Spec {
    pub cost: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_modification_cast_cost_optional_life_color_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationCastCostOptionalLifeColorV1Spec> {
    parse_strict_node::<ModificationCastCostOptionalLifeColorV1Spec>(schema_version, value, "modification.cast-cost.optional-life-color.v1", KEYS_34)
}

// [35] replacement.zone.entry-card-name.v1 (template: intrinsic-entry-card-name-v1)
const KEYS_35: &[&str] = &["event", "handler_id", "nonland", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryCardNameV1Spec {
    pub event: String,
    pub handler_id: String,
    pub nonland: bool,
    pub schema_version: u16,
}

pub fn parse_replacement_zone_entry_card_name_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneEntryCardNameV1Spec> {
    parse_strict_node::<ReplacementZoneEntryCardNameV1Spec>(schema_version, value, "replacement.zone.entry-card-name.v1", KEYS_35)
}

// [36] return_graveyard_targets_to_owner_hand (template: terminal-spell-self-exile-v1+return-target-card-from-own-graveyard-v1-mana-x-target-set-v1)
const KEYS_36: &[&str] = &["announced_target_count", "cards", "handler_id", "maximum_targets", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnGraveyardTargetsToOwnerHandSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub handler_id: String,
    pub maximum_targets: Value,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_return_graveyard_targets_to_owner_hand_spec(schema_version: u16, value: &Value) -> LoweringResult<ReturnGraveyardTargetsToOwnerHandSpec> {
    parse_strict_node::<ReturnGraveyardTargetsToOwnerHandSpec>(schema_version, value, "return_graveyard_targets_to_owner_hand", KEYS_36)
}

// [37] continuous.characteristics.fixed-public-setting.v1 (template: static-fixed-characteristic-setting-v1)
const KEYS_37: &[&str] = &["event", "handler_id", "modifier", "schema_version", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicSettingVSpec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_setting_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicSettingVSpec> {
    parse_strict_node::<ContinuousCharacteristicsFixedPublicSettingVSpec>(schema_version, value, "continuous.characteristics.fixed-public-setting.v1", KEYS_37)
}

// [38] schedule_fixed_object_action (template: fixed-typed-effect-public-multi-event-trigger-v1)
const KEYS_38: &[&str] = &["action", "amount", "counter", "handler_id", "object", "op", "schema_version", "source", "timing"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: String,
    pub amount: i64,
    pub counter: String,
    pub handler_id: String,
    pub object: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub timing: String,
}

pub fn parse_schedule_fixed_object_action_spec(schema_version: u16, value: &Value) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    parse_strict_node::<ScheduleFixedObjectActionSpec>(schema_version, value, "schedule_fixed_object_action", KEYS_38)
}

// [39] fixed_self_counter_keyword_action (template: fading-fixed-upkeep-v1)
const KEYS_39: &[&str] = &["action", "amount", "handler_id", "op", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_fixed_self_counter_keyword_action_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    parse_strict_node::<FixedSelfCounterKeywordActionSpec>(schema_version, value, "fixed_self_counter_keyword_action", KEYS_39)
}

// [40] ability.trigger.commander-cast-copy.v1 (template: commander-cast-scaled-spell-copy-v1)
const KEYS_40: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerCommanderCastCopyV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_trigger_commander_cast_copy_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityTriggerCommanderCastCopyV1Spec> {
    parse_strict_node::<AbilityTriggerCommanderCastCopyV1Spec>(schema_version, value, "ability.trigger.commander-cast-copy.v1", KEYS_40)
}

// [41] fixed-spree-modal-287f9bc836e69a2c-v1 (template: fixed-spree-modal-287f9bc836e69a2c-v1)
const KEYS_41: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSpreeModal287f9bc836e69a2cV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_spree_modal_287f9bc836e69a2c_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedSpreeModal287f9bc836e69a2cV1Spec> {
    parse_strict_node::<FixedSpreeModal287f9bc836e69a2cV1Spec>(schema_version, value, "fixed-spree-modal-287f9bc836e69a2c-v1", KEYS_41)
}

// [42] galvanoth_upkeep_look_top_cast_instant_sorcery (template: galvanoth-upkeep-look-top-cast-instant-sorcery-v1)
const KEYS_42: &[&str] = &["handler_id", "op", "player", "schema_version", "version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GalvanothUpkeepLookTopCastInstantSorcerySpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub version: i64,
}

pub fn parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(schema_version: u16, value: &Value) -> LoweringResult<GalvanothUpkeepLookTopCastInstantSorcerySpec> {
    parse_strict_node::<GalvanothUpkeepLookTopCastInstantSorcerySpec>(schema_version, value, "galvanoth_upkeep_look_top_cast_instant_sorcery", KEYS_42)
}

// [43] ability.static.ascend.v1 (template: ascend-permanent-v1)
const KEYS_43: &[&str] = &["event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAscendV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_ascend_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticAscendV1Spec> {
    parse_strict_node::<AbilityStaticAscendV1Spec>(schema_version, value, "ability.static.ascend.v1", KEYS_43)
}

// [44] gutter_grime_death_slime_token (template: gutter-grime-death-slime-token-v1)
const KEYS_44: &[&str] = &["handler_id", "op", "player", "schema_version", "version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GutterGrimeDeathSlimeTokenSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub version: i64,
}

pub fn parse_gutter_grime_death_slime_token_spec(schema_version: u16, value: &Value) -> LoweringResult<GutterGrimeDeathSlimeTokenSpec> {
    parse_strict_node::<GutterGrimeDeathSlimeTokenSpec>(schema_version, value, "gutter_grime_death_slime_token", KEYS_44)
}

// [45] fixed-choose-one-modal-764376e6cd992691-v1 (template: fixed-choose-one-modal-764376e6cd992691-v1)
const KEYS_45: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "handler_id", "review_status", "schema_version", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal764376e6cd992691V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub handler_id: String,
    pub review_status: String,
    pub schema_version: u16,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_764376e6cd992691_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModal764376e6cd992691V1Spec> {
    parse_strict_node::<FixedChooseOneModal764376e6cd992691V1Spec>(schema_version, value, "fixed-choose-one-modal-764376e6cd992691-v1", KEYS_45)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"ability": {"costs": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "controllers_turn", "minimum": null}], "activation_limit": "once_per_turn", "cost_text": "{0}", "effect_text": "Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "sacrifice_source": false, "tap_source": false}, "output": {"amount": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "colors": ["R", "U"], "kind": "public_quantity_mana", "restriction": null, "schema_version": 1, "selection": "combination"}}, "event": "activate", "handler_id": "ability.activated.mana.public-quantity.v1", "schema_version": 6});
        let parsed = parse_ability_activated_mana_public_quantity_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "printed-keyword-list-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "ca3c2380bf276949bee0d0204833fadacb5c3d349754481e412e6d562d5430c9", "source_oracle_hash": "a68e08705d434db93a366af3ed8f6f72bd56285f465792dca21974fbff580d67", "source_rulings_hash": "7ce042f54ee72bb3aea76104bac0aa8cd3e9fbd881bc472f71f7433246e4186c", "source_span": {"end": 100, "line": 1, "start": 0}, "template_id": "printed-keyword-list-v1"});
        let parsed = parse_printed_keyword_list_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.1", "controller": "$target.0", "handler_id": "give_control", "op": "give_control", "schema_version": 6, "source": "$source"});
        let parsed = parse_give_control_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"amount": 2, "handler_id": "lose_life", "op": "lose_life", "player": "$context.player", "schema_version": 6});
        let parsed = parse_lose_life_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"entry_return_payment_version": 1, "handler_id": "choose_option", "op": "choose_option", "options": [{"id": "return", "label": "Return permanent(s)"}, {"id": "sacrifice", "label": "Sacrifice this permanent"}], "player": "$controller", "prompt": "Return the required permanent(s) or sacrifice this permanent?", "schema_version": 6, "then_by_choice": {"return": [{"actor": "$controller", "count": 1, "fallback_effects": [{"card": "$source.zone_object", "op": "sacrifice_if_present"}], "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": false, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to return.", "require_full_count": true, "then": "return_owner_hand", "zone": "battlefield"}], "sacrifice": [{"card": "$source.zone_object", "op": "sacrifice_if_present"}]}});
        let parsed = parse_choose_option_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "3ab4f866f22a0ec799a4bd57d27681c49ee2bee754707e1f9e1e9ce1a977f4e7", "source_oracle_hash": "d494b33b711e4ce8b76521652ce52ad56bd00fb8c60a6bc23f5a181d5ea6e2de", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 233, "line": 2, "start": 8}, "template_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1"});
        let parsed = parse_fixed_typed_effect_source_combat_damage_player_t_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"destination": "exile", "event": "zone.change", "handler_id": "replacement.zone.graveyard-exile-token-trigger.v1", "schema_version": 6, "subject": {"schema_version": 1, "scope": "opponent_controlled_creature"}, "token_consequence": {"effects": [{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature \u{2014} Wolf"}, "controller": "$controller", "name": "Wolf Token", "op": "create_token", "quantity": 1}], "kind": "reflexive_trigger_program", "mechanic_ids": ["cr-111-tokens"], "schema_version": 1, "target_schema": null}});
        let parsed = parse_replacement_zone_graveyard_exile_token_trigger_v_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"amount": 4, "controller": "$controller", "handler_id": "incubate", "op": "incubate", "repetitions": 1, "schema_version": 6, "source": "$source"});
        let parsed = parse_incubate_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "grant_target_graveyard_flashback", "op": "grant_target_graveyard_flashback", "schema_version": 6});
        let parsed = parse_grant_target_graveyard_flashback_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"actor": "$controller", "count": 1, "handler_id": "choose_cards_apnap", "op": "choose_cards_apnap", "players": ["$context.defending_player"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to sacrifice.", "schema_version": 6, "then": "sacrifice", "zone": "battlefield"});
        let parsed = parse_choose_cards_apnap_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "12848c50d38b9e93d6cb570f3063fa79b68d5842a22acef3b194c922bcc9126e", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-nonrepeating-modal-cf43e8e009b840a8-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "06779e15d01798abe4ba332d5c4e0567150b37800ccfc4f0f8ea872a0149bda6", "source_oracle_hash": "62d621691709dec278c9dfb656487918ffa45262928085f37717078c7e76c353", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 286, "line": 2, "start": 6}, "template_id": "fixed-nonrepeating-modal-cf43e8e009b840a8-v1"});
        let parsed = parse_fixed_nonrepeating_modal_cf43e8e009b840a8_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "extort", "op": "extort", "player": "$controller", "schema_version": 6, "source": "$source", "stage": "pay"});
        let parsed = parse_extort_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "6768dc9a8df65357806f1cae0e162eb472b304bb362b192c3e5f5922fa2b6bc5", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "32075659baf703f6cab91d65097b99a31a5a6bf40ee05bc78e2b3d2613052e20", "source_oracle_hash": "3473589a2835ab190f69678540e3378fb0557411122fd82f7743fb3817078cc3", "source_rulings_hash": "d5ae7b8d1d2c12783b6423737e77f2b750c33a09b04e8986e1480e788fbbe490", "source_span": {"end": 303, "line": 1, "start": 0}, "template_id": "fixed-nonrepeating-modal-264ee1079b9f3a1e-v1"});
        let parsed = parse_fixed_nonrepeating_modal_264ee1079b9f3a1e_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"counter_name": "+1/+1", "event": "combat.block", "handler_id": "combat.block.self-counter-prohibition.v1", "minimum": 1, "rule_id": "702.98a", "schema_version": 6});
        let parsed = parse_combat_block_self_counter_prohibition_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "6be5a40cbf577ca5804a4ae7d4532bfcd506ab6721e5eba28d3fafb0737073b9", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-entwine-modal-926070dde54e7e0e-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "2303c7e33c78bcff2bb9e207626d7d027fdf520d2f9edaa9635e91100c05047b", "source_oracle_hash": "ce4631fb19e74ea4a9e175ea9bbb168f96c2471e614d74dc4037d9740ce3e8ec", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 120, "line": 1, "start": 0}, "template_id": "fixed-entwine-modal-926070dde54e7e0e-v1"});
        let parsed = parse_fixed_entwine_modal_926070dde54e7e0e_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"draw_offset": 1, "handler_id": "discard_draw_up_to", "maximum": "hand_size", "op": "discard_draw_up_to", "schema_version": 6});
        let parsed = parse_discard_draw_up_to_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "variable_library_selection", "look_count": {"binding_id": "front:front:n1:x:4bb7d6aad632cf531b332b5b", "coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "reduction": "distinct_basic_land_types", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}, "maximum": 1, "minimum": 1, "op": "variable_library_selection", "player": "$controller", "predicate_groups": [], "public_reveal": false, "remainder_destination": "library_bottom", "remainder_order": "chosen", "schema_version": 6, "selected_reveal": false, "selection_policy": "fixed_any"});
        let parsed = parse_variable_library_selection_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "b647e0e2089f9d2bc54e9c2c12db25fa9d74cc25b13915f1586614a84246cafb", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-entwine-plunge-into-darkness-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "c0b1f46e0a83fdbb47cee11deafa8689b025af9c2ff7683035c01c62a9523d27", "source_oracle_hash": "b72850fbe31b584c1a7b5f6d925156171732e7a8e22249c2b798cc82b7358277", "source_rulings_hash": "5e1949f47ee8b1a4c4b87e2f2248d2b16debeef166b163e2967737e984fee652", "source_span": {"end": 302, "line": 1, "start": 0}, "template_id": "fixed-entwine-plunge-into-darkness-v1"});
        let parsed = parse_fixed_entwine_plunge_into_darkness_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"copy_spec": {"cleanup": "none", "exception": {"add_ability_fragments": [], "add_card_types": [], "add_keywords": [], "add_subtypes": [], "colors": null, "creature_subtypes": null, "power": null, "remove_legendary": false, "schema_version": 1, "toughness": null}, "keyword_duration": "zone_object", "origin": "event_object", "schema_version": 1, "temporary_keywords": []}, "handler_id": "offer_temporary_occurrence_copy", "op": "offer_temporary_occurrence_copy", "player": "$controller", "receiver": "$source.zone_object", "schema_version": 6});
        let parsed = parse_offer_temporary_occurrence_copy_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "place_controller_power_above_base_counters", "op": "place_controller_power_above_base_counters", "schema_version": 6});
        let parsed = parse_place_controller_power_above_base_counters_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"destination": "exile", "event": "zone.change", "handler_id": "replacement.zone.graveyard-exile.v1", "schema_version": 6, "subject": {"schema_version": 1, "scope": "card_or_token"}});
        let parsed = parse_replacement_zone_graveyard_exile_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.restriction", "handler_id": "ability.static.self-cast-restriction.v1", "intrinsic_condition_version": 2, "schema_version": 6, "source_condition": {"amount": 1, "counter_name": null, "history_query": {"event": "spell_cast", "excluded_types": [], "reduction": "count", "relation": "controller", "schema_version": 16, "spell_color": "G", "types_all": [], "types_any": []}, "kind": "history_count_at_least", "schema_version": 8}});
        let parsed = parse_ability_static_self_cast_restriction_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"exclude_source": true, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["dinosaur"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-query-grant.v1", "modifier": {"add_abilities": ["Hexproof"], "power": 1, "toughness": 1}, "schema_version": 6});
        let parsed = parse_continuous_characteristics_fixed_query_grant_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"copy_of": "$source", "copy_snapshot": "$context.myriad_copy_snapshot", "defending_player": "$context.defending_player", "handler_id": "choose_myriad_token_destinations", "op": "choose_myriad_token_destinations", "player": "$controller", "schema_version": 6});
        let parsed = parse_choose_myriad_token_destinations_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "activation.mana_cost.modify", "handler_id": "modification.activation-cost.targeted-generic.v2", "modifier": {"ability_scope": "equip", "controller_relation": "any", "generic_adjustment": -2, "minimum_mana": 0, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}, "schema_version": 2, "source_is_provider": true, "subject_relation": "any", "target_condition": {"controller_relation": "any", "predicate": {"colorless": true, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "relation": "query"}}, "schema_version": 6});
        let parsed = parse_modification_activation_cost_targeted_generic_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"handler_id": "look_top_shared_type_reveal", "op": "look_top_shared_type_reveal", "player": "$controller", "result": {"effects": [{"amount": 2, "groups": [{"controller_relation": "any", "kind": "permanents", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}], "op": "damage_fixed_set", "source": "$source"}], "mechanics": ["cr-120-damage"], "schema_version": 1}, "schema_version": 6});
        let parsed = parse_look_top_shared_type_reveal_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "6bb4bc6264240966ba9cebe38f41bdf025397903d1a9ad3d02e657d0211fe91c", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-spree-modal-97d7f5de7a4d651d-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "591a84f4487db0b6589d0a2ef019e5e8eff78a6f771130d824b9d697b5d419f4", "source_oracle_hash": "b5647dc42518ddde21146ad09fb06c1307de4cb6bd4eb1ad64840bb0944a6f40", "source_rulings_hash": "729fc0abca2b92a08ca85e57ca7e5f6b60318440a75f3a88739e8f1b58464fdb", "source_span": {"end": 182, "line": 1, "start": 0}, "template_id": "fixed-spree-modal-97d7f5de7a4d651d-v1"});
        let parsed = parse_fixed_spree_modal_97d7f5de7a4d651d_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "continuous", "fragment": {"kind": "trigger_multiplier", "value": {"predicate": "typed_source_event", "rule": "source_subtype", "schema_version": 2, "subtype": "ally"}}, "handler_id": "ability.static.trigger-participation.v2", "schema_version": 6});
        let parsed = parse_ability_static_trigger_participation_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "fadf9589b5f2f87e8dbe316201d69cfc361bea8500ef9016f1f64510d28dc0d8", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-choose-one-modal-8946b6b061bad9fc-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "7905dc4525a81e6317db5ace2852bc8cb20dc9be60aae58add13413d006f24c7", "source_oracle_hash": "426d962f67215fbcd80f1a8fc88d4992b314af37899aa4e5447e6367aaa7ef9f", "source_rulings_hash": "804e69e14b8d0b17bd040753164bcea5666576f2d71423659d0c6ec37d2ace7b", "source_span": {"end": 174, "line": 1, "start": 0}, "template_id": "fixed-choose-one-modal-8946b6b061bad9fc-v1"});
        let parsed = parse_fixed_choose_one_modal_8946b6b061bad9fc_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"amount": 2, "counter": "poison", "handler_id": "place_player_counters", "op": "place_player_counters", "schema_version": 6, "source": "$source", "subjects": "target", "target": "$context.previous_controller"});
        let parsed = parse_place_player_counters_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"card": "$target.0", "handler_id": "choose_owner_library_position", "op": "choose_owner_library_position", "player": {"index": 0, "kind": "target_owner_information", "schema_version": 1}, "schema_version": 6});
        let parsed = parse_choose_owner_library_position_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"controlled_subtypes_any": ["zombie"], "event": "cast.zone.permission", "handler_id": "permission.cast.self-zone-controlled-subtype.v1", "schema_version": 6, "source_zone": "graveyard"});
        let parsed = parse_permission_cast_self_zone_controlled_subtype_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "choose_creature_mana_parity_exile", "op": "choose_creature_mana_parity_exile", "player": "$controller", "schema_version": 6});
        let parsed = parse_choose_creature_mana_parity_exile_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"cost": {"color": "G", "life": 2, "reduction": 1, "schema_version": 1}, "event": "cast.cost.modify", "handler_id": "modification.cast-cost.optional-life-color.v1", "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_modification_cast_cost_optional_life_color_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "zone.change", "handler_id": "replacement.zone.entry-card-name.v1", "nonland": true, "schema_version": 6});
        let parsed = parse_replacement_zone_entry_card_name_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"announced_target_count": true, "cards": "$targets", "handler_id": "return_graveyard_targets_to_owner_hand", "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "op": "return_graveyard_targets_to_owner_hand", "schema_version": 6});
        let parsed = parse_return_graveyard_targets_to_owner_hand_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-setting.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [{"op": "remove_all_colors"}], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 0, "type_operations": []}, "schema_version": 6, "target": {"controller": "any", "exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}}});
        let parsed = parse_continuous_characteristics_fixed_public_setting_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"action": "place_counters", "amount": 1, "counter": "-1/-1", "handler_id": "schedule_fixed_object_action", "object": "$source.zone_object", "op": "schedule_fixed_object_action", "schema_version": 6, "source": "$source", "timing": "end_of_combat"});
        let parsed = parse_schedule_fixed_object_action_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"action": "fading", "amount": 1, "handler_id": "fixed_self_counter_keyword_action", "op": "fixed_self_counter_keyword_action", "schema_version": 6, "source": "$source"});
        let parsed = parse_fixed_self_counter_keyword_action_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "spell.cast", "fragment": {"kind": "spell_cast_keyword_trigger", "value": {"amount": 1, "kind": "commander_cast_copy", "schema_version": 1}}, "handler_id": "ability.trigger.commander-cast-copy.v1", "schema_version": 6});
        let parsed = parse_ability_trigger_commander_cast_copy_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "471e2924a426eaad011a5ec5980e0bf7fe863fe2202f24f5ad9752b9feb7b0dc", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-spree-modal-287f9bc836e69a2c-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "e353e086f8164472748986743d262d6abc132b7c76df50b8b8b02d828b130c46", "source_oracle_hash": "d787ffbe7b2c68110715b3da0bec176aa8690a36bdf8f8977a04b4a35cb2ceb6", "source_rulings_hash": "45ef770f43eeef5868ca974d02c6c38c658ab8550e18ffe39e332860645fc6b9", "source_span": {"end": 238, "line": 1, "start": 0}, "template_id": "fixed-spree-modal-287f9bc836e69a2c-v1"});
        let parsed = parse_fixed_spree_modal_287f9bc836e69a2c_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "galvanoth_upkeep_look_top_cast_instant_sorcery", "op": "galvanoth_upkeep_look_top_cast_instant_sorcery", "player": "$controller", "schema_version": 6, "version": 1});
        let parsed = parse_galvanoth_upkeep_look_top_cast_instant_sorcery_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.ascend.v1", "schema_version": 6});
        let parsed = parse_ability_static_ascend_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "gutter_grime_death_slime_token", "op": "gutter_grime_death_slime_token", "player": "$controller", "schema_version": 6, "version": 1});
        let parsed = parse_gutter_grime_death_slime_token_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "576822d1bdbca5da364bcb257aec0b2362be8bf659955a6c674c18bf66b7527b", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-choose-one-modal-764376e6cd992691-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "26dc3883e1977699daf5b48012e622bfa1e9511d78eb8250a8960d7e0fa76bbe", "source_oracle_hash": "f7a12732328576b51c368bde585dd49d0c1040cf5be668cd16de0f9829848148", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 236, "line": 1, "start": 0}, "template_id": "fixed-choose-one-modal-764376e6cd992691-v1"});
        let parsed = parse_fixed_choose_one_modal_764376e6cd992691_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"ability": {"costs": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "controllers_turn", "minimum": null}], "activation_limit": "once_per_turn", "cost_text": "{0}", "effect_text": "Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "sacrifice_source": false, "tap_source": false}, "output": {"amount": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "colors": ["R", "U"], "kind": "public_quantity_mana", "restriction": null, "schema_version": 1, "selection": "combination"}}, "event": "activate", "handler_id": "ability.activated.mana.public-quantity.v1", "schema_version": 6});
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "ae12e125216c16f49c1a7d589cbb47bfdfb094139d2c2d728d4ec4b9d7b445aa", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "printed-keyword-list-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "ca3c2380bf276949bee0d0204833fadacb5c3d349754481e412e6d562d5430c9", "source_oracle_hash": "a68e08705d434db93a366af3ed8f6f72bd56285f465792dca21974fbff580d67", "source_rulings_hash": "7ce042f54ee72bb3aea76104bac0aa8cd3e9fbd881bc472f71f7433246e4186c", "source_span": {"end": 100, "line": 1, "start": 0}, "template_id": "printed-keyword-list-v1"});
        assert!(parse_printed_keyword_list_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_printed_keyword_list_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"card": "$target.1", "controller": "$target.0", "handler_id": "give_control", "op": "give_control", "schema_version": 6, "source": "$source"});
        assert!(parse_give_control_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_give_control_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"amount": 2, "handler_id": "lose_life", "op": "lose_life", "player": "$context.player", "schema_version": 6});
        assert!(parse_lose_life_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_lose_life_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"entry_return_payment_version": 1, "handler_id": "choose_option", "op": "choose_option", "options": [{"id": "return", "label": "Return permanent(s)"}, {"id": "sacrifice", "label": "Sacrifice this permanent"}], "player": "$controller", "prompt": "Return the required permanent(s) or sacrifice this permanent?", "schema_version": 6, "then_by_choice": {"return": [{"actor": "$controller", "count": 1, "fallback_effects": [{"card": "$source.zone_object", "op": "sacrifice_if_present"}], "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": false, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to return.", "require_full_count": true, "then": "return_owner_hand", "zone": "battlefield"}], "sacrifice": [{"card": "$source.zone_object", "op": "sacrifice_if_present"}]}});
        assert!(parse_choose_option_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_choose_option_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "ed4386af7c26e30fbd028ccf93de75ed847d679ff95a02d67ede1a6c7db0e537", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "handler_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1", "review_status": "capability_closure_verified", "schema_version": 6, "semantic_hash": "3ab4f866f22a0ec799a4bd57d27681c49ee2bee754707e1f9e1e9ce1a977f4e7", "source_oracle_hash": "d494b33b711e4ce8b76521652ce52ad56bd00fb8c60a6bc23f5a181d5ea6e2de", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 233, "line": 2, "start": 8}, "template_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1"});
        assert!(parse_fixed_typed_effect_source_combat_damage_player_t_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_fixed_typed_effect_source_combat_damage_player_t_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"destination": "exile", "event": "zone.change", "handler_id": "replacement.zone.graveyard-exile-token-trigger.v1", "schema_version": 6, "subject": {"schema_version": 1, "scope": "opponent_controlled_creature"}, "token_consequence": {"effects": [{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Creature \u{2014} Wolf"}, "controller": "$controller", "name": "Wolf Token", "op": "create_token", "quantity": 1}], "kind": "reflexive_trigger_program", "mechanic_ids": ["cr-111-tokens"], "schema_version": 1, "target_schema": null}});
        assert!(parse_replacement_zone_graveyard_exile_token_trigger_v_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_replacement_zone_graveyard_exile_token_trigger_v_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"amount": 4, "controller": "$controller", "handler_id": "incubate", "op": "incubate", "repetitions": 1, "schema_version": 6, "source": "$source"});
        assert!(parse_incubate_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_incubate_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"card": "$target.0", "handler_id": "grant_target_graveyard_flashback", "op": "grant_target_graveyard_flashback", "schema_version": 6});
        assert!(parse_grant_target_graveyard_flashback_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_grant_target_graveyard_flashback_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"actor": "$controller", "count": 1, "handler_id": "choose_cards_apnap", "op": "choose_cards_apnap", "players": ["$context.defending_player"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose the required permanent(s) to sacrifice.", "schema_version": 6, "then": "sacrifice", "zone": "battlefield"});
        assert!(parse_choose_cards_apnap_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_choose_cards_apnap_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"ability": {"costs": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "controllers_turn", "minimum": null}], "activation_limit": "once_per_turn", "cost_text": "{0}", "effect_text": "Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{0}: Add X mana in any combination of {U} and/or {R}, where X is Vivi Ornitier's power. Activate only during your turn and only once each turn.", "sacrifice_source": false, "tap_source": false}, "output": {"amount": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "colors": ["R", "U"], "kind": "public_quantity_mana", "restriction": null, "schema_version": 1, "selection": "combination"}}, "event": "activate", "handler_id": "ability.activated.mana.public-quantity.v1", "schema_version": 6});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(6, &bad_hid).is_err());
        assert!(parse_ability_activated_mana_public_quantity_v1_spec(6, &json!([])).is_err());
    }
}
