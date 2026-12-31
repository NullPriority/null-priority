//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `6`/`7`,
//! slice `[45:90]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8u_04_bulk_sing_12.json`).
//!
//! Covered singleton specs (45 distinct handler_ids, 45 unique cards):
//!  1. `predefined-monster-role-stats-same-target-v1` (oracle `646a2371...`) -> `PredefinedMonsterRoleStatsSameTargetV1Spec`
//!  2. `p2-b7-41-brightflame-v1` (oracle `6473eac1...`) -> `P2B741BrightflameV1Spec`
//!  3. `linked-return-subtype-counter-v1` (oracle `64824ae5...`) -> `LinkedReturnSubtypeCounterV1Spec`
//!  4. `fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1` (oracle `6487fc1b...`) -> `FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec`
//!  5. `static-double-chosen-source-subtype-v1` (oracle `649e4969...`) -> `StaticDoubleChosenSourceSubtypeV1Spec`
//!  6. `create-token-then-attach-source-v1` (oracle `64c7e03d...`) -> `CreateTokenThenAttachSourceV1Spec`
//!  7. `attached-attacker-opponent-pump-or-loss-v1` (oracle `64c986f0...`) -> `AttachedAttackerOpponentPumpOrLossV1Spec`
//!  8. `mardu-attack-trigger-multiplier-v1` (oracle `64df560a...`) -> `MarduAttackTriggerMultiplierV1Spec`
//!  9. `fixed-choose-one-modal-5be0dd76fec5f49d-v1` (oracle `64e3791b...`) -> `FixedChooseOneModal5be0dd76fec5f49dV1Spec`
//! 10. `return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1` (oracle `6522070b...`) -> `ReturnTargetCreatureYouAnotherV2FixedUpTo1TaSpec`
//! 11. `loyalty-target-opponent-draw-loss-emblem-v1` (oracle `65481ae1...`) -> `LoyaltyTargetOpponentDrawLossEmblemV1Spec`
//! 12. `etb-each-may-discard-search-basic-v1` (oracle `65bc4f8a...`) -> `EtbEachMayDiscardSearchBasicV1Spec`
//! 13. `attached-instead-fixed-stats-v1` (oracle `65d6eae4...`) -> `AttachedInsteadFixedStatsV1Spec`
//! 14. `self-spell-creature-type-count-discount-v1` (oracle `65d9b8b6...`) -> `SelfSpellCreatureTypeCountDiscountV1Spec`
//! 15. `fixed-hand-historic-cycling-grant-v1` (oracle `65ea3638...`) -> `FixedHandHistoricCyclingGrantV1Spec`
//! 16. `fixed-nontoken-graveyard-owner-loss-v1` (oracle `65f1bebb...`) -> `FixedNontokenGraveyardOwnerLossV1Spec`
//! 17. `spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1` (oracle `65f1dd09...`) -> `SpellAdditionalCostFixedDiscardCardV1AnnouncSpec`
//! 18. `base-power-zero-combat-token-counters-v1` (oracle `65fb0e20...`) -> `BasePowerZeroCombatTokenCountersV1Spec`
//! 19. `linked-death-exile-entry-v1` (oracle `660f370a...`) -> `LinkedDeathExileEntryV1Spec`
//! 20. `counter-different-name-exile-cast-v1` (oracle `6623cb85...`) -> `CounterDifferentNameExileCastV1Spec`
//! 21. `place-fixed-counter-attached-enchanted_object-permanent-v1` (oracle `6629e5f3...`) -> `PlaceFixedCounterAttachedEnchantedObjectPermSpec`
//! 22. `committed-death-linked-copy-v1` (oracle `663d451b...`) -> `CommittedDeathLinkedCopyV1Spec`
//! 23. `spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2` (oracle `66499407...`) -> `SpellAdditionalCostFixedAlternativeFixedSacrSpec`
//! 24. `fixed-typed-effect-source-counterless-death-stun-return-v1` (oracle `6662968e...`) -> `FixedTypedEffectSourceCounterlessDeathStunReSpec`
//! 25. `fixed-mixed-zone-exile-v1` (oracle `6679b462...`) -> `FixedMixedZoneExileV1Spec`
//! 26. `p2-b4-37-arahbo-eminence-v1` (oracle `66944a11...`) -> `P2B437ArahboEminenceV1Spec`
//! 27. `verse-counter-sac-prevent-divided-damage-v1` (oracle `66a3ffde...`) -> `VerseCounterSacPreventDividedDamageV1Spec`
//! 28. `temporary-target-wall-cant-block-eot-v2` (oracle `66aa6905...`) -> `TemporaryTargetWallCantBlockEotV2Spec`
//! 29. `damage-turn-controller-outcome-protection-v1` (oracle `66ca8a60...`) -> `DamageTurnControllerOutcomeProtectionV1Spec`
//! 30. `ring-then-legendary-creature-shared-color-search-v1` (oracle `66e42be3...`) -> `RingThenLegendaryCreatureSharedColorSearchV1Spec`
//! 31. `damage-quantity-double-static-v1` (oracle `66f9f325...`) -> `DamageQuantityDoubleStaticV1Spec`
//! 32. `spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1` (oracle `670cf656...`) -> `SpellAdditionalCostFixedAlternativeFixedSacr32Spec`
//! 33. `paid-colors-library-exile-cast-v2` (oracle `67183256...`) -> `PaidColorsLibraryExileCastV2Spec`
//! 34. `regenerate-target-elf-another-v1` (oracle `6734497c...`) -> `RegenerateTargetElfAnotherV1Spec`
//! 35. `fixed-choose-one-modal-f67e334154796962-v1` (oracle `674202f0...`) -> `FixedChooseOneModalF67e334154796962V1Spec`
//! 36. `entry-faction-mirran-v1` (oracle `674e2683...`) -> `EntryFactionMirranV1Spec`
//! 37. `p2-b2-30-flood-of-mars-attack-v1` (oracle `677bd655...`) -> `P2B230FloodOfMarsAttackV1Spec`
//! 38. `spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1` (oracle `6783f559...`) -> `SpellAdditionalCostFixedSacrificeArtifactOrCSpec`
//! 39. `p2-b1-18-experiment-twelve-power-counters-v1` (oracle `67a10da3...`) -> `P2B118ExperimentTwelvePowerCountersV1Spec`
//! 40. `static-cast-kind-prohibition-v1` (oracle `67a9357c...`) -> `StaticCastKindProhibitionV1Spec`
//! 41. `first-committed-creature-tap-own-turn-untap-v1` (oracle `67aa946d...`) -> `FirstCommittedCreatureTapOwnTurnUntapV1Spec`
//! 42. `fixed-optional-effect-7ad95a521683e8f3-v1` (oracle `67ceffa4...`) -> `FixedOptionalEffect7ad95a521683e8f3V1Spec`
//! 43. `control-and-next-own-land-untap-v1` (oracle `67cf6ba1...`) -> `ControlAndNextOwnLandUntapV1Spec`
//! 44. `p2-b3-27-enter-the-god-eternals-v1` (oracle `67ee7c8b...`) -> `P2B327EnterTheGodEternalsV1Spec`
//! 45. `announced-x-player-rounds-v1` (oracle `680f5eca...`) -> `AnnouncedXPlayerRoundsV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_12;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "predefined-monster-role-stats-same-target-v1" => super::w8_bulk_sing_12::parse_predefined_monster_role_stats_same_target_v1_spec(ctx.schema_version, node)
//!      - "p2-b7-41-brightflame-v1" => super::w8_bulk_sing_12::parse_p2_b7_41_brightflame_v1_spec(ctx.schema_version, node)
//!      - "linked-return-subtype-counter-v1" => super::w8_bulk_sing_12::parse_linked_return_subtype_counter_v1_spec(ctx.schema_version, node)
//!      - "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1" => super::w8_bulk_sing_12::parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(ctx.schema_version, node)
//!      - "static-double-chosen-source-subtype-v1" => super::w8_bulk_sing_12::parse_static_double_chosen_source_subtype_v1_spec(ctx.schema_version, node)
//!      - "create-token-then-attach-source-v1" => super::w8_bulk_sing_12::parse_create_token_then_attach_source_v1_spec(ctx.schema_version, node)
//!      - "attached-attacker-opponent-pump-or-loss-v1" => super::w8_bulk_sing_12::parse_attached_attacker_opponent_pump_or_loss_v1_spec(ctx.schema_version, node)
//!      - "mardu-attack-trigger-multiplier-v1" => super::w8_bulk_sing_12::parse_mardu_attack_trigger_multiplier_v1_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-5be0dd76fec5f49d-v1" => super::w8_bulk_sing_12::parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(ctx.schema_version, node)
//!      - "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1" => super::w8_bulk_sing_12::parse_return_target_creature_you_another_v2_fixed_spec(ctx.schema_version, node)
//!      - "loyalty-target-opponent-draw-loss-emblem-v1" => super::w8_bulk_sing_12::parse_loyalty_target_opponent_draw_loss_emblem_v1_spec(ctx.schema_version, node)
//!      - "etb-each-may-discard-search-basic-v1" => super::w8_bulk_sing_12::parse_etb_each_may_discard_search_basic_v1_spec(ctx.schema_version, node)
//!      - "attached-instead-fixed-stats-v1" => super::w8_bulk_sing_12::parse_attached_instead_fixed_stats_v1_spec(ctx.schema_version, node)
//!      - "self-spell-creature-type-count-discount-v1" => super::w8_bulk_sing_12::parse_self_spell_creature_type_count_discount_v1_spec(ctx.schema_version, node)
//!      - "fixed-hand-historic-cycling-grant-v1" => super::w8_bulk_sing_12::parse_fixed_hand_historic_cycling_grant_v1_spec(ctx.schema_version, node)
//!      - "fixed-nontoken-graveyard-owner-loss-v1" => super::w8_bulk_sing_12::parse_fixed_nontoken_graveyard_owner_loss_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1" => super::w8_bulk_sing_12::parse_spell_additional_cost_fixed_discard_card_v1_spec(ctx.schema_version, node)
//!      - "base-power-zero-combat-token-counters-v1" => super::w8_bulk_sing_12::parse_base_power_zero_combat_token_counters_v1_spec(ctx.schema_version, node)
//!      - "linked-death-exile-entry-v1" => super::w8_bulk_sing_12::parse_linked_death_exile_entry_v1_spec(ctx.schema_version, node)
//!      - "counter-different-name-exile-cast-v1" => super::w8_bulk_sing_12::parse_counter_different_name_exile_cast_v1_spec(ctx.schema_version, node)
//!      - "place-fixed-counter-attached-enchanted_object-permanent-v1" => super::w8_bulk_sing_12::parse_place_fixed_counter_attached_enchanted_objec_spec(ctx.schema_version, node)
//!      - "committed-death-linked-copy-v1" => super::w8_bulk_sing_12::parse_committed_death_linked_copy_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2" => super::w8_bulk_sing_12::parse_spell_additional_cost_fixed_alternative_fixe_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-source-counterless-death-stun-return-v1" => super::w8_bulk_sing_12::parse_fixed_typed_effect_source_counterless_death_spec(ctx.schema_version, node)
//!      - "fixed-mixed-zone-exile-v1" => super::w8_bulk_sing_12::parse_fixed_mixed_zone_exile_v1_spec(ctx.schema_version, node)
//!      - "p2-b4-37-arahbo-eminence-v1" => super::w8_bulk_sing_12::parse_p2_b4_37_arahbo_eminence_v1_spec(ctx.schema_version, node)
//!      - "verse-counter-sac-prevent-divided-damage-v1" => super::w8_bulk_sing_12::parse_verse_counter_sac_prevent_divided_damage_v1_spec(ctx.schema_version, node)
//!      - "temporary-target-wall-cant-block-eot-v2" => super::w8_bulk_sing_12::parse_temporary_target_wall_cant_block_eot_v2_spec(ctx.schema_version, node)
//!      - "damage-turn-controller-outcome-protection-v1" => super::w8_bulk_sing_12::parse_damage_turn_controller_outcome_protection_v1_spec(ctx.schema_version, node)
//!      - "ring-then-legendary-creature-shared-color-search-v1" => super::w8_bulk_sing_12::parse_ring_then_legendary_creature_shared_color_se_spec(ctx.schema_version, node)
//!      - "damage-quantity-double-static-v1" => super::w8_bulk_sing_12::parse_damage_quantity_double_static_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1" => super::w8_bulk_sing_12::parse_spell_additional_cost_fixed_alternative_fixe_32_spec(ctx.schema_version, node)
//!      - "paid-colors-library-exile-cast-v2" => super::w8_bulk_sing_12::parse_paid_colors_library_exile_cast_v2_spec(ctx.schema_version, node)
//!      - "regenerate-target-elf-another-v1" => super::w8_bulk_sing_12::parse_regenerate_target_elf_another_v1_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-f67e334154796962-v1" => super::w8_bulk_sing_12::parse_fixed_choose_one_modal_f67e334154796962_v1_spec(ctx.schema_version, node)
//!      - "entry-faction-mirran-v1" => super::w8_bulk_sing_12::parse_entry_faction_mirran_v1_spec(ctx.schema_version, node)
//!      - "p2-b2-30-flood-of-mars-attack-v1" => super::w8_bulk_sing_12::parse_p2_b2_30_flood_of_mars_attack_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1" => super::w8_bulk_sing_12::parse_spell_additional_cost_fixed_sacrifice_artifa_spec(ctx.schema_version, node)
//!      - "p2-b1-18-experiment-twelve-power-counters-v1" => super::w8_bulk_sing_12::parse_p2_b1_18_experiment_twelve_power_counters_v1_spec(ctx.schema_version, node)
//!      - "static-cast-kind-prohibition-v1" => super::w8_bulk_sing_12::parse_static_cast_kind_prohibition_v1_spec(ctx.schema_version, node)
//!      - "first-committed-creature-tap-own-turn-untap-v1" => super::w8_bulk_sing_12::parse_first_committed_creature_tap_own_turn_untap_spec(ctx.schema_version, node)
//!      - "fixed-optional-effect-7ad95a521683e8f3-v1" => super::w8_bulk_sing_12::parse_fixed_optional_effect_7ad95a521683e8f3_v1_spec(ctx.schema_version, node)
//!      - "control-and-next-own-land-untap-v1" => super::w8_bulk_sing_12::parse_control_and_next_own_land_untap_v1_spec(ctx.schema_version, node)
//!      - "p2-b3-27-enter-the-god-eternals-v1" => super::w8_bulk_sing_12::parse_p2_b3_27_enter_the_god_eternals_v1_spec(ctx.schema_version, node)
//!      - "announced-x-player-rounds-v1" => super::w8_bulk_sing_12::parse_announced_x_player_rounds_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------
pub const MIN_W8_BULK_SING_12_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_12_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_12_SCHEMA_VERSION}, got {schema_version}"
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

