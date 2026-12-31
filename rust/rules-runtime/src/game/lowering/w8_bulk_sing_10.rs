//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `2`/`3`,
//! sorted ascending, slice `[45:90]`, skipped all opcodes/cards already in
//! `w8_*.rs`), joined against `corpus_enriched_jsonl`
//! (45/45 matched; see `w8_reports/w8u_02_bulk_sing_10.json`).
//!
//! Covered singleton specs (45 distinct handlers, 45 unique cards):
//!  1. `target-player-current-life-mill-v1` (oracle `241117a0...`) -> `TargetPlayerCurrentLifeMillV1Spec`
//!  2. `p2-b5-58-sahagin-v1` (oracle `24310f49...`) -> `P2B558SahaginV1Spec`
//!  3. `controller-stat-vs-blocker-stat-v1` (oracle `245d0ccf...`) -> `ControllerStatVsBlockerStatV1Spec`
//!  4. `cast-library-top-keyword-query-v1` (oracle `24697554...`) -> `CastLibraryTopKeywordQueryV1Spec`
//!  5. `damage-death-exile-closed-effect-program-v1` (oracle `247075c5...`) -> `DamageDeathExileClosedEffectProgramV1Spec`
//!  6. `fixed-optional-effect-298bea79415ad410-v1` (oracle `24adb147...`) -> `FixedOptionalEffect298bea79415ad410V1Spec`
//!  7. `set-life-total-lowest-v1` (oracle `24b8177f...`) -> `SetLifeTotalLowestV1Spec`
//!  8. `p2-b7-03-consuming-tide-v1` (oracle `24cd8f54...`) -> `P2B703ConsumingTideV1Spec`
//!  9. `exile-target-creature-v2-fixed-up-to-2-target-set-v1` (oracle `24d194d3...`) -> `ExileTargetCreatureV2FixedUpTo2TargetSetV1Spec`
//! 10. `destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player` (oracle `25012c1f...`) -> `DestroyTargetArtifactOrEnchantmentOpponentV2FixeSpec`
//! 11. `fixed-reflexive-payment-5dd7c16b0ddda828-v1` (oracle `253bec96...`) -> `FixedReflexivePayment5dd7c16b0ddda828V1Spec`
//! 12. `spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2` (oracle `25756e33...`) -> `SpellAdditionalCostFixedAlternativeFixedSacrificSpec`
//! 13. `conditional-stack-cascade-v1` (oracle `25ca4b6c...`) -> `ConditionalStackCascadeV1Spec`
//! 14. `exiled-power-fractals-v1` (oracle `25e1d5fe...`) -> `ExiledPowerFractalsV1Spec`
//! 15. `spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1` (oracle `25f0527c...`) -> `SpellAdditionalCostFixedSacrificeCreatureV1PaidSSpec`
//! 16. `apnap-chosen-creature-type-return-v1` (oracle `25fc3bc2...`) -> `ApnapChosenCreatureTypeReturnV1Spec`
//! 17. `source-all-nonbasic-land-types-v1` (oracle `26005003...`) -> `SourceAllNonbasicLandTypesV1Spec`
//! 18. `attacking-source-controller-cast-copy-v1` (oracle `2631130e...`) -> `AttackingSourceControllerCastCopyV1Spec`
//! 19. `own-graveyard-greatest-power-return-v2` (oracle `264e60a3...`) -> `OwnGraveyardGreatestPowerReturnV2Spec`
//! 20. `end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1` (oracle `26747bdc...`) -> `EndStepOptionalSacrificeRevealLesserNonlegendarySpec`
//! 21. `mishra-attack-drain-and-meld-v1` (oracle `26a623a1...`) -> `MishraAttackDrainAndMeldV1Spec`
//! 22. `fixed-kicked-spell-condition-v1` (oracle `26d3a818...`) -> `FixedKickedSpellConditionV1Spec`
//! 23. `spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1` (oracle `26e549c0...`) -> `SpellAdditionalCostSacrificeCreatureAnnouncedXV3Spec`
//! 24. `damage-opponent-v1` (oracle `273ad15c...`) -> `DamageOpponentV1Spec`
//! 25. `damage-fivefold-x-each-of-up-to-x-targets-v1` (oracle `273f5483...`) -> `DamageFivefoldXEachOfUpToXTargetsV1Spec`
//! 26. `opposing-mill-double-v1` (oracle `274b999f...`) -> `OpposingMillDoubleV1Spec`
//! 27. `fixed-typed-effect-upkeep-target-hand-life-v1` (oracle `27521e70...`) -> `FixedTypedEffectUpkeepTargetHandLifeV1Spec`
//! 28. `gift-card-destruction-target-replacement-v1` (oracle `27905301...`) -> `GiftCardDestructionTargetReplacementV1Spec`
//! 29. `gift-card-committed-return-copy-v1` (oracle `27a91ebd...`) -> `GiftCardCommittedReturnCopyV1Spec`
//! 30. `terminal-spell-self-exile-v1+random-own-graveyard-return-v1` (oracle `27bc0219...`) -> `TerminalSpellSelfExileV1RandomOwnGraveyardReturnSpec`
//! 31. `fixed-reflexive-payment-db37b00fb68923fe-v1` (oracle `27c2b8ce...`) -> `FixedReflexivePaymentDb37b00fb68923feV1Spec`
//! 32. `counter-target-red-instant-or-sorcery-spell-v2` (oracle `27d80a75...`) -> `CounterTargetRedInstantOrSorcerySpellV2Spec`
//! 33. `targeted-whole-hand-discard-unless-life-v1` (oracle `27da0af7...`) -> `TargetedWholeHandDiscardUnlessLifeV1Spec`
//! 34. `p2-b3-15-gilraen-blink-v1` (oracle `27e83bae...`) -> `P2B315GilraenBlinkV1Spec`
//! 35. `p2-b6-57-banishing-slash-v1` (oracle `2800830c...`) -> `P2B657BanishingSlashV1Spec`
//! 36. `source-entry-or-attack-slime-counter-v1` (oracle `2802fc92...`) -> `SourceEntryOrAttackSlimeCounterV1Spec`
//! 37. `intrinsic-defending-player-rad-unblockable-v1` (oracle `2808d652...`) -> `IntrinsicDefendingPlayerRadUnblockableV1Spec`
//! 38. `fixed-spree-modal-22fb27f8deb8f4dc-v1` (oracle `282dfeaa...`) -> `FixedSpreeModal22fb27f8deb8f4dcV1Spec`
//! 39. `hideaway-linked-legendary-creatures-play-v1` (oracle `283f743f...`) -> `HideawayLinkedLegendaryCreaturesPlayV1Spec`
//! 40. `source-death-power-rad-v1` (oracle `284db94d...`) -> `SourceDeathPowerRadV1Spec`
//! 41. `fixed-choose-one-modal-8599705da8b89957-v1` (oracle `285fecb7...`) -> `FixedChooseOneModal8599705da8b89957V1Spec`
//! 42. `p2-b6-35-elrond-scry-counters-v1` (oracle `28aefa3a...`) -> `P2B635ElrondScryCountersV1Spec`
//! 43. `paid-top-exile-source-counters-v1` (oracle `28b1ed69...`) -> `PaidTopExileSourceCountersV1Spec`
//! 44. `fixed-choose-one-modal-2c793210b0e9985a-v1` (oracle `28f0765a...`) -> `FixedChooseOneModal2c793210b0e9985aV1Spec`
//! 45. `fixed-owner-zone-move-2b2fde0a09b12079-v1` (oracle `2903bd66...`) -> `FixedOwnerZoneMove2b2fde0a09b12079V1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub/placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_10;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "target-player-current-life-mill-v1" => super::w8_bulk_sing_10::parse_target_player_current_life_mill_v1_spec(ctx.schema_version, node)
//!      - "p2-b5-58-sahagin-v1" => super::w8_bulk_sing_10::parse_p2_b5_58_sahagin_v1_spec(ctx.schema_version, node)
//!      - "controller-stat-vs-blocker-stat-v1" => super::w8_bulk_sing_10::parse_controller_stat_vs_blocker_stat_v1_spec(ctx.schema_version, node)
//!      - "cast-library-top-keyword-query-v1" => super::w8_bulk_sing_10::parse_cast_library_top_keyword_query_v1_spec(ctx.schema_version, node)
//!      - "damage-death-exile-closed-effect-program-v1" => super::w8_bulk_sing_10::parse_damage_death_exile_closed_effect_program_v1_spec(ctx.schema_version, node)
//!      - "fixed-optional-effect-298bea79415ad410-v1" => super::w8_bulk_sing_10::parse_fixed_optional_effect_298bea79415ad410_v1_spec(ctx.schema_version, node)
//!      - "set-life-total-lowest-v1" => super::w8_bulk_sing_10::parse_set_life_total_lowest_v1_spec(ctx.schema_version, node)
//!      - "p2-b7-03-consuming-tide-v1" => super::w8_bulk_sing_10::parse_p2_b7_03_consuming_tide_v1_spec(ctx.schema_version, node)
//!      - "exile-target-creature-v2-fixed-up-to-2-target-set-v1" => super::w8_bulk_sing_10::parse_exile_target_creature_v2_fixed_up_to_2_target_set_v1_spec(ctx.schema_version, node)
//!      - "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player" => super::w8_bulk_sing_10::parse_destroy_target_artifact_or_enchantment_opponent_v2_f_spec(ctx.schema_version, node)
//!      - "fixed-reflexive-payment-5dd7c16b0ddda828-v1" => super::w8_bulk_sing_10::parse_fixed_reflexive_payment_5dd7c16b0ddda828_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2" => super::w8_bulk_sing_10::parse_spell_additional_cost_fixed_alternative_fixed_sacrif_spec(ctx.schema_version, node)
//!      - "conditional-stack-cascade-v1" => super::w8_bulk_sing_10::parse_conditional_stack_cascade_v1_spec(ctx.schema_version, node)
//!      - "exiled-power-fractals-v1" => super::w8_bulk_sing_10::parse_exiled_power_fractals_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1" => super::w8_bulk_sing_10::parse_spell_additional_cost_fixed_sacrifice_creature_v1_pa_spec(ctx.schema_version, node)
//!      - "apnap-chosen-creature-type-return-v1" => super::w8_bulk_sing_10::parse_apnap_chosen_creature_type_return_v1_spec(ctx.schema_version, node)
//!      - "source-all-nonbasic-land-types-v1" => super::w8_bulk_sing_10::parse_source_all_nonbasic_land_types_v1_spec(ctx.schema_version, node)
//!      - "attacking-source-controller-cast-copy-v1" => super::w8_bulk_sing_10::parse_attacking_source_controller_cast_copy_v1_spec(ctx.schema_version, node)
//!      - "own-graveyard-greatest-power-return-v2" => super::w8_bulk_sing_10::parse_own_graveyard_greatest_power_return_v2_spec(ctx.schema_version, node)
//!      - "end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1" => super::w8_bulk_sing_10::parse_end_step_optional_sacrifice_reveal_lesser_nonlegenda_spec(ctx.schema_version, node)
//!      - "mishra-attack-drain-and-meld-v1" => super::w8_bulk_sing_10::parse_mishra_attack_drain_and_meld_v1_spec(ctx.schema_version, node)
//!      - "fixed-kicked-spell-condition-v1" => super::w8_bulk_sing_10::parse_fixed_kicked_spell_condition_v1_spec(ctx.schema_version, node)
//!      - "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1" => super::w8_bulk_sing_10::parse_spell_additional_cost_sacrifice_creature_announced_x_spec(ctx.schema_version, node)
//!      - "damage-opponent-v1" => super::w8_bulk_sing_10::parse_damage_opponent_v1_spec(ctx.schema_version, node)
//!      - "damage-fivefold-x-each-of-up-to-x-targets-v1" => super::w8_bulk_sing_10::parse_damage_fivefold_x_each_of_up_to_x_targets_v1_spec(ctx.schema_version, node)
//!      - "opposing-mill-double-v1" => super::w8_bulk_sing_10::parse_opposing_mill_double_v1_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-upkeep-target-hand-life-v1" => super::w8_bulk_sing_10::parse_fixed_typed_effect_upkeep_target_hand_life_v1_spec(ctx.schema_version, node)
//!      - "gift-card-destruction-target-replacement-v1" => super::w8_bulk_sing_10::parse_gift_card_destruction_target_replacement_v1_spec(ctx.schema_version, node)
//!      - "gift-card-committed-return-copy-v1" => super::w8_bulk_sing_10::parse_gift_card_committed_return_copy_v1_spec(ctx.schema_version, node)
//!      - "terminal-spell-self-exile-v1+random-own-graveyard-return-v1" => super::w8_bulk_sing_10::parse_terminal_spell_self_exile_v1_random_own_graveyard_re_spec(ctx.schema_version, node)
//!      - "fixed-reflexive-payment-db37b00fb68923fe-v1" => super::w8_bulk_sing_10::parse_fixed_reflexive_payment_db37b00fb68923fe_v1_spec(ctx.schema_version, node)
//!      - "counter-target-red-instant-or-sorcery-spell-v2" => super::w8_bulk_sing_10::parse_counter_target_red_instant_or_sorcery_spell_v2_spec(ctx.schema_version, node)
//!      - "targeted-whole-hand-discard-unless-life-v1" => super::w8_bulk_sing_10::parse_targeted_whole_hand_discard_unless_life_v1_spec(ctx.schema_version, node)
//!      - "p2-b3-15-gilraen-blink-v1" => super::w8_bulk_sing_10::parse_p2_b3_15_gilraen_blink_v1_spec(ctx.schema_version, node)
//!      - "p2-b6-57-banishing-slash-v1" => super::w8_bulk_sing_10::parse_p2_b6_57_banishing_slash_v1_spec(ctx.schema_version, node)
//!      - "source-entry-or-attack-slime-counter-v1" => super::w8_bulk_sing_10::parse_source_entry_or_attack_slime_counter_v1_spec(ctx.schema_version, node)
//!      - "intrinsic-defending-player-rad-unblockable-v1" => super::w8_bulk_sing_10::parse_intrinsic_defending_player_rad_unblockable_v1_spec(ctx.schema_version, node)
//!      - "fixed-spree-modal-22fb27f8deb8f4dc-v1" => super::w8_bulk_sing_10::parse_fixed_spree_modal_22fb27f8deb8f4dc_v1_spec(ctx.schema_version, node)
//!      - "hideaway-linked-legendary-creatures-play-v1" => super::w8_bulk_sing_10::parse_hideaway_linked_legendary_creatures_play_v1_spec(ctx.schema_version, node)
//!      - "source-death-power-rad-v1" => super::w8_bulk_sing_10::parse_source_death_power_rad_v1_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-8599705da8b89957-v1" => super::w8_bulk_sing_10::parse_fixed_choose_one_modal_8599705da8b89957_v1_spec(ctx.schema_version, node)
//!      - "p2-b6-35-elrond-scry-counters-v1" => super::w8_bulk_sing_10::parse_p2_b6_35_elrond_scry_counters_v1_spec(ctx.schema_version, node)
//!      - "paid-top-exile-source-counters-v1" => super::w8_bulk_sing_10::parse_paid_top_exile_source_counters_v1_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-2c793210b0e9985a-v1" => super::w8_bulk_sing_10::parse_fixed_choose_one_modal_2c793210b0e9985a_v1_spec(ctx.schema_version, node)
//!      - "fixed-owner-zone-move-2b2fde0a09b12079-v1" => super::w8_bulk_sing_10::parse_fixed_owner_zone_move_2b2fde0a09b12079_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_10_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_10_SCHEMA_VERSION}, got {schema_version}"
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

