//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `8`/`9`,
//! sorted ascending, slice `[45:90]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8u_05_bulk_sing_13.json`).
//!
//! Covered singleton specs (45 cards):
//!  1. `search` (oracle `81d72511...`) -> `SearchSpec`
//!  2. `ability.static.target-prohibition.v1` (oracle `81de0cb1...`) -> `AbilityStaticTargetProhibitionV1Spec`
//!  3. `activation.catalog.pinned.v1` (oracle `81f022a7...`) -> `ActivationCatalogPinnedV1Spec`
//!  4. `activation.catalog.pinned.v1` (oracle `81f44bac...`) -> `ActivationCatalogPinnedV12Spec`
//!  5. `activation.catalog.pinned.v1` (oracle `81f5c70f...`) -> `ActivationCatalogPinnedV13Spec`
//!  6. `resolve_stack_counter_followup` (oracle `81fa8e6a...`) -> `ResolveStackCounterFollowupSpec`
//!  7. `replacement.zone.external-entry-tapped.v1` (oracle `81fdd1c4...`) -> `ReplacementZoneExternalEntryTappedV1Spec`
//!  8. `continuous.attached.fixed-characteristics.v1` (oracle `81fe554a...`) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//!  9. `modify_stats_until_end_of_turn` (oracle `82076865...`) -> `ModifyStatsUntilEndOfTurnSpec`
//! 10. `mill` (oracle `82184f0a...`) -> `MillSpec`
//! 11. `activation.catalog.pinned.v1` (oracle `821ce349...`) -> `ActivationCatalogPinnedV14Spec`
//! 12. `cast_targeted_graveyard_spell` (oracle `821e8648...`) -> `CastTargetedGraveyardSpellSpec`
//! 13. `phase_out_permanent` (oracle `82246ef2...`) -> `PhaseOutPermanentSpec`
//! 14. `offer_optional_mana_payment` (oracle `8229954b...`) -> `OfferOptionalManaPaymentSpec`
//! 15. `apply_source_characteristics_until_end_of_turn` (oracle `822b6d56...`) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 16. `ability.static.as-unblocked-assignment.v1` (oracle `822cecd9...`) -> `AbilityStaticAsUnblockedAssignmentV1Spec`
//! 17. `choose_permanents_to_keep_by_type` (oracle `822ef47e...`) -> `ChoosePermanentsToKeepByTypeSpec`
//! 18. `exile_all` (oracle `823006a8...`) -> `ExileAllSpec`
//! 19. `activation.catalog.pinned.v1` (oracle `82321fa9...`) -> `ActivationCatalogPinnedV15Spec`
//! 20. `offer_optional_mana_payment` (oracle `82344b5b...`) -> `OfferOptionalManaPayment2Spec`
//! 21. `offer_optional_effect` (oracle `82406175...`) -> `OfferOptionalEffectSpec`
//! 22. `move_public_zone_set` (oracle `8241277d...`) -> `MovePublicZoneSetSpec`
//! 23. `untap` (oracle `8242cd78...`) -> `UntapSpec`
//! 24. `creature_power_damage` (oracle `824abca7...`) -> `CreaturePowerDamageSpec`
//! 25. `tap` (oracle `8255a797...`) -> `TapSpec`
//! 26. `activation.catalog.pinned.v1` (oracle `8262dbb3...`) -> `ActivationCatalogPinnedV16Spec`
//! 27. `ability.static.declaration-restriction.v1` (oracle `8267561e...`) -> `AbilityStaticDeclarationRestrictionV1Spec`
//! 28. `choose_objects` (oracle `826a0db6...`) -> `ChooseObjectsSpec`
//! 29. `ability.activated.mana.fixed-output.v1` (oracle `826d4279...`) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 30. `ability.static.controller-turn-player-hexproof.v1` (oracle `827b3ed0...`) -> `AbilityStaticControllerTurnPlayerHexproofV1Spec`
//! 31. `untap` (oracle `8281f2b9...`) -> `Untap2Spec`
//! 32. `activation.catalog.pinned.v1` (oracle `829436df...`) -> `ActivationCatalogPinnedV17Spec`
//! 33. `continuous.characteristics.fixed-public-state.v2` (oracle `829a4110...`) -> `ContinuousCharacteristicsFixedPublicStateV2Spec`
//! 34. `activation.catalog.pinned.v1` (oracle `829d2e11...`) -> `ActivationCatalogPinnedV18Spec`
//! 35. `apply_source_characteristics_until_end_of_turn` (oracle `829e121f...`) -> `ApplySourceCharacteristicsUntilEndOfTurn2Spec`
//! 36. `create_token` (oracle `82a6fa6f...`) -> `CreateTokenSpec`
//! 37. `ability.static.declaration-restriction.v1` (oracle `82a70e4c...`) -> `AbilityStaticDeclarationRestrictionV12Spec`
//! 38. `ability.static.conditional-flash.v1` (oracle `82b0c006...`) -> `AbilityStaticConditionalFlashV1Spec`
//! 39. `ability.activated.mana.fixed-output.v1` (oracle `82b327c6...`) -> `AbilityActivatedManaFixedOutputV12Spec`
//! 40. `offer_optional_mana_payment` (oracle `82b6a283...`) -> `OfferOptionalManaPayment3Spec`
//! 41. `self_zone_move` (oracle `82bccc9f...`) -> `SelfZoneMoveSpec`
//! 42. `modification.cast-cost.targeted-fixed.v1` (oracle `82bdf9cb...`) -> `ModificationCastCostTargetedFixedV1Spec`
//! 43. `activation.catalog.pinned.v1` (oracle `82c583ab...`) -> `ActivationCatalogPinnedV19Spec`
//! 44. `ability.activated.mana.fixed-output.v1` (oracle `82ce3682...`) -> `AbilityActivatedManaFixedOutputV13Spec`
//! 45. `activation.catalog.pinned.v1` (oracle `82d4d70b...`) -> `ActivationCatalogPinnedV110Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_13;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "search" => super::w8_bulk_sing_13::parse_search_spec(ctx.schema_version, node)
//!      - "ability.static.target-prohibition.v1" => super::w8_bulk_sing_13::parse_ability_static_target_prohibition_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_2_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_3_spec(ctx.schema_version, node)
//!      - "resolve_stack_counter_followup" => super::w8_bulk_sing_13::parse_resolve_stack_counter_followup_spec(ctx.schema_version, node)
//!      - "replacement.zone.external-entry-tapped.v1" => super::w8_bulk_sing_13::parse_replacement_zone_external_entry_tapped_v1_spec(ctx.schema_version, node)
//!      - "continuous.attached.fixed-characteristics.v1" => super::w8_bulk_sing_13::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_sing_13::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "mill" => super::w8_bulk_sing_13::parse_mill_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_4_spec(ctx.schema_version, node)
//!      - "cast_targeted_graveyard_spell" => super::w8_bulk_sing_13::parse_cast_targeted_graveyard_spell_spec(ctx.schema_version, node)
//!      - "phase_out_permanent" => super::w8_bulk_sing_13::parse_phase_out_permanent_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_13::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_13::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "ability.static.as-unblocked-assignment.v1" => super::w8_bulk_sing_13::parse_ability_static_as_unblocked_assignment_v1_spec(ctx.schema_version, node)
//!      - "choose_permanents_to_keep_by_type" => super::w8_bulk_sing_13::parse_choose_permanents_to_keep_by_type_spec(ctx.schema_version, node)
//!      - "exile_all" => super::w8_bulk_sing_13::parse_exile_all_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_5_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_13::parse_offer_optional_mana_payment_2_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_sing_13::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "move_public_zone_set" => super::w8_bulk_sing_13::parse_move_public_zone_set_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_sing_13::parse_untap_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_sing_13::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "tap" => super::w8_bulk_sing_13::parse_tap_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_6_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_sing_13::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "choose_objects" => super::w8_bulk_sing_13::parse_choose_objects_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_13::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "ability.static.controller-turn-player-hexproof.v1" => super::w8_bulk_sing_13::parse_ability_static_controller_turn_player_hexproof_v1_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_sing_13::parse_untap_2_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_7_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v2" => super::w8_bulk_sing_13::parse_continuous_characteristics_fixed_public_state_v2_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_8_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_13::parse_apply_source_characteristics_until_end_of_turn_2_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_13::parse_create_token_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_sing_13::parse_ability_static_declaration_restriction_v1_2_spec(ctx.schema_version, node)
//!      - "ability.static.conditional-flash.v1" => super::w8_bulk_sing_13::parse_ability_static_conditional_flash_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_13::parse_ability_activated_mana_fixed_output_v1_2_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_13::parse_offer_optional_mana_payment_3_spec(ctx.schema_version, node)
//!      - "self_zone_move" => super::w8_bulk_sing_13::parse_self_zone_move_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.targeted-fixed.v1" => super::w8_bulk_sing_13::parse_modification_cast_cost_targeted_fixed_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_9_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_13::parse_ability_activated_mana_fixed_output_v1_3_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_13::parse_activation_catalog_pinned_v1_10_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_13_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_13_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_13_SCHEMA_VERSION}, got {schema_version}"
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