// [01] predefined-monster-role-stats-same-target-v1 (template: predefined-monster-role-stats-same-target-v1)
const KEYS_01: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PredefinedMonsterRoleStatsSameTargetV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_predefined_monster_role_stats_same_target_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PredefinedMonsterRoleStatsSameTargetV1Spec> {
    parse_strict_node::<PredefinedMonsterRoleStatsSameTargetV1Spec>(schema_version, value, "predefined-monster-role-stats-same-target-v1", KEYS_01)
}

// [02] p2-b7-41-brightflame-v1 (template: p2-b7-41-brightflame-v1)
const KEYS_02: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B741BrightflameV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b7_41_brightflame_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B741BrightflameV1Spec> {
    parse_strict_node::<P2B741BrightflameV1Spec>(schema_version, value, "p2-b7-41-brightflame-v1", KEYS_02)
}

// [03] linked-return-subtype-counter-v1 (template: linked-return-subtype-counter-v1)
const KEYS_03: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedReturnSubtypeCounterV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_linked_return_subtype_counter_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<LinkedReturnSubtypeCounterV1Spec> {
    parse_strict_node::<LinkedReturnSubtypeCounterV1Spec>(schema_version, value, "linked-return-subtype-counter-v1", KEYS_03)
}

// [04] fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1 (template: fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1)
const KEYS_04: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec> {
    parse_strict_node::<FixedNonrepeatingModal8921e30d4c7a7dd7V1Spec>(schema_version, value, "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1", KEYS_04)
}