// [01] target-player-current-life-mill-v1 (kind: template_id, template: target-player-current-life-mill-v1)
const KEYS_01: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetPlayerCurrentLifeMillV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_target_player_current_life_mill_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<TargetPlayerCurrentLifeMillV1Spec> {
    parse_strict_node::<TargetPlayerCurrentLifeMillV1Spec>(schema_version, value, "target-player-current-life-mill-v1", KEYS_01)
}

// [02] p2-b5-58-sahagin-v1 (kind: template_id, template: p2-b5-58-sahagin-v1)
const KEYS_02: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B558SahaginV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b5_58_sahagin_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B558SahaginV1Spec> {
    parse_strict_node::<P2B558SahaginV1Spec>(schema_version, value, "p2-b5-58-sahagin-v1", KEYS_02)
}

// [03] controller-stat-vs-blocker-stat-v1 (kind: template_id, template: controller-stat-vs-blocker-stat-v1)
const KEYS_03: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerStatVsBlockerStatV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_controller_stat_vs_blocker_stat_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ControllerStatVsBlockerStatV1Spec> {
    parse_strict_node::<ControllerStatVsBlockerStatV1Spec>(schema_version, value, "controller-stat-vs-blocker-stat-v1", KEYS_03)
}

// [04] cast-library-top-keyword-query-v1 (kind: template_id, template: cast-library-top-keyword-query-v1)
const KEYS_04: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastLibraryTopKeywordQueryV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_cast_library_top_keyword_query_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CastLibraryTopKeywordQueryV1Spec> {
    parse_strict_node::<CastLibraryTopKeywordQueryV1Spec>(schema_version, value, "cast-library-top-keyword-query-v1", KEYS_04)
}