// [01] search (template: instant-or-current-flash-library-search-v1)
const KEYS_01: &[&str] = &["count", "destination", "handler_id", "op", "qualification", "reveal", "schema_version", "selector", "shuffle_after", "zone"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub handler_id: String,
    pub op: String,
    pub qualification: Value,
    pub reveal: bool,
    pub schema_version: u16,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_search_spec(schema_version: u16, value: &Value) -> LoweringResult<SearchSpec> {
    parse_strict_node::<SearchSpec>(schema_version, value, "search", KEYS_01)
}

// [02] ability.static.target-prohibition.v1 (template: static-fixed-target-prohibition-v1)
const KEYS_02: &[&str] = &["event", "handler_id", "restrictions", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTargetProhibitionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub restrictions: Value,
    pub schema_version: u16,
}

pub fn parse_ability_static_target_prohibition_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticTargetProhibitionV1Spec> {
    parse_strict_node::<AbilityStaticTargetProhibitionV1Spec>(schema_version, value, "ability.static.target-prohibition.v1", KEYS_02)
}

// [03] activation.catalog.pinned.v1 (template: fixed-owner-zone-move-b82cb551765b1cd5-v1)
const KEYS_03: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    parse_strict_node::<ActivationCatalogPinnedV1Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_03)
}

// [04] activation.catalog.pinned.v1 (template: fixed-target-characteristic-set-v1-source-tapped)
const KEYS_04: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_2_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV12Spec> {
    parse_strict_node::<ActivationCatalogPinnedV12Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_04)
}

// [05] activation.catalog.pinned.v1 (template: tap-target-creature-v3)
const KEYS_05: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV13Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_3_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV13Spec> {
    parse_strict_node::<ActivationCatalogPinnedV13Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_05)
}