// [05] static-double-chosen-source-subtype-v1 (template: static-double-chosen-source-subtype-v1)
const KEYS_05: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticDoubleChosenSourceSubtypeV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_static_double_chosen_source_subtype_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<StaticDoubleChosenSourceSubtypeV1Spec> {
    parse_strict_node::<StaticDoubleChosenSourceSubtypeV1Spec>(schema_version, value, "static-double-chosen-source-subtype-v1", KEYS_05)
}

// [06] create-token-then-attach-source-v1 (template: create-token-then-attach-source-v1)
const KEYS_06: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenThenAttachSourceV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_create_token_then_attach_source_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CreateTokenThenAttachSourceV1Spec> {
    parse_strict_node::<CreateTokenThenAttachSourceV1Spec>(schema_version, value, "create-token-then-attach-source-v1", KEYS_06)
}

// [07] attached-attacker-opponent-pump-or-loss-v1 (template: attached-attacker-opponent-pump-or-loss-v1)
const KEYS_07: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedAttackerOpponentPumpOrLossV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_attached_attacker_opponent_pump_or_loss_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AttachedAttackerOpponentPumpOrLossV1Spec> {
    parse_strict_node::<AttachedAttackerOpponentPumpOrLossV1Spec>(schema_version, value, "attached-attacker-opponent-pump-or-loss-v1", KEYS_07)
}