// [05] damage-death-exile-closed-effect-program-v1 (kind: template_id, template: damage-death-exile-closed-effect-program-v1)
const KEYS_05: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageDeathExileClosedEffectProgramV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_death_exile_closed_effect_program_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageDeathExileClosedEffectProgramV1Spec> {
    parse_strict_node::<DamageDeathExileClosedEffectProgramV1Spec>(schema_version, value, "damage-death-exile-closed-effect-program-v1", KEYS_05)
}

// [06] fixed-optional-effect-298bea79415ad410-v1 (kind: template_id, template: fixed-optional-effect-298bea79415ad410-v1)
const KEYS_06: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedOptionalEffect298bea79415ad410V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_optional_effect_298bea79415ad410_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedOptionalEffect298bea79415ad410V1Spec> {
    parse_strict_node::<FixedOptionalEffect298bea79415ad410V1Spec>(schema_version, value, "fixed-optional-effect-298bea79415ad410-v1", KEYS_06)
}

// [07] set-life-total-lowest-v1 (kind: template_id, template: set-life-total-lowest-v1)
const KEYS_07: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalLowestV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_set_life_total_lowest_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SetLifeTotalLowestV1Spec> {
    parse_strict_node::<SetLifeTotalLowestV1Spec>(schema_version, value, "set-life-total-lowest-v1", KEYS_07)
}

// [08] p2-b7-03-consuming-tide-v1 (kind: template_id, template: p2-b7-03-consuming-tide-v1)
const KEYS_08: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B703ConsumingTideV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b7_03_consuming_tide_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B703ConsumingTideV1Spec> {
    parse_strict_node::<P2B703ConsumingTideV1Spec>(schema_version, value, "p2-b7-03-consuming-tide-v1", KEYS_08)
}