// [06] resolve_stack_counter_followup (template: fixed-stack-counter-mana-value-followup-v1)
const KEYS_06: &[&str] = &["handler_id", "op", "result", "schema_version", "stack"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ResolveStackCounterFollowupSpec {
    pub handler_id: String,
    pub op: String,
    pub result: String,
    pub schema_version: u16,
    pub stack: String,
}

pub fn parse_resolve_stack_counter_followup_spec(schema_version: u16, value: &Value) -> LoweringResult<ResolveStackCounterFollowupSpec> {
    parse_strict_node::<ResolveStackCounterFollowupSpec>(schema_version, value, "resolve_stack_counter_followup", KEYS_06)
}

// [07] replacement.zone.external-entry-tapped.v1 (template: external-entry-tapped-v1)
const KEYS_07: &[&str] = &["event", "handler_id", "schema_version", "source_relation", "types_any"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneExternalEntryTappedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub source_relation: String,
    pub types_any: Value,
}

pub fn parse_replacement_zone_external_entry_tapped_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneExternalEntryTappedV1Spec> {
    parse_strict_node::<ReplacementZoneExternalEntryTappedV1Spec>(schema_version, value, "replacement.zone.external-entry-tapped.v1", KEYS_07)
}

// [08] continuous.attached.fixed-characteristics.v1 (template: static-attached-characteristics-bound-rules-v1)
const KEYS_08: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    parse_strict_node::<ContinuousAttachedFixedCharacteristicsV1Spec>(schema_version, value, "continuous.attached.fixed-characteristics.v1", KEYS_08)
}

// [09] modify_stats_until_end_of_turn (template: fixed-typed-effect-public-state-source-zone-trigger-v1)
const KEYS_09: &[&str] = &["card", "handler_id", "op", "power", "schema_version", "toughness"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub power: i64,
    pub schema_version: u16,
    pub toughness: i64,
}

pub fn parse_modify_stats_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_node::<ModifyStatsUntilEndOfTurnSpec>(schema_version, value, "modify_stats_until_end_of_turn", KEYS_09)
}

// [10] mill (template: fixed-typed-effect-source-combat-damage-player-trigger-v1)
const KEYS_10: &[&str] = &["count", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: Value,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_mill_spec(schema_version: u16, value: &Value) -> LoweringResult<MillSpec> {
    parse_strict_node::<MillSpec>(schema_version, value, "mill", KEYS_10)
}

// [11] activation.catalog.pinned.v1 (template: fixed-power-toughness-switch-v1)
const KEYS_11: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV14Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_4_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV14Spec> {
    parse_strict_node::<ActivationCatalogPinnedV14Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_11)
}