// [08] mardu-attack-trigger-multiplier-v1 (template: mardu-attack-trigger-multiplier-v1)
const KEYS_08: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MarduAttackTriggerMultiplierV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_mardu_attack_trigger_multiplier_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<MarduAttackTriggerMultiplierV1Spec> {
    parse_strict_node::<MarduAttackTriggerMultiplierV1Spec>(schema_version, value, "mardu-attack-trigger-multiplier-v1", KEYS_08)
}

// [09] fixed-choose-one-modal-5be0dd76fec5f49d-v1 (template: fixed-choose-one-modal-5be0dd76fec5f49d-v1)
const KEYS_09: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal5be0dd76fec5f49dV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModal5be0dd76fec5f49dV1Spec> {
    parse_strict_node::<FixedChooseOneModal5be0dd76fec5f49dV1Spec>(schema_version, value, "fixed-choose-one-modal-5be0dd76fec5f49d-v1", KEYS_09)
}

// [10] return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1 (template: return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1)
const KEYS_10: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnTargetCreatureYouAnotherV2FixedUpTo1TaSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_return_target_creature_you_another_v2_fixed_spec(schema_version: u16, value: &Value) -> LoweringResult<ReturnTargetCreatureYouAnotherV2FixedUpTo1TaSpec> {
    parse_strict_node::<ReturnTargetCreatureYouAnotherV2FixedUpTo1TaSpec>(schema_version, value, "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1", KEYS_10)
}

// [11] loyalty-target-opponent-draw-loss-emblem-v1 (template: loyalty-target-opponent-draw-loss-emblem-v1)
const KEYS_11: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyTargetOpponentDrawLossEmblemV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_loyalty_target_opponent_draw_loss_emblem_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<LoyaltyTargetOpponentDrawLossEmblemV1Spec> {
    parse_strict_node::<LoyaltyTargetOpponentDrawLossEmblemV1Spec>(schema_version, value, "loyalty-target-opponent-draw-loss-emblem-v1", KEYS_11)
}

// [12] etb-each-may-discard-search-basic-v1 (template: etb-each-may-discard-search-basic-v1)
const KEYS_12: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbEachMayDiscardSearchBasicV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_etb_each_may_discard_search_basic_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<EtbEachMayDiscardSearchBasicV1Spec> {
    parse_strict_node::<EtbEachMayDiscardSearchBasicV1Spec>(schema_version, value, "etb-each-may-discard-search-basic-v1", KEYS_12)
}

// [13] attached-instead-fixed-stats-v1 (template: attached-instead-fixed-stats-v1)
const KEYS_13: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachedInsteadFixedStatsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_attached_instead_fixed_stats_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AttachedInsteadFixedStatsV1Spec> {
    parse_strict_node::<AttachedInsteadFixedStatsV1Spec>(schema_version, value, "attached-instead-fixed-stats-v1", KEYS_13)
}

// [14] self-spell-creature-type-count-discount-v1 (template: self-spell-creature-type-count-discount-v1)
const KEYS_14: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCreatureTypeCountDiscountV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_self_spell_creature_type_count_discount_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SelfSpellCreatureTypeCountDiscountV1Spec> {
    parse_strict_node::<SelfSpellCreatureTypeCountDiscountV1Spec>(schema_version, value, "self-spell-creature-type-count-discount-v1", KEYS_14)
}

// [15] fixed-hand-historic-cycling-grant-v1 (template: fixed-hand-historic-cycling-grant-v1)
const KEYS_15: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandHistoricCyclingGrantV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_hand_historic_cycling_grant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedHandHistoricCyclingGrantV1Spec> {
    parse_strict_node::<FixedHandHistoricCyclingGrantV1Spec>(schema_version, value, "fixed-hand-historic-cycling-grant-v1", KEYS_15)
}

// [16] fixed-nontoken-graveyard-owner-loss-v1 (template: fixed-nontoken-graveyard-owner-loss-v1)
const KEYS_16: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNontokenGraveyardOwnerLossV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_nontoken_graveyard_owner_loss_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedNontokenGraveyardOwnerLossV1Spec> {
    parse_strict_node::<FixedNontokenGraveyardOwnerLossV1Spec>(schema_version, value, "fixed-nontoken-graveyard-owner-loss-v1", KEYS_16)
}

// [17] spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1 (template: spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1)
const KEYS_17: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedDiscardCardV1AnnouncSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_discard_card_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedDiscardCardV1AnnouncSpec> {
    parse_strict_node::<SpellAdditionalCostFixedDiscardCardV1AnnouncSpec>(schema_version, value, "spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1", KEYS_17)
}

// [18] base-power-zero-combat-token-counters-v1 (template: base-power-zero-combat-token-counters-v1)
const KEYS_18: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BasePowerZeroCombatTokenCountersV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_base_power_zero_combat_token_counters_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<BasePowerZeroCombatTokenCountersV1Spec> {
    parse_strict_node::<BasePowerZeroCombatTokenCountersV1Spec>(schema_version, value, "base-power-zero-combat-token-counters-v1", KEYS_18)
}

// [19] linked-death-exile-entry-v1 (template: linked-death-exile-entry-v1)
const KEYS_19: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedDeathExileEntryV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_linked_death_exile_entry_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<LinkedDeathExileEntryV1Spec> {
    parse_strict_node::<LinkedDeathExileEntryV1Spec>(schema_version, value, "linked-death-exile-entry-v1", KEYS_19)
}

// [20] counter-different-name-exile-cast-v1 (template: counter-different-name-exile-cast-v1)
const KEYS_20: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterDifferentNameExileCastV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_counter_different_name_exile_cast_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CounterDifferentNameExileCastV1Spec> {
    parse_strict_node::<CounterDifferentNameExileCastV1Spec>(schema_version, value, "counter-different-name-exile-cast-v1", KEYS_20)
}