// [09] exile-target-creature-v2-fixed-up-to-2-target-set-v1 (kind: template_id, template: exile-target-creature-v2-fixed-up-to-2-target-set-v1)
const KEYS_09: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTargetCreatureV2FixedUpTo2TargetSetV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_exile_target_creature_v2_fixed_up_to_2_target_set_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileTargetCreatureV2FixedUpTo2TargetSetV1Spec> {
    parse_strict_node::<ExileTargetCreatureV2FixedUpTo2TargetSetV1Spec>(schema_version, value, "exile-target-creature-v2-fixed-up-to-2-target-set-v1", KEYS_09)
}

// [10] destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player (kind: template_id, template: destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player)
const KEYS_10: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetArtifactOrEnchantmentOpponentV2FixeSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_destroy_target_artifact_or_enchantment_opponent_v2_f_spec(schema_version: u16, value: &Value) -> LoweringResult<DestroyTargetArtifactOrEnchantmentOpponentV2FixeSpec> {
    parse_strict_node::<DestroyTargetArtifactOrEnchantmentOpponentV2FixeSpec>(schema_version, value, "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player", KEYS_10)
}

// [11] fixed-reflexive-payment-5dd7c16b0ddda828-v1 (kind: template_id, template: fixed-reflexive-payment-5dd7c16b0ddda828-v1)
const KEYS_11: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedReflexivePayment5dd7c16b0ddda828V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_reflexive_payment_5dd7c16b0ddda828_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedReflexivePayment5dd7c16b0ddda828V1Spec> {
    parse_strict_node::<FixedReflexivePayment5dd7c16b0ddda828V1Spec>(schema_version, value, "fixed-reflexive-payment-5dd7c16b0ddda828-v1", KEYS_11)
}

// [12] spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2 (kind: template_id, template: spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2)
const KEYS_12: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedAlternativeFixedSacrificSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_alternative_fixed_sacrif_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedAlternativeFixedSacrificSpec> {
    parse_strict_node::<SpellAdditionalCostFixedAlternativeFixedSacrificSpec>(schema_version, value, "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2", KEYS_12)
}

// [13] conditional-stack-cascade-v1 (kind: template_id, template: conditional-stack-cascade-v1)
const KEYS_13: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalStackCascadeV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_conditional_stack_cascade_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ConditionalStackCascadeV1Spec> {
    parse_strict_node::<ConditionalStackCascadeV1Spec>(schema_version, value, "conditional-stack-cascade-v1", KEYS_13)
}

// [14] exiled-power-fractals-v1 (kind: template_id, template: exiled-power-fractals-v1)
const KEYS_14: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExiledPowerFractalsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_exiled_power_fractals_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ExiledPowerFractalsV1Spec> {
    parse_strict_node::<ExiledPowerFractalsV1Spec>(schema_version, value, "exiled-power-fractals-v1", KEYS_14)
}

// [15] spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1 (kind: template_id, template: spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1)
const KEYS_15: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedSacrificeCreatureV1PaidSSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_fixed_sacrifice_creature_v1_pa_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostFixedSacrificeCreatureV1PaidSSpec> {
    parse_strict_node::<SpellAdditionalCostFixedSacrificeCreatureV1PaidSSpec>(schema_version, value, "spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1", KEYS_15)
}

// [16] apnap-chosen-creature-type-return-v1 (kind: template_id, template: apnap-chosen-creature-type-return-v1)
const KEYS_16: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapChosenCreatureTypeReturnV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_apnap_chosen_creature_type_return_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ApnapChosenCreatureTypeReturnV1Spec> {
    parse_strict_node::<ApnapChosenCreatureTypeReturnV1Spec>(schema_version, value, "apnap-chosen-creature-type-return-v1", KEYS_16)
}

// [17] source-all-nonbasic-land-types-v1 (kind: template_id, template: source-all-nonbasic-land-types-v1)
const KEYS_17: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAllNonbasicLandTypesV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_source_all_nonbasic_land_types_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SourceAllNonbasicLandTypesV1Spec> {
    parse_strict_node::<SourceAllNonbasicLandTypesV1Spec>(schema_version, value, "source-all-nonbasic-land-types-v1", KEYS_17)
}

// [18] attacking-source-controller-cast-copy-v1 (kind: template_id, template: attacking-source-controller-cast-copy-v1)
const KEYS_18: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackingSourceControllerCastCopyV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_attacking_source_controller_cast_copy_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AttackingSourceControllerCastCopyV1Spec> {
    parse_strict_node::<AttackingSourceControllerCastCopyV1Spec>(schema_version, value, "attacking-source-controller-cast-copy-v1", KEYS_18)
}

// [19] own-graveyard-greatest-power-return-v2 (kind: template_id, template: own-graveyard-greatest-power-return-v2)
const KEYS_19: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OwnGraveyardGreatestPowerReturnV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_own_graveyard_greatest_power_return_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<OwnGraveyardGreatestPowerReturnV2Spec> {
    parse_strict_node::<OwnGraveyardGreatestPowerReturnV2Spec>(schema_version, value, "own-graveyard-greatest-power-return-v2", KEYS_19)
}

// [20] end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1 (kind: template_id, template: end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1)
const KEYS_20: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EndStepOptionalSacrificeRevealLesserNonlegendarySpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_end_step_optional_sacrifice_reveal_lesser_nonlegenda_spec(schema_version: u16, value: &Value) -> LoweringResult<EndStepOptionalSacrificeRevealLesserNonlegendarySpec> {
    parse_strict_node::<EndStepOptionalSacrificeRevealLesserNonlegendarySpec>(schema_version, value, "end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1", KEYS_20)
}

// [21] mishra-attack-drain-and-meld-v1 (kind: template_id, template: mishra-attack-drain-and-meld-v1)
const KEYS_21: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MishraAttackDrainAndMeldV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_mishra_attack_drain_and_meld_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<MishraAttackDrainAndMeldV1Spec> {
    parse_strict_node::<MishraAttackDrainAndMeldV1Spec>(schema_version, value, "mishra-attack-drain-and-meld-v1", KEYS_21)
}

