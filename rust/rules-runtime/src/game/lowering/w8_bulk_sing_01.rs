//! W8_HOOKLIST:
//! Additive Wave 8T MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `0`/`1`,
//! skipped all opcodes/cards already in `w8_*.rs`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8t_01_bulk_sing_01.json`).
//!
//! Covered singleton specs (45 distinct handler_ids, 45 unique cards):
//!  1. `fixed-entwine-modal-bd2c92b3a76a42ad-v1` (oracle `0007c283...`) -> `FixedEntwineModalBd2c92b3a76a42adV1Spec`
//!  2. `chosen-temporary-keyword-removal-v1` (oracle `000e5d65...`) -> `ChosenTemporaryKeywordRemovalV1Spec`
//!  3. `grant_uncounterable_hexproof_from_colors_until_end` (oracle `002965be...`) -> `GrantUncounterableHexproofFromColorsUntilESpec`
//!  4. `spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1` (oracle `006bbd8b...`) -> `SpellAdditionalCostFixedAlternativeFixedReSpec`
//!  5. `spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1` (oracle `00e36265...`) -> `SpellAdditionalCostFixedExileFromGraveyardSpec`
//!  6. `casting.multikicker.fixed-mana.v1` (oracle `01003192...`) -> `CastingMultikickerFixedManaV1Spec`
//!  7. `ability.static.enchant.v1` (oracle `010e0d5c...`) -> `AbilityStaticEnchantV1Spec`
//!  8. `eq` (oracle `011da9c5...`) -> `EqSpec`
//!  9. `replacement.explore.twice.v1` (oracle `0171861e...`) -> `ReplacementExploreTwiceV1Spec`
//! 10. `permission.cast.own-turn-creature-three-other-exile.v1` (oracle `0177b410...`) -> `PermissionCastOwnTurnCreatureThreeOtherExSpec`
//! 11. `received-damage-watch-until-cleanup-v1` (oracle `01790829...`) -> `ReceivedDamageWatchUntilCleanupV1Spec`
//! 12. `cabal_therapy_flashback_sacrifice_creature` (oracle `018107d1...`) -> `CabalTherapyFlashbackSacrificeCreatureSpec`
//! 13. `first-spell-reveal-less-mana-cast-or-hand-v1` (oracle `01a79429...`) -> `FirstSpellRevealLessManaCastOrHandV1Spec`
//! 14. `continuous.anthem.subtype-goad.v1` (oracle `01b7ced9...`) -> `ContinuousAnthemSubtypeGoadV1Spec`
//! 15. `fixed-source-reflection-v2` (oracle `01f29158...`) -> `FixedSourceReflectionV2Spec`
//! 16. `target-graveyard-printed-price-flashback-v1` (oracle `02070488...`) -> `TargetGraveyardPrintedPriceFlashbackV1Spec`
//! 17. `public-target-spell-cost-v4` (oracle `0237cccc...`) -> `PublicTargetSpellCostV4Spec`
//! 18. `terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1` (oracle `02393093...`) -> `TerminalSpellSelfExileV1ReturnTargetInstaSpec`
//! 19. `spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2` (oracle `025939a0...`) -> `SpellAdditionalCostAnnouncedXLifeV1DamageSpec`
//! 20. `winota-top6-human-attacking-indestructible-v1` (oracle `02598a35...`) -> `WinotaTop6HumanAttackingIndestructibleV1Spec`
//! 21. `temporary-creature-copy-set-all_other_creatures-v1` (oracle `026b7221...`) -> `TemporaryCreatureCopySetAllOtherCreaturesSpec`
//! 22. `ne` (oracle `026ef98e...`) -> `NeSpec`
//! 23. `remove-fixed-counter-creature-v1` (oracle `02765930...`) -> `RemoveFixedCounterCreatureV1Spec`
//! 24. `regenerate-this-permanent-v1` (oracle `027b0223...`) -> `RegenerateThisPermanentV1Spec`
//! 25. `opponent-combat-damage-subtype-draw-loss-v1` (oracle `028dcef2...`) -> `OpponentCombatDamageSubtypeDrawLossV1Spec`
//! 26. `off-turn-cast-caster-draw-v1` (oracle `028f2c1d...`) -> `OffTurnCastCasterDrawV1Spec`
//! 27. `life-gain-fixed-addition-controller-static-v1` (oracle `02be0b99...`) -> `LifeGainFixedAdditionControllerStaticV1Spec`
//! 28. `destroy-target-permanent-v2` (oracle `02f062f5...`) -> `DestroyTargetPermanentV2Spec`
//! 29. `damage-creature-without-flying-v1` (oracle `03199a9e...`) -> `DamageCreatureWithoutFlyingV1Spec`
//! 30. `modular-sunburst-entry-counter-v1` (oracle `03436524...`) -> `ModularSunburstEntryCounterV1Spec`
//! 31. `temporary-indestructible-and-received-damage-counters-v1` (oracle `0389b48a...`) -> `TemporaryIndestructibleAndReceivedDamageCouSpec`
//! 32. `place_counters_on_set` (oracle `038c0165...`) -> `PlaceCountersOnSetSpec`
//! 33. `exile-target-creature-mana-value-3-or-less-opponent-v2` (oracle `03c35670...`) -> `ExileTargetCreatureManaValue3OrLessOpponSpec`
//! 34. `targeted-controller-creature-damage-redirection-v1` (oracle `03c47f1c...`) -> `TargetedControllerCreatureDamageRedirectionSpec`
//! 35. `turn-spell-source-color-protection-v1` (oracle `03f5946b...`) -> `TurnSpellSourceColorProtectionV1Spec`
//! 36. `spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1` (oracle `044ea111...`) -> `SpellAdditionalCostFixedSacrificeArtifactOSpec`
//! 37. `rule.player.match-outcome-restriction.v1` (oracle `046add85...`) -> `RulePlayerMatchOutcomeRestrictionV1Spec`
//! 38. `return_nonland_or_suspended` (oracle `048f4bb9...`) -> `ReturnNonlandOrSuspendedSpec`
//! 39. `tap-target-nonland-permanent-v3-mana-x-target-set-v1` (oracle `049e9963...`) -> `TapTargetNonlandPermanentV3ManaXTargetSeSpec`
//! 40. `spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1` (oracle `04eb4fc0...`) -> `SpellAdditionalCostFixedSacrificeCreatureVSpec`
//! 41. `destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1` (oracle `0517f736...`) -> `DestroyTargetEnchantmentV2FixedExactly2TaSpec`
//! 42. `destroy-target-permanent-non-creature-v2` (oracle `05e9b55e...`) -> `DestroyTargetPermanentNonCreatureV2Spec`
//! 43. `public_library_piles` (oracle `060209fa...`) -> `PublicLibraryPilesSpec`
//! 44. `return-target-permanent-v2` (oracle `060b1a76...`) -> `ReturnTargetPermanentV2Spec`
//! 45. `continuous.characteristics.nonowner-creature-modifier.v1` (oracle `060ef981...`) -> `ContinuousCharacteristicsNonownerCreatureModSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_01;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "fixed-entwine-modal-bd2c92b3a76a42ad-v1" => super::w8_bulk_sing_01::parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(ctx.schema_version, node)
//!      - "chosen-temporary-keyword-removal-v1" => super::w8_bulk_sing_01::parse_chosen_temporary_keyword_removal_v1_spec(ctx.schema_version, node)
//!      - "grant_uncounterable_hexproof_from_colors_until_end" => super::w8_bulk_sing_01::parse_grant_uncounterable_hexproof_from_colors_until_e_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1" => super::w8_bulk_sing_01::parse_spell_additional_cost_fixed_alternative_fixed_re_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1" => super::w8_bulk_sing_01::parse_spell_additional_cost_fixed_exile_from_graveyard_spec(ctx.schema_version, node)
//!      - "casting.multikicker.fixed-mana.v1" => super::w8_bulk_sing_01::parse_casting_multikicker_fixed_mana_v1_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1" => super::w8_bulk_sing_01::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "eq" => super::w8_bulk_sing_01::parse_eq_spec(ctx.schema_version, node)
//!      - "replacement.explore.twice.v1" => super::w8_bulk_sing_01::parse_replacement_explore_twice_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.own-turn-creature-three-other-exile.v1" => super::w8_bulk_sing_01::parse_permission_cast_own_turn_creature_three_other_ex_spec(ctx.schema_version, node)
//!      - "received-damage-watch-until-cleanup-v1" => super::w8_bulk_sing_01::parse_received_damage_watch_until_cleanup_v1_spec(ctx.schema_version, node)
//!      - "cabal_therapy_flashback_sacrifice_creature" => super::w8_bulk_sing_01::parse_cabal_therapy_flashback_sacrifice_creature_spec(ctx.schema_version, node)
//!      - "first-spell-reveal-less-mana-cast-or-hand-v1" => super::w8_bulk_sing_01::parse_first_spell_reveal_less_mana_cast_or_hand_v1_spec(ctx.schema_version, node)
//!      - "continuous.anthem.subtype-goad.v1" => super::w8_bulk_sing_01::parse_continuous_anthem_subtype_goad_v1_spec(ctx.schema_version, node)
//!      - "fixed-source-reflection-v2" => super::w8_bulk_sing_01::parse_fixed_source_reflection_v2_spec(ctx.schema_version, node)
//!      - "target-graveyard-printed-price-flashback-v1" => super::w8_bulk_sing_01::parse_target_graveyard_printed_price_flashback_v1_spec(ctx.schema_version, node)
//!      - "public-target-spell-cost-v4" => super::w8_bulk_sing_01::parse_public_target_spell_cost_v4_spec(ctx.schema_version, node)
//!      - "terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1" => super::w8_bulk_sing_01::parse_terminal_spell_self_exile_v1_return_target_insta_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2" => super::w8_bulk_sing_01::parse_spell_additional_cost_announced_x_life_v1_damage_spec(ctx.schema_version, node)
//!      - "winota-top6-human-attacking-indestructible-v1" => super::w8_bulk_sing_01::parse_winota_top6_human_attacking_indestructible_v1_spec(ctx.schema_version, node)
//!      - "temporary-creature-copy-set-all_other_creatures-v1" => super::w8_bulk_sing_01::parse_temporary_creature_copy_set_all_other_creatures_spec(ctx.schema_version, node)
//!      - "ne" => super::w8_bulk_sing_01::parse_ne_spec(ctx.schema_version, node)
//!      - "remove-fixed-counter-creature-v1" => super::w8_bulk_sing_01::parse_remove_fixed_counter_creature_v1_spec(ctx.schema_version, node)
//!      - "regenerate-this-permanent-v1" => super::w8_bulk_sing_01::parse_regenerate_this_permanent_v1_spec(ctx.schema_version, node)
//!      - "opponent-combat-damage-subtype-draw-loss-v1" => super::w8_bulk_sing_01::parse_opponent_combat_damage_subtype_draw_loss_v1_spec(ctx.schema_version, node)
//!      - "off-turn-cast-caster-draw-v1" => super::w8_bulk_sing_01::parse_off_turn_cast_caster_draw_v1_spec(ctx.schema_version, node)
//!      - "life-gain-fixed-addition-controller-static-v1" => super::w8_bulk_sing_01::parse_life_gain_fixed_addition_controller_static_v1_spec(ctx.schema_version, node)
//!      - "destroy-target-permanent-v2" => super::w8_bulk_sing_01::parse_destroy_target_permanent_v2_spec(ctx.schema_version, node)
//!      - "damage-creature-without-flying-v1" => super::w8_bulk_sing_01::parse_damage_creature_without_flying_v1_spec(ctx.schema_version, node)
//!      - "modular-sunburst-entry-counter-v1" => super::w8_bulk_sing_01::parse_modular_sunburst_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "temporary-indestructible-and-received-damage-counters-v1" => super::w8_bulk_sing_01::parse_temporary_indestructible_and_received_damage_cou_spec(ctx.schema_version, node)
//!      - "place_counters_on_set" => super::w8_bulk_sing_01::parse_place_counters_on_set_spec(ctx.schema_version, node)
//!      - "exile-target-creature-mana-value-3-or-less-opponent-v2" => super::w8_bulk_sing_01::parse_exile_target_creature_mana_value_3_or_less_oppon_spec(ctx.schema_version, node)
//!      - "targeted-controller-creature-damage-redirection-v1" => super::w8_bulk_sing_01::parse_targeted_controller_creature_damage_redirection_spec(ctx.schema_version, node)
//!      - "turn-spell-source-color-protection-v1" => super::w8_bulk_sing_01::parse_turn_spell_source_color_protection_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1" => super::w8_bulk_sing_01::parse_spell_additional_cost_fixed_sacrifice_artifact_o_spec(ctx.schema_version, node)
//!      - "rule.player.match-outcome-restriction.v1" => super::w8_bulk_sing_01::parse_rule_player_match_outcome_restriction_v1_spec(ctx.schema_version, node)
//!      - "return_nonland_or_suspended" => super::w8_bulk_sing_01::parse_return_nonland_or_suspended_spec(ctx.schema_version, node)
//!      - "tap-target-nonland-permanent-v3-mana-x-target-set-v1" => super::w8_bulk_sing_01::parse_tap_target_nonland_permanent_v3_mana_x_target_se_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1" => super::w8_bulk_sing_01::parse_spell_additional_cost_fixed_sacrifice_creature_v_spec(ctx.schema_version, node)
//!      - "destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1" => super::w8_bulk_sing_01::parse_destroy_target_enchantment_v2_fixed_exactly_2_ta_spec(ctx.schema_version, node)
//!      - "destroy-target-permanent-non-creature-v2" => super::w8_bulk_sing_01::parse_destroy_target_permanent_non_creature_v2_spec(ctx.schema_version, node)
//!      - "public_library_piles" => super::w8_bulk_sing_01::parse_public_library_piles_spec(ctx.schema_version, node)
//!      - "return-target-permanent-v2" => super::w8_bulk_sing_01::parse_return_target_permanent_v2_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.nonowner-creature-modifier.v1" => super::w8_bulk_sing_01::parse_continuous_characteristics_nonowner_creature_mod_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_01_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_01_SCHEMA_VERSION}, got {schema_version}"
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