// [21] place-fixed-counter-attached-enchanted_object-permanent-v1 (template: place-fixed-counter-attached-enchanted_object-permanent-v1)
const KEYS_21: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceFixedCounterAttachedEnchantedObjectPermSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_place_fixed_counter_attached_enchanted_objec_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceFixedCounterAttachedEnchantedObjectPermSpec> {
    parse_strict_node::<PlaceFixedCounterAttachedEnchantedObjectPermSpec>(schema_version, value, "place-fixed-counter-attached-enchanted_object-permanent-v1", KEYS_21)
}

// [22] committed-death-linked-copy-v1 (template: committed-death-linked-copy-v1)
const KEYS_22: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedDeathLinkedCopyV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_committed_death_linked_copy_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CommittedDeathLinkedCopyV1Spec> {
    parse_strict_node::<CommittedDeathLinkedCopyV1Spec>(schema_version, value, "committed-death-linked-copy-v1", KEYS_22)
}

// [23] spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2 (template: spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2)
const KEYS_23: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedAlternativeFixedSacrSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_alternative_fixe_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedAlternativeFixedSacrSpec> {
    parse_strict_node::<SpellAdditionalCostFixedAlternativeFixedSacrSpec>(schema_version, value, "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2", KEYS_23)
}

// [24] fixed-typed-effect-source-counterless-death-stun-return-v1 (template: fixed-typed-effect-source-counterless-death-stun-return-v1)
const KEYS_24: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCounterlessDeathStunReSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_typed_effect_source_counterless_death_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedTypedEffectSourceCounterlessDeathStunReSpec> {
    parse_strict_node::<FixedTypedEffectSourceCounterlessDeathStunReSpec>(schema_version, value, "fixed-typed-effect-source-counterless-death-stun-return-v1", KEYS_24)
}

// [25] fixed-mixed-zone-exile-v1 (template: fixed-mixed-zone-exile-v1)
const KEYS_25: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedMixedZoneExileV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_mixed_zone_exile_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedMixedZoneExileV1Spec> {
    parse_strict_node::<FixedMixedZoneExileV1Spec>(schema_version, value, "fixed-mixed-zone-exile-v1", KEYS_25)
}

// [26] p2-b4-37-arahbo-eminence-v1 (template: p2-b4-37-arahbo-eminence-v1)
const KEYS_26: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B437ArahboEminenceV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b4_37_arahbo_eminence_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B437ArahboEminenceV1Spec> {
    parse_strict_node::<P2B437ArahboEminenceV1Spec>(schema_version, value, "p2-b4-37-arahbo-eminence-v1", KEYS_26)
}

// [27] verse-counter-sac-prevent-divided-damage-v1 (template: verse-counter-sac-prevent-divided-damage-v1)
const KEYS_27: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VerseCounterSacPreventDividedDamageV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_verse_counter_sac_prevent_divided_damage_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<VerseCounterSacPreventDividedDamageV1Spec> {
    parse_strict_node::<VerseCounterSacPreventDividedDamageV1Spec>(schema_version, value, "verse-counter-sac-prevent-divided-damage-v1", KEYS_27)
}

// [28] temporary-target-wall-cant-block-eot-v2 (template: temporary-target-wall-cant-block-eot-v2)
const KEYS_28: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryTargetWallCantBlockEotV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_temporary_target_wall_cant_block_eot_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<TemporaryTargetWallCantBlockEotV2Spec> {
    parse_strict_node::<TemporaryTargetWallCantBlockEotV2Spec>(schema_version, value, "temporary-target-wall-cant-block-eot-v2", KEYS_28)
}

// [29] damage-turn-controller-outcome-protection-v1 (template: damage-turn-controller-outcome-protection-v1)
const KEYS_29: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageTurnControllerOutcomeProtectionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_turn_controller_outcome_protection_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageTurnControllerOutcomeProtectionV1Spec> {
    parse_strict_node::<DamageTurnControllerOutcomeProtectionV1Spec>(schema_version, value, "damage-turn-controller-outcome-protection-v1", KEYS_29)
}

// [30] ring-then-legendary-creature-shared-color-search-v1 (template: ring-then-legendary-creature-shared-color-search-v1)
const KEYS_30: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RingThenLegendaryCreatureSharedColorSearchV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_ring_then_legendary_creature_shared_color_se_spec(schema_version: u16, value: &Value) -> LoweringResult<RingThenLegendaryCreatureSharedColorSearchV1Spec> {
    parse_strict_node::<RingThenLegendaryCreatureSharedColorSearchV1Spec>(schema_version, value, "ring-then-legendary-creature-shared-color-search-v1", KEYS_30)
}

// [31] damage-quantity-double-static-v1 (template: damage-quantity-double-static-v1)
const KEYS_31: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageQuantityDoubleStaticV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_quantity_double_static_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageQuantityDoubleStaticV1Spec> {
    parse_strict_node::<DamageQuantityDoubleStaticV1Spec>(schema_version, value, "damage-quantity-double-static-v1", KEYS_31)
}

// [32] spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1 (template: spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1)
const KEYS_32: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedAlternativeFixedSacr32Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_alternative_fixe_32_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedAlternativeFixedSacr32Spec> {
    parse_strict_node::<SpellAdditionalCostFixedAlternativeFixedSacr32Spec>(schema_version, value, "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1", KEYS_32)
}

// [33] paid-colors-library-exile-cast-v2 (template: paid-colors-library-exile-cast-v2)
const KEYS_33: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidColorsLibraryExileCastV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_paid_colors_library_exile_cast_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<PaidColorsLibraryExileCastV2Spec> {
    parse_strict_node::<PaidColorsLibraryExileCastV2Spec>(schema_version, value, "paid-colors-library-exile-cast-v2", KEYS_33)
}

// [34] regenerate-target-elf-another-v1 (template: regenerate-target-elf-another-v1)
const KEYS_34: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateTargetElfAnotherV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_regenerate_target_elf_another_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<RegenerateTargetElfAnotherV1Spec> {
    parse_strict_node::<RegenerateTargetElfAnotherV1Spec>(schema_version, value, "regenerate-target-elf-another-v1", KEYS_34)
}