// [22] fixed-kicked-spell-condition-v1 (kind: template_id, template: fixed-kicked-spell-condition-v1)
const KEYS_22: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedKickedSpellConditionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_kicked_spell_condition_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedKickedSpellConditionV1Spec> {
    parse_strict_node::<FixedKickedSpellConditionV1Spec>(schema_version, value, "fixed-kicked-spell-condition-v1", KEYS_22)
}

// [23] spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1 (kind: template_id, template: spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1)
const KEYS_23: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostSacrificeCreatureAnnouncedXV3Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_spell_additional_cost_sacrifice_creature_announced_x_spec(schema_version: u16, value: &Value) -> LoweringResult<SpellAdditionalCostSacrificeCreatureAnnouncedXV3Spec> {
    parse_strict_node::<SpellAdditionalCostSacrificeCreatureAnnouncedXV3Spec>(schema_version, value, "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1", KEYS_23)
}

// [24] damage-opponent-v1 (kind: template_id, template: damage-opponent-v1)
const KEYS_24: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageOpponentV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_opponent_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageOpponentV1Spec> {
    parse_strict_node::<DamageOpponentV1Spec>(schema_version, value, "damage-opponent-v1", KEYS_24)
}

// [25] damage-fivefold-x-each-of-up-to-x-targets-v1 (kind: template_id, template: damage-fivefold-x-each-of-up-to-x-targets-v1)
const KEYS_25: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageFivefoldXEachOfUpToXTargetsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_damage_fivefold_x_each_of_up_to_x_targets_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageFivefoldXEachOfUpToXTargetsV1Spec> {
    parse_strict_node::<DamageFivefoldXEachOfUpToXTargetsV1Spec>(schema_version, value, "damage-fivefold-x-each-of-up-to-x-targets-v1", KEYS_25)
}

// [26] opposing-mill-double-v1 (kind: template_id, template: opposing-mill-double-v1)
const KEYS_26: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpposingMillDoubleV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_opposing_mill_double_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<OpposingMillDoubleV1Spec> {
    parse_strict_node::<OpposingMillDoubleV1Spec>(schema_version, value, "opposing-mill-double-v1", KEYS_26)
}

// [27] fixed-typed-effect-upkeep-target-hand-life-v1 (kind: template_id, template: fixed-typed-effect-upkeep-target-hand-life-v1)
const KEYS_27: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectUpkeepTargetHandLifeV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_typed_effect_upkeep_target_hand_life_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedTypedEffectUpkeepTargetHandLifeV1Spec> {
    parse_strict_node::<FixedTypedEffectUpkeepTargetHandLifeV1Spec>(schema_version, value, "fixed-typed-effect-upkeep-target-hand-life-v1", KEYS_27)
}

// [28] gift-card-destruction-target-replacement-v1 (kind: template_id, template: gift-card-destruction-target-replacement-v1)
const KEYS_28: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiftCardDestructionTargetReplacementV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_gift_card_destruction_target_replacement_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<GiftCardDestructionTargetReplacementV1Spec> {
    parse_strict_node::<GiftCardDestructionTargetReplacementV1Spec>(schema_version, value, "gift-card-destruction-target-replacement-v1", KEYS_28)
}

// [29] gift-card-committed-return-copy-v1 (kind: template_id, template: gift-card-committed-return-copy-v1)
const KEYS_29: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiftCardCommittedReturnCopyV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_gift_card_committed_return_copy_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<GiftCardCommittedReturnCopyV1Spec> {
    parse_strict_node::<GiftCardCommittedReturnCopyV1Spec>(schema_version, value, "gift-card-committed-return-copy-v1", KEYS_29)
}

// [30] terminal-spell-self-exile-v1+random-own-graveyard-return-v1 (kind: template_id, template: terminal-spell-self-exile-v1+random-own-graveyard-return-v1)
const KEYS_30: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TerminalSpellSelfExileV1RandomOwnGraveyardReturnSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_terminal_spell_self_exile_v1_random_own_graveyard_re_spec(schema_version: u16, value: &Value) -> LoweringResult<TerminalSpellSelfExileV1RandomOwnGraveyardReturnSpec> {
    parse_strict_node::<TerminalSpellSelfExileV1RandomOwnGraveyardReturnSpec>(schema_version, value, "terminal-spell-self-exile-v1+random-own-graveyard-return-v1", KEYS_30)
}

// [31] fixed-reflexive-payment-db37b00fb68923fe-v1 (kind: template_id, template: fixed-reflexive-payment-db37b00fb68923fe-v1)
const KEYS_31: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedReflexivePaymentDb37b00fb68923feV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_reflexive_payment_db37b00fb68923fe_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedReflexivePaymentDb37b00fb68923feV1Spec> {
    parse_strict_node::<FixedReflexivePaymentDb37b00fb68923feV1Spec>(schema_version, value, "fixed-reflexive-payment-db37b00fb68923fe-v1", KEYS_31)
}

// [32] counter-target-red-instant-or-sorcery-spell-v2 (kind: template_id, template: counter-target-red-instant-or-sorcery-spell-v2)
const KEYS_32: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetRedInstantOrSorcerySpellV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_counter_target_red_instant_or_sorcery_spell_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<CounterTargetRedInstantOrSorcerySpellV2Spec> {
    parse_strict_node::<CounterTargetRedInstantOrSorcerySpellV2Spec>(schema_version, value, "counter-target-red-instant-or-sorcery-spell-v2", KEYS_32)
}

// [33] targeted-whole-hand-discard-unless-life-v1 (kind: template_id, template: targeted-whole-hand-discard-unless-life-v1)
const KEYS_33: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedWholeHandDiscardUnlessLifeV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_targeted_whole_hand_discard_unless_life_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<TargetedWholeHandDiscardUnlessLifeV1Spec> {
    parse_strict_node::<TargetedWholeHandDiscardUnlessLifeV1Spec>(schema_version, value, "targeted-whole-hand-discard-unless-life-v1", KEYS_33)
}

// [34] p2-b3-15-gilraen-blink-v1 (kind: template_id, template: p2-b3-15-gilraen-blink-v1)
const KEYS_34: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B315GilraenBlinkV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b3_15_gilraen_blink_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B315GilraenBlinkV1Spec> {
    parse_strict_node::<P2B315GilraenBlinkV1Spec>(schema_version, value, "p2-b3-15-gilraen-blink-v1", KEYS_34)
}