// [12] cast_targeted_graveyard_spell (template: source-entry-targeted-paid-graveyard-cast-v1)
const KEYS_12: &[&str] = &["any_type_paid_cast_version", "card", "exile_on_graveyard", "handler_id", "op", "owner_relation", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastTargetedGraveyardSpellSpec {
    pub any_type_paid_cast_version: i64,
    pub card: String,
    pub exile_on_graveyard: bool,
    pub handler_id: String,
    pub op: String,
    pub owner_relation: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_cast_targeted_graveyard_spell_spec(schema_version: u16, value: &Value) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    parse_strict_node::<CastTargetedGraveyardSpellSpec>(schema_version, value, "cast_targeted_graveyard_spell", KEYS_12)
}

// [13] phase_out_permanent (template: fixed-typed-effect-step-trigger-v1)
const KEYS_13: &[&str] = &["handler_id", "op", "schema_version", "subject"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub subject: String,
}

pub fn parse_phase_out_permanent_spec(schema_version: u16, value: &Value) -> LoweringResult<PhaseOutPermanentSpec> {
    parse_strict_node::<PhaseOutPermanentSpec>(schema_version, value, "phase_out_permanent", KEYS_13)
}

// [14] offer_optional_mana_payment (template: fixed-typed-effect-source-attacks-trigger-v1)
const KEYS_14: &[&str] = &["handler_id", "op", "payment", "player", "reflexive_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub handler_id: String,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: u16,
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_node::<OfferOptionalManaPaymentSpec>(schema_version, value, "offer_optional_mana_payment", KEYS_14)
}

// [15] apply_source_characteristics_until_end_of_turn (template: fixed-resolution-characteristics-v2)
const KEYS_15: &[&str] = &["card", "characteristics", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub card: String,
    pub characteristics: Value,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_node::<ApplySourceCharacteristicsUntilEndOfTurnSpec>(schema_version, value, "apply_source_characteristics_until_end_of_turn", KEYS_15)
}

// [16] ability.static.as-unblocked-assignment.v1 (template: static-as-unblocked-assignment-v1)
const KEYS_16: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticAsUnblockedAssignmentV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_as_unblocked_assignment_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticAsUnblockedAssignmentV1Spec> {
    parse_strict_node::<AbilityStaticAsUnblockedAssignmentV1Spec>(schema_version, value, "ability.static.as-unblocked-assignment.v1", KEYS_16)
}

// [17] choose_permanents_to_keep_by_type (template: keep-creature-or-planeswalker-and-restrict-casting-v1)
const KEYS_17: &[&str] = &["handler_id", "mode", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoosePermanentsToKeepByTypeSpec {
    pub handler_id: String,
    pub mode: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_choose_permanents_to_keep_by_type_spec(schema_version: u16, value: &Value) -> LoweringResult<ChoosePermanentsToKeepByTypeSpec> {
    parse_strict_node::<ChoosePermanentsToKeepByTypeSpec>(schema_version, value, "choose_permanents_to_keep_by_type", KEYS_17)
}

// [18] exile_all (template: airbend-optional-creature-entry-v1)
const KEYS_18: &[&str] = &["airbend_selected_permanents", "cards", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileAllSpec {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_exile_all_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileAllSpec> {
    parse_strict_node::<ExileAllSpec>(schema_version, value, "exile_all", KEYS_18)
}

// [19] activation.catalog.pinned.v1 (template: place-fixed-counter-target-creature-another-v1)
const KEYS_19: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV15Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_5_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV15Spec> {
    parse_strict_node::<ActivationCatalogPinnedV15Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_19)
}

// [20] offer_optional_mana_payment (template: fixed-source-maintenance-v1)
const KEYS_20: &[&str] = &["handler_id", "op", "payment", "player", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment2Spec {
    pub handler_id: String,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_offer_optional_mana_payment_2_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferOptionalManaPayment2Spec> {
    parse_strict_node::<OfferOptionalManaPayment2Spec>(schema_version, value, "offer_optional_mana_payment", KEYS_20)
}

// [21] offer_optional_effect (template: fixed-typed-effect-public-cycle-trigger-v1)
const KEYS_21: &[&str] = &["effects", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    parse_strict_node::<OfferOptionalEffectSpec>(schema_version, value, "offer_optional_effect", KEYS_21)
}

// [22] move_public_zone_set (template: fixed-effect-clause-sequence-v1)
const KEYS_22: &[&str] = &["handler_id", "op", "schema_version", "set", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MovePublicZoneSetSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub set: Value,
    pub source: String,
}

pub fn parse_move_public_zone_set_spec(schema_version: u16, value: &Value) -> LoweringResult<MovePublicZoneSetSpec> {
    parse_strict_node::<MovePublicZoneSetSpec>(schema_version, value, "move_public_zone_set", KEYS_22)
}

// [23] untap (template: fixed-typed-effect-public-attack-trigger-v1)
const KEYS_23: &[&str] = &["extra_combat_after_untap", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub extra_combat_after_untap: Value,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_untap_spec(schema_version: u16, value: &Value) -> LoweringResult<UntapSpec> {
    parse_strict_node::<UntapSpec>(schema_version, value, "untap", KEYS_23)
}

// [24] creature_power_damage (template: fixed-typed-effect-public-attack-trigger-v1)
const KEYS_24: &[&str] = &["handler_id", "kind", "op", "schema_version", "source", "source_lki", "target", "target_must_be_creature"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub handler_id: String,
    pub kind: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub source_lki: Value,
    pub target: String,
    pub target_must_be_creature: bool,
}

pub fn parse_creature_power_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<CreaturePowerDamageSpec> {
    parse_strict_node::<CreaturePowerDamageSpec>(schema_version, value, "creature_power_damage", KEYS_24)
}

// [25] tap (template: fixed-typed-effect-public-attack-trigger-v1)
const KEYS_25: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_tap_spec(schema_version: u16, value: &Value) -> LoweringResult<TapSpec> {
    parse_strict_node::<TapSpec>(schema_version, value, "tap", KEYS_25)
}

// [26] activation.catalog.pinned.v1 (template: regenerate-target-creature-v1)
const KEYS_26: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV16Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_6_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV16Spec> {
    parse_strict_node::<ActivationCatalogPinnedV16Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_26)
}

// [27] ability.static.declaration-restriction.v1 (template: intrinsic-defender-most-creatures-v1)
const KEYS_27: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_declaration_restriction_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    parse_strict_node::<AbilityStaticDeclarationRestrictionV1Spec>(schema_version, value, "ability.static.declaration-restriction.v1", KEYS_27)
}

// [28] choose_objects (template: end-step-total-toughness-10-20-40-v1)
const KEYS_28: &[&str] = &["end_step_total_toughness_thresholds", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseObjectsSpec {
    pub end_step_total_toughness_thresholds: i64,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_choose_objects_spec(schema_version: u16, value: &Value) -> LoweringResult<ChooseObjectsSpec> {
    parse_strict_node::<ChooseObjectsSpec>(schema_version, value, "choose_objects", KEYS_28)
}

// [29] ability.activated.mana.fixed-output.v1 (template: activated-mana-fixed-output-v1)
const KEYS_29: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_node::<AbilityActivatedManaFixedOutputV1Spec>(schema_version, value, "ability.activated.mana.fixed-output.v1", KEYS_29)
}

// [30] ability.static.controller-turn-player-hexproof.v1 (template: controller-turn-player-and-source-hexproof-v1)
const KEYS_30: &[&str] = &["event", "handler_id", "keyword", "schema_version", "source_condition"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticControllerTurnPlayerHexproofV1Spec {
    pub event: String,
    pub handler_id: String,
    pub keyword: String,
    pub schema_version: u16,
    pub source_condition: Value,
}

pub fn parse_ability_static_controller_turn_player_hexproof_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticControllerTurnPlayerHexproofV1Spec> {
    parse_strict_node::<AbilityStaticControllerTurnPlayerHexproofV1Spec>(schema_version, value, "ability.static.controller-turn-player-hexproof.v1", KEYS_30)
}

// [31] untap (template: fixed-typed-effect-spell-cast-trigger-v1)
const KEYS_31: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Untap2Spec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_untap_2_spec(schema_version: u16, value: &Value) -> LoweringResult<Untap2Spec> {
    parse_strict_node::<Untap2Spec>(schema_version, value, "untap", KEYS_31)
}

// [32] activation.catalog.pinned.v1 (template: fixed-owner-zone-move-eea4abf3b9874aae-v1)
const KEYS_32: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV17Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_7_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV17Spec> {
    parse_strict_node::<ActivationCatalogPinnedV17Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_32)
}

// [33] continuous.characteristics.fixed-public-state.v2 (template: continuous-public-conditional-typed-grant-v1)
const KEYS_33: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV2Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_state_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV2Spec> {
    parse_strict_node::<ContinuousCharacteristicsFixedPublicStateV2Spec>(schema_version, value, "continuous.characteristics.fixed-public-state.v2", KEYS_33)
}

// [34] activation.catalog.pinned.v1 (template: fixed-source-characteristics-until-end-of-turn-v1)
const KEYS_34: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV18Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_8_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV18Spec> {
    parse_strict_node::<ActivationCatalogPinnedV18Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_34)
}

// [35] apply_source_characteristics_until_end_of_turn (template: crew-saddle-contributor-bonus-v1)
const KEYS_35: &[&str] = &["base_power", "base_toughness", "card", "handler_id", "keywords", "op", "power", "schema_version", "set_card_types", "set_colors", "set_subtypes", "toughness"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn2Spec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub handler_id: String,
    pub keywords: Value,
    pub op: String,
    pub power: i64,
    pub schema_version: u16,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_2_spec(schema_version: u16, value: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn2Spec> {
    parse_strict_node::<ApplySourceCharacteristicsUntilEndOfTurn2Spec>(schema_version, value, "apply_source_characteristics_until_end_of_turn", KEYS_35)
}

// [36] create_token (template: controlled-creature-departure-counter-mutagen-v1)
const KEYS_36: &[&str] = &["characteristics", "controller", "handler_id", "name", "op", "quantity", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub handler_id: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub schema_version: u16,
}

pub fn parse_create_token_spec(schema_version: u16, value: &Value) -> LoweringResult<CreateTokenSpec> {
    parse_strict_node::<CreateTokenSpec>(schema_version, value, "create_token", KEYS_36)
}

// [37] ability.static.declaration-restriction.v1 (template: global-source-controller-attack-v1)
const KEYS_37: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV12Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_declaration_restriction_v1_2_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticDeclarationRestrictionV12Spec> {
    parse_strict_node::<AbilityStaticDeclarationRestrictionV12Spec>(schema_version, value, "ability.static.declaration-restriction.v1", KEYS_37)
}

// [38] ability.static.conditional-flash.v1 (template: conditional-self-flash-v1)
const KEYS_38: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticConditionalFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub source_condition: Value,
}

pub fn parse_ability_static_conditional_flash_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticConditionalFlashV1Spec> {
    parse_strict_node::<AbilityStaticConditionalFlashV1Spec>(schema_version, value, "ability.static.conditional-flash.v1", KEYS_38)
}

// [39] ability.activated.mana.fixed-output.v1 (template: activated-mana-restricted-fixed-output-v1)
const KEYS_39: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV12Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_fixed_output_v1_2_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV12Spec> {
    parse_strict_node::<AbilityActivatedManaFixedOutputV12Spec>(schema_version, value, "ability.activated.mana.fixed-output.v1", KEYS_39)
}

// [40] offer_optional_mana_payment (template: fixed-reflexive-payment-63f5ad91bd0677b1-v1)
const KEYS_40: &[&str] = &["handler_id", "op", "payment", "player", "reflexive_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment3Spec {
    pub handler_id: String,
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: u16,
}

pub fn parse_offer_optional_mana_payment_3_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferOptionalManaPayment3Spec> {
    parse_strict_node::<OfferOptionalManaPayment3Spec>(schema_version, value, "offer_optional_mana_payment", KEYS_40)
}

// [41] self_zone_move (template: fixed-typed-effect-step-trigger-v1)
const KEYS_41: &[&str] = &["destination", "fixed_source_sacrifice_version", "handler_id", "op", "origin", "schema_version", "source_form", "tapped"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfZoneMoveSpec {
    pub destination: String,
    pub fixed_source_sacrifice_version: i64,
    pub handler_id: String,
    pub op: String,
    pub origin: String,
    pub schema_version: u16,
    pub source_form: String,
    pub tapped: bool,
}

pub fn parse_self_zone_move_spec(schema_version: u16, value: &Value) -> LoweringResult<SelfZoneMoveSpec> {
    parse_strict_node::<SelfZoneMoveSpec>(schema_version, value, "self_zone_move", KEYS_41)
}

// [42] modification.cast-cost.targeted-fixed.v1 (template: self-target-fixed-generic-reduction-v2)
const KEYS_42: &[&str] = &["event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostTargetedFixedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_modification_cast_cost_targeted_fixed_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationCastCostTargetedFixedV1Spec> {
    parse_strict_node::<ModificationCastCostTargetedFixedV1Spec>(schema_version, value, "modification.cast-cost.targeted-fixed.v1", KEYS_42)
}

// [43] activation.catalog.pinned.v1 (template: temporary-source-color-choice-v1)
const KEYS_43: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV19Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_9_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV19Spec> {
    parse_strict_node::<ActivationCatalogPinnedV19Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_43)
}

// [44] ability.activated.mana.fixed-output.v1 (template: activated-mana-fixed-output-v1)
const KEYS_44: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV13Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_fixed_output_v1_3_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV13Spec> {
    parse_strict_node::<AbilityActivatedManaFixedOutputV13Spec>(schema_version, value, "ability.activated.mana.fixed-output.v1", KEYS_44)
}

// [45] activation.catalog.pinned.v1 (template: tap-target-creature-toughness-2-or-less-v3)
const KEYS_45: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV110Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_activation_catalog_pinned_v1_10_spec(schema_version: u16, value: &Value) -> LoweringResult<ActivationCatalogPinnedV110Spec> {
    parse_strict_node::<ActivationCatalogPinnedV110Spec>(schema_version, value, "activation.catalog.pinned.v1", KEYS_45)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"count": {"maximum": 1, "minimum": 1}, "destination": "hand", "handler_id": "search", "op": "search", "qualification": {"query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}, "schema_version": 3, "type_or_keyword": {"keyword": "flash", "type": "instant"}}, "reveal": true, "schema_version": 7, "selector": {"predicate": "qualified_library_query"}, "shuffle_after": true, "zone": "library"});
        let parsed = parse_search_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.target-prohibition.v1", "restrictions": [{"affected": "controlled_creatures", "colors_any": ["U"], "colors_none": [], "controller_relation": "any", "kinds": ["spell"], "schema_version": 1, "subtypes_all": [], "types_all": []}, {"affected": "controlled_creatures", "colors_any": ["U"], "colors_none": [], "controller_relation": "any", "kinds": ["ability"], "schema_version": 1, "subtypes_all": [], "types_all": []}], "schema_version": 6});
        let parsed = parse_ability_static_target_prohibition_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "81f022a7-fd19-4340-b8a0-6b11ab3e9d91:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{6}, Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Choose target creature or planeswalker an opponent controls. Its owner shuffles it into their library.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 6, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{6}, Sacrifice this creature: Choose target creature or planeswalker an opponent controls. Its owner shuffles it into their library.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller_relation": "opponent", "count": 1, "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "81f44bac-d28c-4dc1-922c-f4ebda817276:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target creature gets +1/-1 for as long as this artifact remains tapped.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}, {T}: Target creature gets +1/-1 for as long as this artifact remains tapped.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "public_query_count", "maximum": null, "minimum": 1, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}}], "activation_limit": null, "builtin_semantic_key": "81f5c70f-fbb1-4b3a-a048-1f4602adfa0e:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Tap target creature. Activate only if you control a creature with flying.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}, {T}: Tap target creature. Activate only if you control a creature with flying.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_3_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"handler_id": "resolve_stack_counter_followup", "op": "resolve_stack_counter_followup", "result": "treasure", "schema_version": 6, "stack": "$target.0"});
        let parsed = parse_resolve_stack_counter_followup_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "zone.change", "handler_id": "replacement.zone.external-entry-tapped.v1", "schema_version": 6, "source_relation": "opponents", "types_any": ["artifact", "creature", "land"]});
        let parsed = parse_replacement_zone_external_entry_tapped_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"relation": "source_attached_object", "types_all": ["creature"]}, "event": "characteristics.evaluate", "handler_id": "continuous.attached.fixed-characteristics.v1", "modifier": {"add_abilities": ["Flying"], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 2, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 2, "type_operations": []}, "schema_version": 6});
        let parsed = parse_continuous_attached_fixed_characteristics_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "modify_stats_until_end_of_turn", "op": "modify_stats_until_end_of_turn", "power": -3, "schema_version": 6, "toughness": -3});
        let parsed = parse_modify_stats_until_end_of_turn_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"count": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "handler_id": "mill", "op": "mill", "player": "$context.target", "schema_version": 6});
        let parsed = parse_mill_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "821ce349-5379-4415-89e2-224e21dda24b:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{B}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature gets +1/-1 until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 1, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{B}: This creature gets +1/-1 until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_4_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"any_type_paid_cast_version": 1, "card": "$target.0", "exile_on_graveyard": true, "handler_id": "cast_targeted_graveyard_spell", "op": "cast_targeted_graveyard_spell", "owner_relation": "any", "player": "$controller", "schema_version": 6});
        let parsed = parse_cast_targeted_graveyard_spell_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "phase_out_permanent", "op": "phase_out_permanent", "schema_version": 6, "subject": "source"});
        let parsed = parse_phase_out_permanent_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "offer_optional_mana_payment", "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "tap", "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": "$source.zone_object", "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": ["merfolk"], "supertypes_all": [], "tapped": false, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "requirements": null, "schema_version": 3}, "player": "$controller", "reflexive_program": {"effects": [{"card": "$target.0", "controller": "$controller", "op": "reanimate", "tapped": false}], "kind": "reflexive_trigger_program", "mechanic_ids": ["fixed-target-reanimation", "cr-115-targets"], "schema_version": 1, "target_schema": {"categories": ["card"], "count": 1, "mana_value_max": 3, "owner_relation": "you", "types_any": ["creature"], "zones": ["graveyard"]}}, "schema_version": 6});
        let parsed = parse_offer_optional_mana_payment_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "characteristics": {"base_power": 5, "base_toughness": 5, "card_types": ["Creature"], "colors": ["U"], "creature_subtypes": ["Serpent"], "keywords": [], "remove_all_abilities": false, "retain_creature_subtypes": false, "retain_types": false, "schema_version": 2}, "handler_id": "apply_source_characteristics_until_end_of_turn", "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 6});
        let parsed = parse_apply_source_characteristics_until_end_of_turn_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"event": "characteristics.evaluate", "fragment": {"kind": "as_unblocked_assignment", "value": {"schema_version": 1}}, "handler_id": "ability.static.as-unblocked-assignment.v1", "schema_version": 6});
        let parsed = parse_ability_static_as_unblocked_assignment_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "choose_permanents_to_keep_by_type", "mode": "creature_or_planeswalker_self_choice", "op": "choose_permanents_to_keep_by_type", "player": "$controller", "schema_version": 6});
        let parsed = parse_choose_permanents_to_keep_by_type_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"airbend_selected_permanents": 2, "cards": "$targets", "handler_id": "exile_all", "op": "exile_all", "schema_version": 6});
        let parsed = parse_exile_all_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "82321fa9-7a95-4c9d-988e-2140eaf1a083:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put a shadow counter on another target creature. Activate only as a sorcery.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}: Put a shadow counter on another target creature. Activate only as a sorcery.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "source_exclusion": true, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_5_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "offer_optional_mana_payment", "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "sacrifice", "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["land"], "zones": ["battlefield"]}, "requirements": null, "schema_version": 2}, "player": "$controller", "schema_version": 6, "source": "$source.zone_object"});
        let parsed = parse_offer_optional_mana_payment_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"effects": [{"count": {"maximum": 1, "minimum": 1}, "destination": "hand", "op": "search", "reveal": true, "selector": {"supertypes": ["basic"], "types": ["land"]}, "shuffle_after": true, "zone": "library"}], "handler_id": "offer_optional_effect", "op": "offer_optional_effect", "player": "$controller", "schema_version": 6});
        let parsed = parse_offer_optional_effect_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "move_public_zone_set", "op": "move_public_zone_set", "schema_version": 6, "set": {"battlefield_controller": "owner", "battlefield_tapped": true, "destination": "battlefield", "exclude_source": false, "origin": "graveyard", "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["zombie"], "supertypes_all": [], "tapped": null, "token": false, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "relation_axis": "owner", "schema_version": 3, "seat_relation": "actor", "target_seat": null}, "source": "$source"});
        let parsed = parse_move_public_zone_set_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"extra_combat_after_untap": {"first_combat_equipped_attacker": {"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 1}, "schema_version": 8}, "handler_id": "untap", "op": "untap", "schema_version": 6});
        let parsed = parse_untap_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "creature_power_damage", "kind": "fight", "op": "creature_power_damage", "schema_version": 6, "source": "$target.0", "source_lki": null, "target": "$target.1", "target_must_be_creature": true});
        let parsed = parse_creature_power_damage_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "tap", "op": "tap", "schema_version": 6});
        let parsed = parse_tap_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "8262dbb3-7abb-4de8-9a1d-edee71906a10:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "Return this enchantment to its owner's hand", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Regenerate target creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Return this enchantment to its owner's hand: Regenerate target creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_hand_return": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_6_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": {"kind": "player_state", "player": "defending_player", "state": "most_creatures"}, "count": 0, "declarations": ["block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "source_option", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-defender-most-creatures-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 6});
        let parsed = parse_ability_static_declaration_restriction_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"end_step_total_toughness_thresholds": 1, "handler_id": "choose_objects", "op": "choose_objects", "schema_version": 6});
        let parsed = parse_choose_objects_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab2", "cost_text": "Pay 3 life", "effect_text": "Add {R}.", "life_payment": 3, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}], "oracle_line": "Pay 3 life: Add {R}.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 6});
        let parsed = parse_ability_activated_mana_fixed_output_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.controller-turn-player-hexproof.v1", "keyword": "hexproof", "schema_version": 6, "source_condition": {"amount": null, "counter_name": null, "kind": "controller_turn", "schema_version": 1}});
        let parsed = parse_ability_static_controller_turn_player_hexproof_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"card": "$source.zone_object", "handler_id": "untap", "op": "untap", "schema_version": 6});
        let parsed = parse_untap_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "829436df-a48b-4535-84ec-64682a16949b:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}{U}{U}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Put enchanted creature into its owner's library third from the top.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 2, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}{U}{U}: Put enchanted creature into its owner's library third from the top.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_7_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-state.v2", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "static_component", "value": {"event": "characteristics.evaluate", "grant_timestamp": null, "schema_version": 3, "semantic_key": "829a4110-9209-45e9-b1a5-25e005711118:static:granted:front:n4"}}], "power": 0, "toughness": 0}, "schema_version": 6, "source_condition": {"amount": null, "counter_name": null, "kind": "attached_matches_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["equipment"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "quantity": null, "schema_version": 2}, "target": {"exclude_source": false, "kind": "attached", "predicate": null, "target_controller": null, "types_all": []}});
        let parsed = parse_continuous_characteristics_fixed_public_state_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "829d2e11-192f-4093-99f8-e13767b321a2:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Add {C}.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": true, "mana_spend_restriction": null, "oracle_line": "{T}: Add {C}.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_8_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"base_power": null, "base_toughness": null, "card": "$event.power_cost_permanent", "handler_id": "apply_source_characteristics_until_end_of_turn", "keywords": ["Flying"], "op": "apply_source_characteristics_until_end_of_turn", "power": 0, "schema_version": 6, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 0});
        let parsed = parse_apply_source_characteristics_until_end_of_turn_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"characteristics": {"activated_ability_profile": "one_tap_sac_target_counter_v1", "display_text": "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.", "literal_token_name_version": 1, "type_line": "Token Artifact — Mutagen"}, "controller": "$controller", "handler_id": "create_token", "name": "Mutagen Token", "op": "create_token", "quantity": 1, "schema_version": 6});
        let parsed = parse_create_token_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": "source_controller", "scope": "global", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "global-source-controller-attack-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 6});
        let parsed = parse_ability_static_declaration_restriction_v1_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.permission", "handler_id": "ability.static.conditional-flash.v1", "schema_version": 6, "source_condition": {"amount": 2, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": false, "types_all": [], "types_any": ["instant", "sorcery"], "zones": ["graveyard"]}, "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}});
        let parsed = parse_ability_static_conditional_flash_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add {C}{C}. Spend this mana only to cast Myr spells or activate abilities of Myr.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 2, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {C}{C}. Spend this mana only to cast Myr spells or activate abilities of Myr.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.subtypes_any=myr|spell.subtypes_any=myr", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 6});
        let parsed = parse_ability_activated_mana_fixed_output_v1_2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "offer_optional_mana_payment", "op": "offer_optional_mana_payment", "payment": {"amount": 1, "kind": "sacrifice", "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": "$source.zone_object", "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["battlefield"]}, "requirements": null, "schema_version": 6}, "player": "$controller", "reflexive_program": {"effects": [{"card": "$target.0", "op": "destroy"}], "kind": "reflexive_trigger_program", "mechanic_ids": ["destroy", "cr-115-targets"], "schema_version": 1, "target_schema": {"categories": ["permanent"], "count": 1, "types_none": ["land"], "zones": ["battlefield"]}}, "schema_version": 6});
        let parsed = parse_offer_optional_mana_payment_3_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"destination": "graveyard", "fixed_source_sacrifice_version": 1, "handler_id": "self_zone_move", "op": "self_zone_move", "origin": "battlefield", "schema_version": 6, "source_form": "permanent", "tapped": false});
        let parsed = parse_self_zone_move_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.cost.modify", "handler_id": "modification.cast-cost.targeted-fixed.v1", "modifier": {"generic": -3, "schema_version": 2, "subject": "spell_target", "target_schema": {"categories": ["permanent"], "count": 1, "state_predicate": {"counter_name": null, "entered_this_turn": false, "minimum_counter_count": null, "tapped": true}, "types_any": ["creature"], "zones": ["battlefield"]}}, "schema_version": 6});
        let parsed = parse_modification_cast_cost_targeted_fixed_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "82c583ab-8158-4074-a3ff-b7a05ecc8ab1:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{G}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature becomes the color of your choice until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 1, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{G}: This creature becomes the color of your choice until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_9_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "cost_text": "Sacrifice this creature", "effect_text": "Add {C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 1, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "Sacrifice this creature: Add {C}.", "sacrifice_source": true, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 6});
        let parsed = parse_ability_activated_mana_fixed_output_v1_3_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "82d4d70b-afb9-4ae7-8f30-16bc64dccf3e:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Tap target creature with toughness 2 or less.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Tap target creature with toughness 2 or less.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "numeric_characteristic": {"characteristic": "toughness", "comparison": "at_most", "value": 2}, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        let parsed = parse_activation_catalog_pinned_v1_10_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"count": {"maximum": 1, "minimum": 1}, "destination": "hand", "handler_id": "search", "op": "search", "qualification": {"query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}, "schema_version": 3, "type_or_keyword": {"keyword": "flash", "type": "instant"}}, "reveal": true, "schema_version": 7, "selector": {"predicate": "qualified_library_query"}, "shuffle_after": true, "zone": "library"});
        assert!(parse_search_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_search_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.target-prohibition.v1", "restrictions": [{"affected": "controlled_creatures", "colors_any": ["U"], "colors_none": [], "controller_relation": "any", "kinds": ["spell"], "schema_version": 1, "subtypes_all": [], "types_all": []}, {"affected": "controlled_creatures", "colors_any": ["U"], "colors_none": [], "controller_relation": "any", "kinds": ["ability"], "schema_version": 1, "subtypes_all": [], "types_all": []}], "schema_version": 6});
        assert!(parse_ability_static_target_prohibition_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_ability_static_target_prohibition_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "81f022a7-fd19-4340-b8a0-6b11ab3e9d91:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{6}, Sacrifice this creature", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Choose target creature or planeswalker an opponent controls. Its owner shuffles it into their library.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 6, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{6}, Sacrifice this creature: Choose target creature or planeswalker an opponent controls. Its owner shuffles it into their library.", "sacrifice_source": true, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller_relation": "opponent", "count": 1, "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        assert!(parse_activation_catalog_pinned_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "81f44bac-d28c-4dc1-922c-f4ebda817276:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target creature gets +1/-1 for as long as this artifact remains tapped.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}, {T}: Target creature gets +1/-1 for as long as this artifact remains tapped.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        assert!(parse_activation_catalog_pinned_v1_2_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_2_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "public_query_count", "maximum": null, "minimum": 1, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}}], "activation_limit": null, "builtin_semantic_key": "81f5c70f-fbb1-4b3a-a048-1f4602adfa0e:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}{W}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Tap target creature. Activate only if you control a creature with flying.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}{W}, {T}: Tap target creature. Activate only if you control a creature with flying.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 6});
        assert!(parse_activation_catalog_pinned_v1_3_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_activation_catalog_pinned_v1_3_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"handler_id": "resolve_stack_counter_followup", "op": "resolve_stack_counter_followup", "result": "treasure", "schema_version": 6, "stack": "$target.0"});
        assert!(parse_resolve_stack_counter_followup_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_resolve_stack_counter_followup_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "zone.change", "handler_id": "replacement.zone.external-entry-tapped.v1", "schema_version": 6, "source_relation": "opponents", "types_any": ["artifact", "creature", "land"]});
        assert!(parse_replacement_zone_external_entry_tapped_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_replacement_zone_external_entry_tapped_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"condition": {"relation": "source_attached_object", "types_all": ["creature"]}, "event": "characteristics.evaluate", "handler_id": "continuous.attached.fixed-characteristics.v1", "modifier": {"add_abilities": ["Flying"], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 2, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 2, "type_operations": []}, "schema_version": 6});
        assert!(parse_continuous_attached_fixed_characteristics_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_continuous_attached_fixed_characteristics_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"card": "$target.0", "handler_id": "modify_stats_until_end_of_turn", "op": "modify_stats_until_end_of_turn", "power": -3, "schema_version": 6, "toughness": -3});
        assert!(parse_modify_stats_until_end_of_turn_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_modify_stats_until_end_of_turn_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"count": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_event_amount", "schema_version": 1}, "handler_id": "mill", "op": "mill", "player": "$context.target", "schema_version": 6});
        assert!(parse_mill_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_mill_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"count": {"maximum": 1, "minimum": 1}, "destination": "hand", "handler_id": "search", "op": "search", "qualification": {"query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}, "schema_version": 3, "type_or_keyword": {"keyword": "flash", "type": "instant"}}, "reveal": true, "schema_version": 7, "selector": {"predicate": "qualified_library_query"}, "shuffle_after": true, "zone": "library"});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_search_spec(6, &bad_hid).is_err());
        assert!(parse_search_spec(6, &json!([])).is_err());
    }
}