// [35] fixed-choose-one-modal-f67e334154796962-v1 (template: fixed-choose-one-modal-f67e334154796962-v1)
const KEYS_35: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalF67e334154796962V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_f67e334154796962_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModalF67e334154796962V1Spec> {
    parse_strict_node::<FixedChooseOneModalF67e334154796962V1Spec>(schema_version, value, "fixed-choose-one-modal-f67e334154796962-v1", KEYS_35)
}

// [36] entry-faction-mirran-v1 (template: entry-faction-mirran-v1)
const KEYS_36: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryFactionMirranV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_entry_faction_mirran_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<EntryFactionMirranV1Spec> {
    parse_strict_node::<EntryFactionMirranV1Spec>(schema_version, value, "entry-faction-mirran-v1", KEYS_36)
}

// [37] p2-b2-30-flood-of-mars-attack-v1 (template: p2-b2-30-flood-of-mars-attack-v1)
const KEYS_37: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B230FloodOfMarsAttackV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b2_30_flood_of_mars_attack_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B230FloodOfMarsAttackV1Spec> {
    parse_strict_node::<P2B230FloodOfMarsAttackV1Spec>(schema_version, value, "p2-b2-30-flood-of-mars-attack-v1", KEYS_37)
}

// [38] spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1 (template: spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1)
const KEYS_38: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedSacrificeArtifactOrCSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_sacrifice_artifa_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedSacrificeArtifactOrCSpec> {
    parse_strict_node::<SpellAdditionalCostFixedSacrificeArtifactOrCSpec>(schema_version, value, "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1", KEYS_38)
}

// [39] p2-b1-18-experiment-twelve-power-counters-v1 (template: p2-b1-18-experiment-twelve-power-counters-v1)
const KEYS_39: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B118ExperimentTwelvePowerCountersV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b1_18_experiment_twelve_power_counters_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B118ExperimentTwelvePowerCountersV1Spec> {
    parse_strict_node::<P2B118ExperimentTwelvePowerCountersV1Spec>(schema_version, value, "p2-b1-18-experiment-twelve-power-counters-v1", KEYS_39)
}

// [40] static-cast-kind-prohibition-v1 (template: static-cast-kind-prohibition-v1)
const KEYS_40: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastKindProhibitionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_static_cast_kind_prohibition_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<StaticCastKindProhibitionV1Spec> {
    parse_strict_node::<StaticCastKindProhibitionV1Spec>(schema_version, value, "static-cast-kind-prohibition-v1", KEYS_40)
}

// [41] first-committed-creature-tap-own-turn-untap-v1 (template: first-committed-creature-tap-own-turn-untap-v1)
const KEYS_41: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FirstCommittedCreatureTapOwnTurnUntapV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_first_committed_creature_tap_own_turn_untap_spec(schema_version: u16, value: &Value) -> LoweringResult<FirstCommittedCreatureTapOwnTurnUntapV1Spec> {
    parse_strict_node::<FirstCommittedCreatureTapOwnTurnUntapV1Spec>(schema_version, value, "first-committed-creature-tap-own-turn-untap-v1", KEYS_41)
}

// [42] fixed-optional-effect-7ad95a521683e8f3-v1 (template: fixed-optional-effect-7ad95a521683e8f3-v1)
const KEYS_42: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedOptionalEffect7ad95a521683e8f3V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_optional_effect_7ad95a521683e8f3_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedOptionalEffect7ad95a521683e8f3V1Spec> {
    parse_strict_node::<FixedOptionalEffect7ad95a521683e8f3V1Spec>(schema_version, value, "fixed-optional-effect-7ad95a521683e8f3-v1", KEYS_42)
}

// [43] control-and-next-own-land-untap-v1 (template: control-and-next-own-land-untap-v1)
const KEYS_43: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlAndNextOwnLandUntapV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_control_and_next_own_land_untap_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ControlAndNextOwnLandUntapV1Spec> {
    parse_strict_node::<ControlAndNextOwnLandUntapV1Spec>(schema_version, value, "control-and-next-own-land-untap-v1", KEYS_43)
}

// [44] p2-b3-27-enter-the-god-eternals-v1 (template: p2-b3-27-enter-the-god-eternals-v1)
const KEYS_44: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B327EnterTheGodEternalsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b3_27_enter_the_god_eternals_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B327EnterTheGodEternalsV1Spec> {
    parse_strict_node::<P2B327EnterTheGodEternalsV1Spec>(schema_version, value, "p2-b3-27-enter-the-god-eternals-v1", KEYS_44)
}