// [35] p2-b6-57-banishing-slash-v1 (kind: template_id, template: p2-b6-57-banishing-slash-v1)
const KEYS_35: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B657BanishingSlashV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b6_57_banishing_slash_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B657BanishingSlashV1Spec> {
    parse_strict_node::<P2B657BanishingSlashV1Spec>(schema_version, value, "p2-b6-57-banishing-slash-v1", KEYS_35)
}

// [36] source-entry-or-attack-slime-counter-v1 (kind: template_id, template: source-entry-or-attack-slime-counter-v1)
const KEYS_36: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEntryOrAttackSlimeCounterV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_source_entry_or_attack_slime_counter_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SourceEntryOrAttackSlimeCounterV1Spec> {
    parse_strict_node::<SourceEntryOrAttackSlimeCounterV1Spec>(schema_version, value, "source-entry-or-attack-slime-counter-v1", KEYS_36)
}

// [37] intrinsic-defending-player-rad-unblockable-v1 (kind: template_id, template: intrinsic-defending-player-rad-unblockable-v1)
const KEYS_37: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicDefendingPlayerRadUnblockableV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_intrinsic_defending_player_rad_unblockable_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<IntrinsicDefendingPlayerRadUnblockableV1Spec> {
    parse_strict_node::<IntrinsicDefendingPlayerRadUnblockableV1Spec>(schema_version, value, "intrinsic-defending-player-rad-unblockable-v1", KEYS_37)
}

// [38] fixed-spree-modal-22fb27f8deb8f4dc-v1 (kind: template_id, template: fixed-spree-modal-22fb27f8deb8f4dc-v1)
const KEYS_38: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSpreeModal22fb27f8deb8f4dcV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_spree_modal_22fb27f8deb8f4dc_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedSpreeModal22fb27f8deb8f4dcV1Spec> {
    parse_strict_node::<FixedSpreeModal22fb27f8deb8f4dcV1Spec>(schema_version, value, "fixed-spree-modal-22fb27f8deb8f4dc-v1", KEYS_38)
}

// [39] hideaway-linked-legendary-creatures-play-v1 (kind: template_id, template: hideaway-linked-legendary-creatures-play-v1)
const KEYS_39: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HideawayLinkedLegendaryCreaturesPlayV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_hideaway_linked_legendary_creatures_play_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<HideawayLinkedLegendaryCreaturesPlayV1Spec> {
    parse_strict_node::<HideawayLinkedLegendaryCreaturesPlayV1Spec>(schema_version, value, "hideaway-linked-legendary-creatures-play-v1", KEYS_39)
}

// [40] source-death-power-rad-v1 (kind: template_id, template: source-death-power-rad-v1)
const KEYS_40: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceDeathPowerRadV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_source_death_power_rad_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<SourceDeathPowerRadV1Spec> {
    parse_strict_node::<SourceDeathPowerRadV1Spec>(schema_version, value, "source-death-power-rad-v1", KEYS_40)
}

// [41] fixed-choose-one-modal-8599705da8b89957-v1 (kind: template_id, template: fixed-choose-one-modal-8599705da8b89957-v1)
const KEYS_41: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal8599705da8b89957V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_8599705da8b89957_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModal8599705da8b89957V1Spec> {
    parse_strict_node::<FixedChooseOneModal8599705da8b89957V1Spec>(schema_version, value, "fixed-choose-one-modal-8599705da8b89957-v1", KEYS_41)
}

// [42] p2-b6-35-elrond-scry-counters-v1 (kind: template_id, template: p2-b6-35-elrond-scry-counters-v1)
const KEYS_42: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B635ElrondScryCountersV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_p2_b6_35_elrond_scry_counters_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<P2B635ElrondScryCountersV1Spec> {
    parse_strict_node::<P2B635ElrondScryCountersV1Spec>(schema_version, value, "p2-b6-35-elrond-scry-counters-v1", KEYS_42)
}

// [43] paid-top-exile-source-counters-v1 (kind: template_id, template: paid-top-exile-source-counters-v1)
const KEYS_43: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaidTopExileSourceCountersV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_paid_top_exile_source_counters_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PaidTopExileSourceCountersV1Spec> {
    parse_strict_node::<PaidTopExileSourceCountersV1Spec>(schema_version, value, "paid-top-exile-source-counters-v1", KEYS_43)
}

// [44] fixed-choose-one-modal-2c793210b0e9985a-v1 (kind: template_id, template: fixed-choose-one-modal-2c793210b0e9985a-v1)
const KEYS_44: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal2c793210b0e9985aV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_choose_one_modal_2c793210b0e9985a_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedChooseOneModal2c793210b0e9985aV1Spec> {
    parse_strict_node::<FixedChooseOneModal2c793210b0e9985aV1Spec>(schema_version, value, "fixed-choose-one-modal-2c793210b0e9985a-v1", KEYS_44)
}