// [01] fixed-entwine-modal-bd2c92b3a76a42ad-v1 (template: fixed-entwine-modal-bd2c92b3a76a42ad-v1)
const KEYS_01: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwineModalBd2c92b3a76a42adV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedEntwineModalBd2c92b3a76a42adV1Spec> {
    parse_strict_node::<FixedEntwineModalBd2c92b3a76a42adV1Spec>(schema_version, value, "fixed-entwine-modal-bd2c92b3a76a42ad-v1", KEYS_01)
}

// [02] chosen-temporary-keyword-removal-v1 (template: chosen-temporary-keyword-removal-v1)
const KEYS_02: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChosenTemporaryKeywordRemovalV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_chosen_temporary_keyword_removal_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ChosenTemporaryKeywordRemovalV1Spec> {
    parse_strict_node::<ChosenTemporaryKeywordRemovalV1Spec>(schema_version, value, "chosen-temporary-keyword-removal-v1", KEYS_02)
}

// [03] grant_uncounterable_hexproof_from_colors_until_end (template: fixed-turn-counter-and-color-hexproof-v1)
const KEYS_03: &[&str] = &["colors", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantUncounterableHexproofFromColorsUntilESpec {
    pub colors: Value,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_grant_uncounterable_hexproof_from_colors_until_e_spec(schema_version: u16, value: &Value) -> LoweringResult<GrantUncounterableHexproofFromColorsUntilESpec> {
    parse_strict_node::<GrantUncounterableHexproofFromColorsUntilESpec>(schema_version, value, "grant_uncounterable_hexproof_from_colors_until_end", KEYS_03)
}

// [04] spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1 (template: spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1)
const KEYS_04: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedAlternativeFixedReSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_alternative_fixed_re_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedAlternativeFixedReSpec> {
    parse_strict_node::<SpellAdditionalCostFixedAlternativeFixedReSpec>(schema_version, value, "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1", KEYS_04)
}

// [05] spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1 (template: spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1)
const KEYS_05: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedExileFromGraveyardSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_exile_from_graveyard_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedExileFromGraveyardSpec> {
    parse_strict_node::<SpellAdditionalCostFixedExileFromGraveyardSpec>(schema_version, value, "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1", KEYS_05)
}

// [06] casting.multikicker.fixed-mana.v1 (template: linked-multikicker-count-result-v1)
const KEYS_06: &[&str] = &["event", "handler_id", "multikicker", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingMultikickerFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub multikicker: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_casting_multikicker_fixed_mana_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CastingMultikickerFixedManaV1Spec> {
    parse_strict_node::<CastingMultikickerFixedManaV1Spec>(schema_version, value, "casting.multikicker.fixed-mana.v1", KEYS_06)
}

// [07] ability.static.enchant.v1 (template: fixed-control-until_end_of_turn-creature-v1)
const KEYS_07: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_enchant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    parse_strict_node::<AbilityStaticEnchantV1Spec>(schema_version, value, "ability.static.enchant.v1", KEYS_07)
}

// [08] eq (template: controlled-token-entry-ordered-ordinal-results-v1)
const KEYS_08: &[&str] = &["field", "handler_id", "op", "schema_version", "value"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EqSpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub value: String,
}

pub fn parse_eq_spec(schema_version: u16, value: &Value) -> LoweringResult<EqSpec> {
    parse_strict_node::<EqSpec>(schema_version, value, "eq", KEYS_08)
}

// [09] replacement.explore.twice.v1 (template: topography-tracker-explore-twice-v1)
const KEYS_09: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementExploreTwiceV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: u16,
}

pub fn parse_replacement_explore_twice_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementExploreTwiceV1Spec> {
    parse_strict_node::<ReplacementExploreTwiceV1Spec>(schema_version, value, "replacement.explore.twice.v1", KEYS_09)
}

// [10] permission.cast.own-turn-creature-three-other-exile.v1 (template: own-turn-creature-graveyard-three-other-exile-v1)
const KEYS_10: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastOwnTurnCreatureThreeOtherExSpec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_permission_cast_own_turn_creature_three_other_ex_spec(schema_version: u16, value: &Value) -> LoweringResult<PermissionCastOwnTurnCreatureThreeOtherExSpec> {
    parse_strict_node::<PermissionCastOwnTurnCreatureThreeOtherExSpec>(schema_version, value, "permission.cast.own-turn-creature-three-other-exile.v1", KEYS_10)
}

// [11] received-damage-watch-until-cleanup-v1 (template: received-damage-watch-until-cleanup-v1)
const KEYS_11: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReceivedDamageWatchUntilCleanupV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_received_damage_watch_until_cleanup_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReceivedDamageWatchUntilCleanupV1Spec> {
    parse_strict_node::<ReceivedDamageWatchUntilCleanupV1Spec>(schema_version, value, "received-damage-watch-until-cleanup-v1", KEYS_11)
}

// [12] cabal_therapy_flashback_sacrifice_creature (template: cabal-therapy-named-nonland-hand-discard-v1)
const KEYS_12: &[&str] = &["exile_on_leave_stack", "handler_id", "op", "sacrifice_count", "sacrifice_type", "schema_version", "version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CabalTherapyFlashbackSacrificeCreatureSpec {
    pub exile_on_leave_stack: bool,
    pub handler_id: String,
    pub op: String,
    pub sacrifice_count: i64,
    pub sacrifice_type: String,
    pub schema_version: u16,
    pub version: i64,
}

pub fn parse_cabal_therapy_flashback_sacrifice_creature_spec(schema_version: u16, value: &Value) -> LoweringResult<CabalTherapyFlashbackSacrificeCreatureSpec> {
    parse_strict_node::<CabalTherapyFlashbackSacrificeCreatureSpec>(schema_version, value, "cabal_therapy_flashback_sacrifice_creature", KEYS_12)
}

// [13] first-spell-reveal-less-mana-cast-or-hand-v1 (template: first-spell-reveal-less-mana-cast-or-hand-v1)
const KEYS_13: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FirstSpellRevealLessManaCastOrHandV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_first_spell_reveal_less_mana_cast_or_hand_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FirstSpellRevealLessManaCastOrHandV1Spec> {
    parse_strict_node::<FirstSpellRevealLessManaCastOrHandV1Spec>(schema_version, value, "first-spell-reveal-less-mana-cast-or-hand-v1", KEYS_13)
}

// [14] continuous.anthem.subtype-goad.v1 (template: continuous-subtype-goad-anthem-v1)
const KEYS_14: &[&str] = &["event", "handler_id", "power", "schema_version", "subtype", "toughness"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemSubtypeGoadV1Spec {
    pub event: String,
    pub handler_id: String,
    pub power: i64,
    pub schema_version: u16,
    pub subtype: String,
    pub toughness: i64,
}

pub fn parse_continuous_anthem_subtype_goad_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAnthemSubtypeGoadV1Spec> {
    parse_strict_node::<ContinuousAnthemSubtypeGoadV1Spec>(schema_version, value, "continuous.anthem.subtype-goad.v1", KEYS_14)
}

// [15] fixed-source-reflection-v2 (template: fixed-source-reflection-v2)
const KEYS_15: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSourceReflectionV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_source_reflection_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedSourceReflectionV2Spec> {
    parse_strict_node::<FixedSourceReflectionV2Spec>(schema_version, value, "fixed-source-reflection-v2", KEYS_15)
}

// [16] target-graveyard-printed-price-flashback-v1 (template: target-graveyard-printed-price-flashback-v1)
const KEYS_16: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetGraveyardPrintedPriceFlashbackV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_target_graveyard_printed_price_flashback_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<TargetGraveyardPrintedPriceFlashbackV1Spec> {
    parse_strict_node::<TargetGraveyardPrintedPriceFlashbackV1Spec>(schema_version, value, "target-graveyard-printed-price-flashback-v1", KEYS_16)
}

// [17] public-target-spell-cost-v4 (template: public-target-spell-cost-v4)
const KEYS_17: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicTargetSpellCostV4Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_public_target_spell_cost_v4_spec(schema_version: u16, value: &Value) -> LoweringResult<PublicTargetSpellCostV4Spec> {
    parse_strict_node::<PublicTargetSpellCostV4Spec>(schema_version, value, "public-target-spell-cost-v4", KEYS_17)
}

// [18] terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1 (template: terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1)
const KEYS_18: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TerminalSpellSelfExileV1ReturnTargetInstaSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_terminal_spell_self_exile_v1_return_target_insta_spec(schema_version: u16, value: &Value) -> LoweringResult<TerminalSpellSelfExileV1ReturnTargetInstaSpec> {
    parse_strict_node::<TerminalSpellSelfExileV1ReturnTargetInstaSpec>(schema_version, value, "terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1", KEYS_18)
}

// [19] spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2 (template: spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2)
const KEYS_19: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostAnnouncedXLifeV1DamageSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_announced_x_life_v1_damage_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostAnnouncedXLifeV1DamageSpec> {
    parse_strict_node::<SpellAdditionalCostAnnouncedXLifeV1DamageSpec>(schema_version, value, "spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2", KEYS_19)
}

// [20] winota-top6-human-attacking-indestructible-v1 (template: winota-top6-human-attacking-indestructible-v1)
const KEYS_20: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WinotaTop6HumanAttackingIndestructibleV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_winota_top6_human_attacking_indestructible_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<WinotaTop6HumanAttackingIndestructibleV1Spec> {
    parse_strict_node::<WinotaTop6HumanAttackingIndestructibleV1Spec>(schema_version, value, "winota-top6-human-attacking-indestructible-v1", KEYS_20)
}

// [21] temporary-creature-copy-set-all_other_creatures-v1 (template: temporary-creature-copy-set-all_other_creatures-v1)
const KEYS_21: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryCreatureCopySetAllOtherCreaturesSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_temporary_creature_copy_set_all_other_creatures_spec(schema_version: u16, value: &Value) -> LoweringResult<TemporaryCreatureCopySetAllOtherCreaturesSpec> {
    parse_strict_node::<TemporaryCreatureCopySetAllOtherCreaturesSpec>(schema_version, value, "temporary-creature-copy-set-all_other_creatures-v1", KEYS_21)
}

// [22] ne (template: fixed-control-until_source_leaves-creature-with-+1/+1-counter-v1)
const KEYS_22: &[&str] = &["field", "handler_id", "op", "schema_version", "value"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NeSpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub value: String,
}

pub fn parse_ne_spec(schema_version: u16, value: &Value) -> LoweringResult<NeSpec> {
    parse_strict_node::<NeSpec>(schema_version, value, "ne", KEYS_22)
}

// [23] remove-fixed-counter-creature-v1 (template: remove-fixed-counter-creature-v1)
const KEYS_23: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RemoveFixedCounterCreatureV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_remove_fixed_counter_creature_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<RemoveFixedCounterCreatureV1Spec> {
    parse_strict_node::<RemoveFixedCounterCreatureV1Spec>(schema_version, value, "remove-fixed-counter-creature-v1", KEYS_23)
}

// [24] regenerate-this-permanent-v1 (template: regenerate-this-permanent-v1)
const KEYS_24: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateThisPermanentV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_regenerate_this_permanent_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<RegenerateThisPermanentV1Spec> {
    parse_strict_node::<RegenerateThisPermanentV1Spec>(schema_version, value, "regenerate-this-permanent-v1", KEYS_24)
}

// [25] opponent-combat-damage-subtype-draw-loss-v1 (template: opponent-combat-damage-subtype-draw-loss-v1)
const KEYS_25: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentCombatDamageSubtypeDrawLossV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_opponent_combat_damage_subtype_draw_loss_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<OpponentCombatDamageSubtypeDrawLossV1Spec> {
    parse_strict_node::<OpponentCombatDamageSubtypeDrawLossV1Spec>(schema_version, value, "opponent-combat-damage-subtype-draw-loss-v1", KEYS_25)
}

// [26] off-turn-cast-caster-draw-v1 (template: off-turn-cast-caster-draw-v1)
const KEYS_26: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OffTurnCastCasterDrawV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_off_turn_cast_caster_draw_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<OffTurnCastCasterDrawV1Spec> {
    parse_strict_node::<OffTurnCastCasterDrawV1Spec>(schema_version, value, "off-turn-cast-caster-draw-v1", KEYS_26)
}

// [27] life-gain-fixed-addition-controller-static-v1 (template: life-gain-fixed-addition-controller-static-v1)
const KEYS_27: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainFixedAdditionControllerStaticV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_life_gain_fixed_addition_controller_static_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<LifeGainFixedAdditionControllerStaticV1Spec> {
    parse_strict_node::<LifeGainFixedAdditionControllerStaticV1Spec>(schema_version, value, "life-gain-fixed-addition-controller-static-v1", KEYS_27)
}

// [28] destroy-target-permanent-v2 (template: destroy-target-permanent-v2)
const KEYS_28: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetPermanentV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_destroy_target_permanent_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<DestroyTargetPermanentV2Spec> {
    parse_strict_node::<DestroyTargetPermanentV2Spec>(schema_version, value, "destroy-target-permanent-v2", KEYS_28)
}

// [29] damage-creature-without-flying-v1 (template: damage-creature-without-flying-v1)
const KEYS_29: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageCreatureWithoutFlyingV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_creature_without_flying_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageCreatureWithoutFlyingV1Spec> {
    parse_strict_node::<DamageCreatureWithoutFlyingV1Spec>(schema_version, value, "damage-creature-without-flying-v1", KEYS_29)
}

// [30] modular-sunburst-entry-counter-v1 (template: modular-sunburst-entry-counter-v1)
const KEYS_30: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModularSunburstEntryCounterV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_modular_sunburst_entry_counter_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModularSunburstEntryCounterV1Spec> {
    parse_strict_node::<ModularSunburstEntryCounterV1Spec>(schema_version, value, "modular-sunburst-entry-counter-v1", KEYS_30)
}

// [31] temporary-indestructible-and-received-damage-counters-v1 (template: temporary-indestructible-and-received-damage-counters-v1)
const KEYS_31: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryIndestructibleAndReceivedDamageCouSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_temporary_indestructible_and_received_damage_cou_spec(schema_version: u16, value: &Value) -> LoweringResult<TemporaryIndestructibleAndReceivedDamageCouSpec> {
    parse_strict_node::<TemporaryIndestructibleAndReceivedDamageCouSpec>(schema_version, value, "temporary-indestructible-and-received-damage-counters-v1", KEYS_31)
}

// [32] place_counters_on_set (template: terminal-spell-self-shuffle-v1+place-fixed-counter-set-1decf37d84576993-untargeted-v1)
const KEYS_32: &[&str] = &["amount", "counter", "handler_id", "op", "schema_version", "set", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpec {
    pub amount: Value,
    pub counter: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub set: Value,
    pub source: String,
}

pub fn parse_place_counters_on_set_spec(schema_version: u16, value: &Value) -> LoweringResult<PlaceCountersOnSetSpec> {
    parse_strict_node::<PlaceCountersOnSetSpec>(schema_version, value, "place_counters_on_set", KEYS_32)
}

// [33] exile-target-creature-mana-value-3-or-less-opponent-v2 (template: exile-target-creature-mana-value-3-or-less-opponent-v2)
const KEYS_33: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTargetCreatureManaValue3OrLessOpponSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_exile_target_creature_mana_value_3_or_less_oppon_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileTargetCreatureManaValue3OrLessOpponSpec> {
    parse_strict_node::<ExileTargetCreatureManaValue3OrLessOpponSpec>(schema_version, value, "exile-target-creature-mana-value-3-or-less-opponent-v2", KEYS_33)
}

// [34] targeted-controller-creature-damage-redirection-v1 (template: targeted-controller-creature-damage-redirection-v1)
const KEYS_34: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedControllerCreatureDamageRedirectionSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_targeted_controller_creature_damage_redirection_spec(schema_version: u16, value: &Value) -> LoweringResult<TargetedControllerCreatureDamageRedirectionSpec> {
    parse_strict_node::<TargetedControllerCreatureDamageRedirectionSpec>(schema_version, value, "targeted-controller-creature-damage-redirection-v1", KEYS_34)
}

// [35] turn-spell-source-color-protection-v1 (template: turn-spell-source-color-protection-v1)
const KEYS_35: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnSpellSourceColorProtectionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_turn_spell_source_color_protection_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<TurnSpellSourceColorProtectionV1Spec> {
    parse_strict_node::<TurnSpellSourceColorProtectionV1Spec>(schema_version, value, "turn-spell-source-color-protection-v1", KEYS_35)
}

// [36] spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1 (template: spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1)
const KEYS_36: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedSacrificeArtifactOSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_sacrifice_artifact_o_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedSacrificeArtifactOSpec> {
    parse_strict_node::<SpellAdditionalCostFixedSacrificeArtifactOSpec>(schema_version, value, "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1", KEYS_36)
}

// [37] rule.player.match-outcome-restriction.v1 (template: paid-grant-angel-match-outcome-v1)
const KEYS_37: &[&str] = &["event", "handler_id", "kind", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RulePlayerMatchOutcomeRestrictionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kind: String,
    pub schema_version: u16,
}

pub fn parse_rule_player_match_outcome_restriction_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<RulePlayerMatchOutcomeRestrictionV1Spec> {
    parse_strict_node::<RulePlayerMatchOutcomeRestrictionV1Spec>(schema_version, value, "rule.player.match-outcome-restriction.v1", KEYS_37)
}

// [38] return_nonland_or_suspended (template: return-nonland-or-suspended-v1)
const KEYS_38: &[&str] = &["handler_id", "op", "schema_version", "source", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnNonlandOrSuspendedSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
    pub target: String,
}

pub fn parse_return_nonland_or_suspended_spec(schema_version: u16, value: &Value) -> LoweringResult<ReturnNonlandOrSuspendedSpec> {
    parse_strict_node::<ReturnNonlandOrSuspendedSpec>(schema_version, value, "return_nonland_or_suspended", KEYS_38)
}

// [39] tap-target-nonland-permanent-v3-mana-x-target-set-v1 (template: tap-target-nonland-permanent-v3-mana-x-target-set-v1)
const KEYS_39: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetNonlandPermanentV3ManaXTargetSeSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_tap_target_nonland_permanent_v3_mana_x_target_se_spec(schema_version: u16, value: &Value) -> LoweringResult<TapTargetNonlandPermanentV3ManaXTargetSeSpec> {
    parse_strict_node::<TapTargetNonlandPermanentV3ManaXTargetSeSpec>(schema_version, value, "tap-target-nonland-permanent-v3-mana-x-target-set-v1", KEYS_39)
}

// [40] spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1 (template: spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1)
const KEYS_40: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedSacrificeCreatureVSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_sacrifice_creature_v_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedSacrificeCreatureVSpec> {
    parse_strict_node::<SpellAdditionalCostFixedSacrificeCreatureVSpec>(schema_version, value, "spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1", KEYS_40)
}

// [41] destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1 (template: destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1)
const KEYS_41: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetEnchantmentV2FixedExactly2TaSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_destroy_target_enchantment_v2_fixed_exactly_2_ta_spec(schema_version: u16, value: &Value) -> LoweringResult<DestroyTargetEnchantmentV2FixedExactly2TaSpec> {
    parse_strict_node::<DestroyTargetEnchantmentV2FixedExactly2TaSpec>(schema_version, value, "destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1", KEYS_41)
}

// [42] destroy-target-permanent-non-creature-v2 (template: destroy-target-permanent-non-creature-v2)
const KEYS_42: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetPermanentNonCreatureV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_destroy_target_permanent_non_creature_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<DestroyTargetPermanentNonCreatureV2Spec> {
    parse_strict_node::<DestroyTargetPermanentNonCreatureV2Spec>(schema_version, value, "destroy-target-permanent-non-creature-v2", KEYS_42)
}

// [43] public_library_piles (template: public-library-pair-with-silver-v1)
const KEYS_43: &[&str] = &["handler_id", "look_count", "op", "opponent_role", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PublicLibraryPilesSpec {
    pub handler_id: String,
    pub look_count: i64,
    pub op: String,
    pub opponent_role: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_public_library_piles_spec(schema_version: u16, value: &Value) -> LoweringResult<PublicLibraryPilesSpec> {
    parse_strict_node::<PublicLibraryPilesSpec>(schema_version, value, "public_library_piles", KEYS_43)
}

// [44] return-target-permanent-v2 (template: return-target-permanent-v2)
const KEYS_44: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnTargetPermanentV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_return_target_permanent_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<ReturnTargetPermanentV2Spec> {
    parse_strict_node::<ReturnTargetPermanentV2Spec>(schema_version, value, "return-target-permanent-v2", KEYS_44)
}

// [45] continuous.characteristics.nonowner-creature-modifier.v1 (template: static-nonowner-creature-modifier-v1)
const KEYS_45: &[&str] = &["event", "handler_id", "modifier", "predicate", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsNonownerCreatureModSpec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub predicate: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_characteristics_nonowner_creature_mod_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsNonownerCreatureModSpec> {
    parse_strict_node::<ContinuousCharacteristicsNonownerCreatureModSpec>(schema_version, value, "continuous.characteristics.nonowner-creature-modifier.v1", KEYS_45)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (10 tests covering all 45 specs + v6 / unknown-key)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1", "schema_version": 6, "template_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1"});
        let parsed = parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "chosen-temporary-keyword-removal-v1", "schema_version": 6, "template_id": "chosen-temporary-keyword-removal-v1"});
        let parsed = parse_chosen_temporary_keyword_removal_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"colors": ["U", "B"], "handler_id": "grant_uncounterable_hexproof_from_colors_until_end", "op": "grant_uncounterable_hexproof_from_colors_until_end", "player": "$controller", "schema_version": 6});
        let parsed = parse_grant_uncounterable_hexproof_from_colors_until_e_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1"});
        let parsed = parse_spell_additional_cost_fixed_alternative_fixed_re_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1"});
        let parsed = parse_spell_additional_cost_fixed_exile_from_graveyard_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"event": "cast.cost", "handler_id": "casting.multikicker.fixed-mana.v1", "multikicker": {"instance_id": "front:multikicker:line:1", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_casting_multikicker_fixed_mana_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "land", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 6});
        let parsed = parse_ability_static_enchant_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "controller", "handler_id": "eq", "op": "eq", "schema_version": 6, "value": "$source.controller"});
        let parsed = parse_eq_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"affected_permanent": "controlled_creature"}, "event": "replace", "handler_id": "replacement.explore.twice.v1", "modification": {"action": "explore_twice"}, "schema_version": 6});
        let parsed = parse_replacement_explore_twice_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.cost", "grant": {"origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []}], "schema_version": 8, "source_scope": "three_other_exile_on_own_turn", "without_mana_cost": false}, "handler_id": "permission.cast.own-turn-creature-three-other-exile.v1", "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_permission_cast_own_turn_creature_three_other_ex_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "received-damage-watch-until-cleanup-v1", "schema_version": 6, "template_id": "received-damage-watch-until-cleanup-v1"});
        let parsed = parse_received_damage_watch_until_cleanup_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"exile_on_leave_stack": true, "handler_id": "cabal_therapy_flashback_sacrifice_creature", "op": "cabal_therapy_flashback_sacrifice_creature", "sacrifice_count": 1, "sacrifice_type": "creature", "schema_version": 6, "version": 1});
        let parsed = parse_cabal_therapy_flashback_sacrifice_creature_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "first-spell-reveal-less-mana-cast-or-hand-v1", "schema_version": 6, "template_id": "first-spell-reveal-less-mana-cast-or-hand-v1"});
        let parsed = parse_first_spell_reveal_less_mana_cast_or_hand_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "continuous.anthem.subtype-goad.v1", "power": 1, "schema_version": 6, "subtype": "tribble", "toughness": 0});
        let parsed = parse_continuous_anthem_subtype_goad_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-source-reflection-v2", "schema_version": 6, "template_id": "fixed-source-reflection-v2"});
        let parsed = parse_fixed_source_reflection_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "target-graveyard-printed-price-flashback-v1", "schema_version": 6, "template_id": "target-graveyard-printed-price-flashback-v1"});
        let parsed = parse_target_graveyard_printed_price_flashback_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "cast.cost.modify", "face_id": "front", "handler_id": "public-target-spell-cost-v4", "schema_version": 6, "template_id": "public-target-spell-cost-v4"});
        let parsed = parse_public_target_spell_cost_v4_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1", "schema_version": 6, "template_id": "terminal-spell-self-exile-v1+return-target-instant-or-sorcery-card-from-own-graveyard-v1"});
        let parsed = parse_terminal_spell_self_exile_v1_return_target_insta_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2", "schema_version": 6, "template_id": "spell-additional-cost-announced-x-life-v1+damage-announced-allocation-v2"});
        let parsed = parse_spell_additional_cost_announced_x_life_v1_damage_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "creature.attacks", "face_id": "front", "handler_id": "winota-top6-human-attacking-indestructible-v1", "schema_version": 6, "template_id": "winota-top6-human-attacking-indestructible-v1"});
        let parsed = parse_winota_top6_human_attacking_indestructible_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "temporary-creature-copy-set-all_other_creatures-v1", "schema_version": 6, "template_id": "temporary-creature-copy-set-all_other_creatures-v1"});
        let parsed = parse_temporary_creature_copy_set_all_other_creatures_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "card", "handler_id": "ne", "op": "ne", "schema_version": 6, "value": "$source.ref"});
        let parsed = parse_ne_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab2", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "remove-fixed-counter-creature-v1", "schema_version": 6, "template_id": "remove-fixed-counter-creature-v1"});
        let parsed = parse_remove_fixed_counter_creature_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:granted:front:n2", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "regenerate-this-permanent-v1", "schema_version": 6, "template_id": "regenerate-this-permanent-v1"});
        let parsed = parse_regenerate_this_permanent_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "damage.dealt.opponent_combat_by_subtype", "face_id": "front", "handler_id": "opponent-combat-damage-subtype-draw-loss-v1", "schema_version": 6, "template_id": "opponent-combat-damage-subtype-draw-loss-v1"});
        let parsed = parse_opponent_combat_damage_subtype_draw_loss_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "off-turn-cast-caster-draw-v1", "schema_version": 6, "template_id": "off-turn-cast-caster-draw-v1"});
        let parsed = parse_off_turn_cast_caster_draw_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n2", "active_zone": "battlefield", "event": "life.change", "face_id": "front", "handler_id": "life-gain-fixed-addition-controller-static-v1", "schema_version": 6, "template_id": "life-gain-fixed-addition-controller-static-v1"});
        let parsed = parse_life_gain_fixed_addition_controller_static_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "destroy-target-permanent-v2", "schema_version": 6, "template_id": "destroy-target-permanent-v2"});
        let parsed = parse_destroy_target_permanent_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "damage-creature-without-flying-v1", "schema_version": 6, "template_id": "damage-creature-without-flying-v1"});
        let parsed = parse_damage_creature_without_flying_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "all", "event": "zone.change", "face_id": "front", "handler_id": "modular-sunburst-entry-counter-v1", "schema_version": 6, "template_id": "modular-sunburst-entry-counter-v1"});
        let parsed = parse_modular_sunburst_entry_counter_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "temporary-indestructible-and-received-damage-counters-v1", "schema_version": 6, "template_id": "temporary-indestructible-and-received-damage-counters-v1"});
        let parsed = parse_temporary_indestructible_and_received_damage_cou_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}, "counter": "-1/-1", "handler_id": "place_counters_on_set", "op": "place_counters_on_set", "schema_version": 6, "set": {"controller_relation": "any", "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": null}, "source": "$source"});
        let parsed = parse_place_counters_on_set_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "exile-target-creature-mana-value-3-or-less-opponent-v2", "schema_version": 6, "template_id": "exile-target-creature-mana-value-3-or-less-opponent-v2"});
        let parsed = parse_exile_target_creature_mana_value_3_or_less_oppon_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "targeted-controller-creature-damage-redirection-v1", "schema_version": 6, "template_id": "targeted-controller-creature-damage-redirection-v1"});
        let parsed = parse_targeted_controller_creature_damage_redirection_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "turn-spell-source-color-protection-v1", "schema_version": 6, "template_id": "turn-spell-source-color-protection-v1"});
        let parsed = parse_turn_spell_source_color_protection_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-sacrifice-artifact-or-creature-v1+paid-sacrifice-fixed-controller-draw-effect-sequence-v1"});
        let parsed = parse_spell_additional_cost_fixed_sacrifice_artifact_o_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "rule.player.match-outcome-restriction.v1", "kind": "controller_cannot_lose", "schema_version": 6});
        let parsed = parse_rule_player_match_outcome_restriction_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "return_nonland_or_suspended", "op": "return_nonland_or_suspended", "schema_version": 6, "source": "$source", "target": "$target.0"});
        let parsed = parse_return_nonland_or_suspended_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "tap-target-nonland-permanent-v3-mana-x-target-set-v1", "schema_version": 6, "template_id": "tap-target-nonland-permanent-v3-mana-x-target-set-v1"});
        let parsed = parse_tap_target_nonland_permanent_v3_mana_x_target_se_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-sacrifice-creature-v1+return-target-creature-you-v2-fixed-up-to-1-target-set-v1-any-number-v1"});
        let parsed = parse_spell_additional_cost_fixed_sacrifice_creature_v_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1", "schema_version": 6, "template_id": "destroy-target-enchantment-v2-fixed-exactly-2-target-set-v1"});
        let parsed = parse_destroy_target_enchantment_v2_fixed_exactly_2_ta_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "destroy-target-permanent-non-creature-v2", "schema_version": 6, "template_id": "destroy-target-permanent-non-creature-v2"});
        let parsed = parse_destroy_target_permanent_non_creature_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "public_library_piles", "look_count": 2, "op": "public_library_piles", "opponent_role": "chooser", "player": "$controller", "schema_version": 6});
        let parsed = parse_public_library_piles_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "return-target-permanent-v2", "schema_version": 6, "template_id": "return-target-permanent-v2"});
        let parsed = parse_return_target_permanent_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.nonowner-creature-modifier.v1", "modifier": {"add_abilities": ["Menace", "Deathtouch"], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 2, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 2, "type_operations": [{"field": "subtypes", "op": "add_types", "values": ["Pirate"]}]}, "predicate": {"colors_all": [], "colors_any": [], "controlled_by_nonowner": true, "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 6});
        let parsed = parse_continuous_characteristics_nonowner_creature_mod_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1", "schema_version": 6, "template_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1"});
        assert!(parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "chosen-temporary-keyword-removal-v1", "schema_version": 6, "template_id": "chosen-temporary-keyword-removal-v1"});
        assert!(parse_chosen_temporary_keyword_removal_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_chosen_temporary_keyword_removal_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"colors": ["U", "B"], "handler_id": "grant_uncounterable_hexproof_from_colors_until_end", "op": "grant_uncounterable_hexproof_from_colors_until_end", "player": "$controller", "schema_version": 6});
        assert!(parse_grant_uncounterable_hexproof_from_colors_until_e_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_grant_uncounterable_hexproof_from_colors_until_e_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-alternative-fixed-reveal-hand-or-fixed-mana-generic-1-v1+fixed-library-search-to-battlefield-v1"});
        assert!(parse_spell_additional_cost_fixed_alternative_fixed_re_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_spell_additional_cost_fixed_alternative_fixed_re_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-exile_from_graveyard-card-v1-announced-x-v3+damage-creature-v1"});
        assert!(parse_spell_additional_cost_fixed_exile_from_graveyard_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_spell_additional_cost_fixed_exile_from_graveyard_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "cast.cost", "handler_id": "casting.multikicker.fixed-mana.v1", "multikicker": {"instance_id": "front:multikicker:line:1", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 6});
        assert!(parse_casting_multikicker_fixed_mana_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_casting_multikicker_fixed_mana_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "land", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 6});
        assert!(parse_ability_static_enchant_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_ability_static_enchant_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"field": "controller", "handler_id": "eq", "op": "eq", "schema_version": 6, "value": "$source.controller"});
        assert!(parse_eq_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_eq_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"condition": {"affected_permanent": "controlled_creature"}, "event": "replace", "handler_id": "replacement.explore.twice.v1", "modification": {"action": "explore_twice"}, "schema_version": 6});
        assert!(parse_replacement_explore_twice_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_replacement_explore_twice_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "cast.cost", "grant": {"origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": []}], "schema_version": 8, "source_scope": "three_other_exile_on_own_turn", "without_mana_cost": false}, "handler_id": "permission.cast.own-turn-creature-three-other-exile.v1", "requires_complete_card_program": true, "schema_version": 6});
        assert!(parse_permission_cast_own_turn_creature_three_other_ex_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_permission_cast_own_turn_creature_three_other_ex_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1", "schema_version": 6, "template_id": "fixed-entwine-modal-bd2c92b3a76a42ad-v1"});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(6, &bad_hid).is_err());
        assert!(parse_fixed_entwine_modal_bd2c92b3a76a42ad_v1_spec(6, &json!([])).is_err());
    }
}