// [45] announced-x-player-rounds-v1 (template: announced-x-player-rounds-v1)
const KEYS_45: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedXPlayerRoundsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_announced_x_player_rounds_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AnnouncedXPlayerRoundsV1Spec> {
    parse_strict_node::<AnnouncedXPlayerRoundsV1Spec>(schema_version, value, "announced-x-player-rounds-v1", KEYS_45)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "predefined-monster-role-stats-same-target-v1", "schema_version": 6, "template_id": "predefined-monster-role-stats-same-target-v1"});
        let parsed = parse_predefined_monster_role_stats_same_target_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b7-41-brightflame-v1", "schema_version": 6, "template_id": "p2-b7-41-brightflame-v1"});
        let parsed = parse_p2_b7_41_brightflame_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "linked-return-subtype-counter-v1", "schema_version": 6, "template_id": "linked-return-subtype-counter-v1"});
        let parsed = parse_linked_return_subtype_counter_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1", "schema_version": 6, "template_id": "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1"});
        let parsed = parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n3", "active_zone": "battlefield", "event": "damage", "face_id": "front", "handler_id": "static-double-chosen-source-subtype-v1", "schema_version": 6, "template_id": "static-double-chosen-source-subtype-v1"});
        let parsed = parse_static_double_chosen_source_subtype_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "create-token-then-attach-source-v1", "schema_version": 6, "template_id": "create-token-then-attach-source-v1"});
        let parsed = parse_create_token_then_attach_source_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2:granted:token:1", "active_zone": "battlefield", "event": "creature.attacks", "face_id": "front", "handler_id": "attached-attacker-opponent-pump-or-loss-v1", "schema_version": 6, "template_id": "attached-attacker-opponent-pump-or-loss-v1"});
        let parsed = parse_attached_attacker_opponent_pump_or_loss_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n2", "active_zone": "battlefield", "event": "continuous", "face_id": "front", "handler_id": "mardu-attack-trigger-multiplier-v1", "schema_version": 6, "template_id": "mardu-attack-trigger-multiplier-v1"});
        let parsed = parse_mardu_attack_trigger_multiplier_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-choose-one-modal-5be0dd76fec5f49d-v1", "schema_version": 6, "template_id": "fixed-choose-one-modal-5be0dd76fec5f49d-v1"});
        let parsed = parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n4", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1", "schema_version": 6, "template_id": "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1"});
        let parsed = parse_return_target_creature_you_another_v2_fixed_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"ability_id": "ability:ab3", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "loyalty-target-opponent-draw-loss-emblem-v1", "schema_version": 6, "template_id": "loyalty-target-opponent-draw-loss-emblem-v1"});
        let parsed = parse_loyalty_target_opponent_draw_loss_emblem_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "etb-each-may-discard-search-basic-v1", "schema_version": 6, "template_id": "etb-each-may-discard-search-basic-v1"});
        let parsed = parse_etb_each_may_discard_search_basic_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n2", "active_zone": "battlefield", "event": "characteristics.evaluate", "face_id": "front", "handler_id": "attached-instead-fixed-stats-v1", "schema_version": 6, "template_id": "attached-instead-fixed-stats-v1"});
        let parsed = parse_attached_instead_fixed_stats_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "all", "event": "cast.cost.modify", "face_id": "front", "handler_id": "self-spell-creature-type-count-discount-v1", "schema_version": 6, "template_id": "self-spell-creature-type-count-discount-v1"});
        let parsed = parse_self_spell_creature_type_count_discount_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "characteristics.evaluate", "face_id": "front", "handler_id": "fixed-hand-historic-cycling-grant-v1", "schema_version": 6, "template_id": "fixed-hand-historic-cycling-grant-v1"});
        let parsed = parse_fixed_hand_historic_cycling_grant_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.graveyard", "face_id": "front", "handler_id": "fixed-nontoken-graveyard-owner-loss-v1", "schema_version": 6, "template_id": "fixed-nontoken-graveyard-owner-loss-v1"});
        let parsed = parse_fixed_nontoken_graveyard_owner_loss_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-discard-card-v1-announced-x-v3+return-target-creature-card-from-own-graveyard-v1-mana-x-target-set-v1"});
        let parsed = parse_spell_additional_cost_fixed_discard_card_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n3", "active_zone": "battlefield", "event": "damage.dealt.controlled_base_power_zero_combat_player", "face_id": "front", "handler_id": "base-power-zero-combat-token-counters-v1", "schema_version": 6, "template_id": "base-power-zero-combat-token-counters-v1"});
        let parsed = parse_base_power_zero_combat_token_counters_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab3", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "linked-death-exile-entry-v1", "schema_version": 6, "template_id": "linked-death-exile-entry-v1"});
        let parsed = parse_linked_death_exile_entry_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "counter-different-name-exile-cast-v1", "schema_version": 6, "template_id": "counter-different-name-exile-cast-v1"});
        let parsed = parse_counter_different_name_exile_cast_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "place-fixed-counter-attached-enchanted_object-permanent-v1", "schema_version": 6, "template_id": "place-fixed-counter-attached-enchanted_object-permanent-v1"});
        let parsed = parse_place_fixed_counter_attached_enchanted_objec_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "creature.dies", "face_id": "front", "handler_id": "committed-death-linked-copy-v1", "schema_version": 6, "template_id": "committed-death-linked-copy-v1"});
        let parsed = parse_committed_death_linked_copy_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2", "schema_version": 6, "template_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-4-v1+destroy-target-creature-v2"});
        let parsed = parse_spell_additional_cost_fixed_alternative_fixe_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n3", "active_zone": "battlefield", "event": "creature.dies.self", "face_id": "front", "handler_id": "fixed-typed-effect-source-counterless-death-stun-return-v1", "schema_version": 6, "template_id": "fixed-typed-effect-source-counterless-death-stun-return-v1"});
        let parsed = parse_fixed_typed_effect_source_counterless_death_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-mixed-zone-exile-v1", "schema_version": 6, "template_id": "fixed-mixed-zone-exile-v1"});
        let parsed = parse_fixed_mixed_zone_exile_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "all", "event": "step.beginning_of_combat", "face_id": "front", "handler_id": "p2-b4-37-arahbo-eminence-v1", "schema_version": 6, "template_id": "p2-b4-37-arahbo-eminence-v1"});
        let parsed = parse_p2_b4_37_arahbo_eminence_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab2", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "verse-counter-sac-prevent-divided-damage-v1", "schema_version": 6, "template_id": "verse-counter-sac-prevent-divided-damage-v1"});
        let parsed = parse_verse_counter_sac_prevent_divided_damage_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "temporary-target-wall-cant-block-eot-v2", "schema_version": 6, "template_id": "temporary-target-wall-cant-block-eot-v2"});
        let parsed = parse_temporary_target_wall_cant_block_eot_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "damage-turn-controller-outcome-protection-v1", "schema_version": 6, "template_id": "damage-turn-controller-outcome-protection-v1"});
        let parsed = parse_damage_turn_controller_outcome_protection_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "ring-then-legendary-creature-shared-color-search-v1", "schema_version": 6, "template_id": "ring-then-legendary-creature-shared-color-search-v1"});
        let parsed = parse_ring_then_legendary_creature_shared_color_se_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"ability_id": "static:front:n2", "active_zone": "battlefield", "event": "damage", "face_id": "front", "handler_id": "damage-quantity-double-static-v1", "schema_version": 6, "template_id": "damage-quantity-double-static-v1"});
        let parsed = parse_damage_quantity_double_static_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-discard-card-v1+bound-effect-program-v1"});
        let parsed = parse_spell_additional_cost_fixed_alternative_fixe_32_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "paid-colors-library-exile-cast-v2", "schema_version": 6, "template_id": "paid-colors-library-exile-cast-v2"});
        let parsed = parse_paid_colors_library_exile_cast_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "regenerate-target-elf-another-v1", "schema_version": 6, "template_id": "regenerate-target-elf-another-v1"});
        let parsed = parse_regenerate_target_elf_another_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-choose-one-modal-f67e334154796962-v1", "schema_version": 6, "template_id": "fixed-choose-one-modal-f67e334154796962-v1"});
        let parsed = parse_fixed_choose_one_modal_f67e334154796962_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "entry-faction-mirran-v1", "schema_version": 6, "template_id": "entry-faction-mirran-v1"});
        let parsed = parse_entry_faction_mirran_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "creature.attacks", "face_id": "front", "handler_id": "p2-b2-30-flood-of-mars-attack-v1", "schema_version": 6, "template_id": "p2-b2-30-flood-of-mars-attack-v1"});
        let parsed = parse_p2_b2_30_flood_of_mars_attack_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-equipment-vehicle-search-and-scry-v1"});
        let parsed = parse_spell_additional_cost_fixed_sacrifice_artifa_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "permanent.turned_face_up", "face_id": "front", "handler_id": "p2-b1-18-experiment-twelve-power-counters-v1", "schema_version": 6, "template_id": "p2-b1-18-experiment-twelve-power-counters-v1"});
        let parsed = parse_p2_b1_18_experiment_twelve_power_counters_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "cast.static.rule", "face_id": "front", "handler_id": "static-cast-kind-prohibition-v1", "schema_version": 6, "template_id": "static-cast-kind-prohibition-v1"});
        let parsed = parse_static_cast_kind_prohibition_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "permanent.tap", "face_id": "front", "handler_id": "first-committed-creature-tap-own-turn-untap-v1", "schema_version": 6, "template_id": "first-committed-creature-tap-own-turn-untap-v1"});
        let parsed = parse_first_committed_creature_tap_own_turn_untap_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1:cycle-and-dies:dies", "active_zone": "battlefield", "event": "creature.dies.self", "face_id": "front", "handler_id": "fixed-optional-effect-7ad95a521683e8f3-v1", "schema_version": 6, "template_id": "fixed-optional-effect-7ad95a521683e8f3-v1"});
        let parsed = parse_fixed_optional_effect_7ad95a521683e8f3_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "control-and-next-own-land-untap-v1", "schema_version": 6, "template_id": "control-and-next-own-land-untap-v1"});
        let parsed = parse_control_and_next_own_land_untap_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b3-27-enter-the-god-eternals-v1", "schema_version": 6, "template_id": "p2-b3-27-enter-the-god-eternals-v1"});
        let parsed = parse_p2_b3_27_enter_the_god_eternals_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "announced-x-player-rounds-v1", "schema_version": 6, "template_id": "announced-x-player-rounds-v1"});
        let parsed = parse_announced_x_player_rounds_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "predefined-monster-role-stats-same-target-v1", "schema_version": 6, "template_id": "predefined-monster-role-stats-same-target-v1"});
        assert!(parse_predefined_monster_role_stats_same_target_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_predefined_monster_role_stats_same_target_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b7-41-brightflame-v1", "schema_version": 6, "template_id": "p2-b7-41-brightflame-v1"});
        assert!(parse_p2_b7_41_brightflame_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_p2_b7_41_brightflame_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "linked-return-subtype-counter-v1", "schema_version": 6, "template_id": "linked-return-subtype-counter-v1"});
        assert!(parse_linked_return_subtype_counter_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_linked_return_subtype_counter_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1", "schema_version": 6, "template_id": "fixed-nonrepeating-modal-8921e30d4c7a7dd7-v1"});
        assert!(parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_fixed_nonrepeating_modal_8921e30d4c7a7dd7_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "static:front:n3", "active_zone": "battlefield", "event": "damage", "face_id": "front", "handler_id": "static-double-chosen-source-subtype-v1", "schema_version": 6, "template_id": "static-double-chosen-source-subtype-v1"});
        assert!(parse_static_double_chosen_source_subtype_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_static_double_chosen_source_subtype_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "create-token-then-attach-source-v1", "schema_version": 6, "template_id": "create-token-then-attach-source-v1"});
        assert!(parse_create_token_then_attach_source_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_create_token_then_attach_source_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n2:granted:token:1", "active_zone": "battlefield", "event": "creature.attacks", "face_id": "front", "handler_id": "attached-attacker-opponent-pump-or-loss-v1", "schema_version": 6, "template_id": "attached-attacker-opponent-pump-or-loss-v1"});
        assert!(parse_attached_attacker_opponent_pump_or_loss_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_attached_attacker_opponent_pump_or_loss_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "static:front:n2", "active_zone": "battlefield", "event": "continuous", "face_id": "front", "handler_id": "mardu-attack-trigger-multiplier-v1", "schema_version": 6, "template_id": "mardu-attack-trigger-multiplier-v1"});
        assert!(parse_mardu_attack_trigger_multiplier_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_mardu_attack_trigger_multiplier_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-choose-one-modal-5be0dd76fec5f49d-v1", "schema_version": 6, "template_id": "fixed-choose-one-modal-5be0dd76fec5f49d-v1"});
        assert!(parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_fixed_choose_one_modal_5be0dd76fec5f49d_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n4", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1", "schema_version": 6, "template_id": "return-target-creature-you-another-v2-fixed-up-to-1-target-set-v1"});
        assert!(parse_return_target_creature_you_another_v2_fixed_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_return_target_creature_you_another_v2_fixed_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "predefined-monster-role-stats-same-target-v1", "schema_version": 6, "template_id": "predefined-monster-role-stats-same-target-v1"});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_predefined_monster_role_stats_same_target_v1_spec(6, &bad_hid).is_err());
        assert!(parse_predefined_monster_role_stats_same_target_v1_spec(6, &json!([])).is_err());
    }
}