// [45] fixed-owner-zone-move-2b2fde0a09b12079-v1 (kind: template_id, template: fixed-owner-zone-move-2b2fde0a09b12079-v1)
const KEYS_45: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedOwnerZoneMove2b2fde0a09b12079V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_fixed_owner_zone_move_2b2fde0a09b12079_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<FixedOwnerZoneMove2b2fde0a09b12079V1Spec> {
    parse_strict_node::<FixedOwnerZoneMove2b2fde0a09b12079V1Spec>(schema_version, value, "fixed-owner-zone-move-2b2fde0a09b12079-v1", KEYS_45)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 specs + negative gates)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "target-player-current-life-mill-v1", "schema_version": 6, "template_id": "target-player-current-life-mill-v1"});
        let parsed = parse_target_player_current_life_mill_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "p2-b5-58-sahagin-v1", "schema_version": 6, "template_id": "p2-b5-58-sahagin-v1"});
        let parsed = parse_p2_b5_58_sahagin_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "combat.declaration", "face_id": "front", "handler_id": "controller-stat-vs-blocker-stat-v1", "schema_version": 6, "template_id": "controller-stat-vs-blocker-stat-v1"});
        let parsed = parse_controller_stat_vs_blocker_stat_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n4", "active_zone": "battlefield", "event": "action.permission", "face_id": "front", "handler_id": "cast-library-top-keyword-query-v1", "schema_version": 6, "template_id": "cast-library-top-keyword-query-v1"});
        let parsed = parse_cast_library_top_keyword_query_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "damage-death-exile-closed-effect-program-v1", "schema_version": 6, "template_id": "damage-death-exile-closed-effect-program-v1"});
        let parsed = parse_damage_death_exile_closed_effect_program_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "fixed-optional-effect-298bea79415ad410-v1", "schema_version": 6, "template_id": "fixed-optional-effect-298bea79415ad410-v1"});
        let parsed = parse_fixed_optional_effect_298bea79415ad410_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "set-life-total-lowest-v1", "schema_version": 6, "template_id": "set-life-total-lowest-v1"});
        let parsed = parse_set_life_total_lowest_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b7-03-consuming-tide-v1", "schema_version": 6, "template_id": "p2-b7-03-consuming-tide-v1"});
        let parsed = parse_p2_b7_03_consuming_tide_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "creature.dies.self", "face_id": "front", "handler_id": "exile-target-creature-v2-fixed-up-to-2-target-set-v1", "schema_version": 6, "template_id": "exile-target-creature-v2-fixed-up-to-2-target-set-v1"});
        let parsed = parse_exile_target_creature_v2_fixed_up_to_2_target_set_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player", "schema_version": 6, "template_id": "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player"});
        let parsed = parse_destroy_target_artifact_or_enchantment_opponent_v2_f_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "fixed-reflexive-payment-5dd7c16b0ddda828-v1", "schema_version": 6, "template_id": "fixed-reflexive-payment-5dd7c16b0ddda828-v1"});
        let parsed = parse_fixed_reflexive_payment_5dd7c16b0ddda828_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2", "schema_version": 6, "template_id": "spell-additional-cost-fixed-alternative-fixed-sacrifice-types-all-creature-or-fixed-mana-generic-3-b-1-v1+destroy-target-creature-or-planeswalker-v2"});
        let parsed = parse_spell_additional_cost_fixed_alternative_fixed_sacrif_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n2", "active_zone": "stack", "event": "spell.stack.conditional-cascade", "face_id": "front", "handler_id": "conditional-stack-cascade-v1", "schema_version": 6, "template_id": "conditional-stack-cascade-v1"});
        let parsed = parse_conditional_stack_cascade_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "exiled-power-fractals-v1", "schema_version": 6, "template_id": "exiled-power-fractals-v1"});
        let parsed = parse_exiled_power_fractals_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1", "schema_version": 6, "template_id": "spell-additional-cost-fixed-sacrifice-creature-v1+paid-sacrifice-fixed-effect-clause-sequence-v1"});
        let parsed = parse_spell_additional_cost_fixed_sacrifice_creature_v1_pa_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "apnap-chosen-creature-type-return-v1", "schema_version": 6, "template_id": "apnap-chosen-creature-type-return-v1"});
        let parsed = parse_apnap_chosen_creature_type_return_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n1", "active_zone": "all", "event": "continuous", "face_id": "front", "handler_id": "source-all-nonbasic-land-types-v1", "schema_version": 6, "template_id": "source-all-nonbasic-land-types-v1"});
        let parsed = parse_source_all_nonbasic_land_types_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "attacking-source-controller-cast-copy-v1", "schema_version": 6, "template_id": "attacking-source-controller-cast-copy-v1"});
        let parsed = parse_attacking_source_controller_cast_copy_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "own-graveyard-greatest-power-return-v2", "schema_version": 6, "template_id": "own-graveyard-greatest-power-return-v2"});
        let parsed = parse_own_graveyard_greatest_power_return_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "step.begin", "face_id": "front", "handler_id": "end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1", "schema_version": 6, "template_id": "end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1"});
        let parsed = parse_end_step_optional_sacrifice_reveal_lesser_nonlegenda_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "creature.attacks", "face_id": "front", "handler_id": "mishra-attack-drain-and-meld-v1", "schema_version": 6, "template_id": "mishra-attack-drain-and-meld-v1"});
        let parsed = parse_mishra_attack_drain_and_meld_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-kicked-spell-condition-v1", "schema_version": 6, "template_id": "fixed-kicked-spell-condition-v1"});
        let parsed = parse_fixed_kicked_spell_condition_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1", "schema_version": 6, "template_id": "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-creature-v2-mana-x-target-set-v1"});
        let parsed = parse_spell_additional_cost_sacrifice_creature_announced_x_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n3", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "damage-opponent-v1", "schema_version": 6, "template_id": "damage-opponent-v1"});
        let parsed = parse_damage_opponent_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "damage-fivefold-x-each-of-up-to-x-targets-v1", "schema_version": 6, "template_id": "damage-fivefold-x-each-of-up-to-x-targets-v1"});
        let parsed = parse_damage_fivefold_x_each_of_up_to_x_targets_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "mill.amount", "face_id": "front", "handler_id": "opposing-mill-double-v1", "schema_version": 6, "template_id": "opposing-mill-double-v1"});
        let parsed = parse_opposing_mill_double_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "step.begin", "face_id": "front", "handler_id": "fixed-typed-effect-upkeep-target-hand-life-v1", "schema_version": 6, "template_id": "fixed-typed-effect-upkeep-target-hand-life-v1"});
        let parsed = parse_fixed_typed_effect_upkeep_target_hand_life_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "gift-card-destruction-target-replacement-v1", "schema_version": 6, "template_id": "gift-card-destruction-target-replacement-v1"});
        let parsed = parse_gift_card_destruction_target_replacement_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "gift-card-committed-return-copy-v1", "schema_version": 6, "template_id": "gift-card-committed-return-copy-v1"});
        let parsed = parse_gift_card_committed_return_copy_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "terminal-spell-self-exile-v1+random-own-graveyard-return-v1", "schema_version": 6, "template_id": "terminal-spell-self-exile-v1+random-own-graveyard-return-v1"});
        let parsed = parse_terminal_spell_self_exile_v1_random_own_graveyard_re_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "fixed-reflexive-payment-db37b00fb68923fe-v1", "schema_version": 6, "template_id": "fixed-reflexive-payment-db37b00fb68923fe-v1"});
        let parsed = parse_fixed_reflexive_payment_db37b00fb68923fe_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab2", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "counter-target-red-instant-or-sorcery-spell-v2", "schema_version": 6, "template_id": "counter-target-red-instant-or-sorcery-spell-v2"});
        let parsed = parse_counter_target_red_instant_or_sorcery_spell_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "targeted-whole-hand-discard-unless-life-v1", "schema_version": 6, "template_id": "targeted-whole-hand-discard-unless-life-v1"});
        let parsed = parse_targeted_whole_hand_discard_unless_life_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab1", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "p2-b3-15-gilraen-blink-v1", "schema_version": 6, "template_id": "p2-b3-15-gilraen-blink-v1"});
        let parsed = parse_p2_b3_15_gilraen_blink_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b6-57-banishing-slash-v1", "schema_version": 6, "template_id": "p2-b6-57-banishing-slash-v1"});
        let parsed = parse_p2_b6_57_banishing_slash_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter", "face_id": "front", "handler_id": "source-entry-or-attack-slime-counter-v1", "schema_version": 6, "template_id": "source-entry-or-attack-slime-counter-v1"});
        let parsed = parse_source_entry_or_attack_slime_counter_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n3", "active_zone": "battlefield", "event": "combat.declaration", "face_id": "front", "handler_id": "intrinsic-defending-player-rad-unblockable-v1", "schema_version": 6, "template_id": "intrinsic-defending-player-rad-unblockable-v1"});
        let parsed = parse_intrinsic_defending_player_rad_unblockable_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-spree-modal-22fb27f8deb8f4dc-v1", "schema_version": 6, "template_id": "fixed-spree-modal-22fb27f8deb8f4dc-v1"});
        let parsed = parse_fixed_spree_modal_22fb27f8deb8f4dc_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab3", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "hideaway-linked-legendary-creatures-play-v1", "schema_version": 6, "template_id": "hideaway-linked-legendary-creatures-play-v1"});
        let parsed = parse_hideaway_linked_legendary_creatures_play_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n3", "active_zone": "battlefield", "event": "creature.dies.self", "face_id": "front", "handler_id": "source-death-power-rad-v1", "schema_version": 6, "template_id": "source-death-power-rad-v1"});
        let parsed = parse_source_death_power_rad_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-choose-one-modal-8599705da8b89957-v1", "schema_version": 6, "template_id": "fixed-choose-one-modal-8599705da8b89957-v1"});
        let parsed = parse_fixed_choose_one_modal_8599705da8b89957_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "scry", "face_id": "front", "handler_id": "p2-b6-35-elrond-scry-counters-v1", "schema_version": 6, "template_id": "p2-b6-35-elrond-scry-counters-v1"});
        let parsed = parse_p2_b6_35_elrond_scry_counters_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "ability:ab2", "active_zone": "battlefield", "event": "activate", "face_id": "front", "handler_id": "paid-top-exile-source-counters-v1", "schema_version": 6, "template_id": "paid-top-exile-source-counters-v1"});
        let parsed = parse_paid_top_exile_source_counters_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-choose-one-modal-2c793210b0e9985a-v1", "schema_version": 6, "template_id": "fixed-choose-one-modal-2c793210b0e9985a-v1"});
        let parsed = parse_fixed_choose_one_modal_2c793210b0e9985a_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "fixed-owner-zone-move-2b2fde0a09b12079-v1", "schema_version": 6, "template_id": "fixed-owner-zone-move-2b2fde0a09b12079-v1"});
        let parsed = parse_fixed_owner_zone_move_2b2fde0a09b12079_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "target-player-current-life-mill-v1", "schema_version": 6, "template_id": "target-player-current-life-mill-v1"});
        assert!(parse_target_player_current_life_mill_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_target_player_current_life_mill_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "spell.cast", "face_id": "front", "handler_id": "p2-b5-58-sahagin-v1", "schema_version": 6, "template_id": "p2-b5-58-sahagin-v1"});
        assert!(parse_p2_b5_58_sahagin_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_p2_b5_58_sahagin_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "static:front:n1", "active_zone": "battlefield", "event": "combat.declaration", "face_id": "front", "handler_id": "controller-stat-vs-blocker-stat-v1", "schema_version": 6, "template_id": "controller-stat-vs-blocker-stat-v1"});
        assert!(parse_controller_stat_vs_blocker_stat_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_controller_stat_vs_blocker_stat_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "static:front:n4", "active_zone": "battlefield", "event": "action.permission", "face_id": "front", "handler_id": "cast-library-top-keyword-query-v1", "schema_version": 6, "template_id": "cast-library-top-keyword-query-v1"});
        assert!(parse_cast_library_top_keyword_query_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_cast_library_top_keyword_query_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "damage-death-exile-closed-effect-program-v1", "schema_version": 6, "template_id": "damage-death-exile-closed-effect-program-v1"});
        assert!(parse_damage_death_exile_closed_effect_program_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_damage_death_exile_closed_effect_program_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n1", "active_zone": "battlefield", "event": "permanent.enter.self", "face_id": "front", "handler_id": "fixed-optional-effect-298bea79415ad410-v1", "schema_version": 6, "template_id": "fixed-optional-effect-298bea79415ad410-v1"});
        assert!(parse_fixed_optional_effect_298bea79415ad410_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_fixed_optional_effect_298bea79415ad410_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "set-life-total-lowest-v1", "schema_version": 6, "template_id": "set-life-total-lowest-v1"});
        assert!(parse_set_life_total_lowest_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_set_life_total_lowest_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "p2-b7-03-consuming-tide-v1", "schema_version": 6, "template_id": "p2-b7-03-consuming-tide-v1"});
        assert!(parse_p2_b7_03_consuming_tide_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_p2_b7_03_consuming_tide_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "trigger:front:n2", "active_zone": "battlefield", "event": "creature.dies.self", "face_id": "front", "handler_id": "exile-target-creature-v2-fixed-up-to-2-target-set-v1", "schema_version": 6, "template_id": "exile-target-creature-v2-fixed-up-to-2-target-set-v1"});
        assert!(parse_exile_target_creature_v2_fixed_up_to_2_target_set_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_exile_target_creature_v2_fixed_up_to_2_target_set_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player", "schema_version": 6, "template_id": "destroy-target-artifact-or-enchantment-opponent-v2-fixed-up-to-1-target-set-v1-any-number-v1-per-player"});
        assert!(parse_destroy_target_artifact_or_enchantment_opponent_v2_f_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_destroy_target_artifact_or_enchantment_opponent_v2_f_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"ability_id": "spell:front", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "target-player-current-life-mill-v1", "schema_version": 6, "template_id": "target-player-current-life-mill-v1"});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_target_player_current_life_mill_v1_spec(6, &bad_hid).is_err());
        assert!(parse_target_player_current_life_mill_v1_spec(6, &json!([])).is_err());
    }
}
