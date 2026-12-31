//! W8_HOOKLIST:
//! Additive Wave 8S zero-compile submodule covering 40 distinct uncovered
//! `p2_b[0-4]_` legacy custom-op `blocked_native` families mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (36/36 unique cards matched across 41 findings;
//! see `w8_reports/w8s_05_p2_legacy_a.json`).
//!
//! Each legacy opcode is classified into a neutral `SharedMechanicFamily`
//! target family with zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered `p2_b[0-4]_` families (40 distinct opcodes):
//!  1. `p2_b4_60_ruhan_of_the_fomori` (2 card(s)) -> `P2B460RuhanOfTheFomoriSpec` [AttackTargetRandomization]
//!  2. `p2_b1_13_dusk_legion_sergeant_grant_persist` (1 card(s)) -> `P2B113DuskLegionSergeantGrantPersistSpec` [KeywordGrant]
//!  3. `p2_b1_13_paladin_danse_indestructible` (1 card(s)) -> `P2B113PaladinDanseIndestructibleSpec` [KeywordGrant]
//!  4. `p2_b1_13_tangletrove_kelp_animate_clues` (1 card(s)) -> `P2B113TangletroveKelpAnimateCluesSpec` [PermanentAnimation]
//!  5. `p2_b1_14_cybership_combat_damage_cybermen` (1 card(s)) -> `P2B114CybershipCombatDamageCybermenSpec` [CombatDamageTokenOrCounter]
//!  6. `p2_b1_14_prydwen_knight_token` (1 card(s)) -> `P2B114PrydwenKnightTokenSpec` [TokenCreation]
//!  7. `p2_b1_14_steamboat_attack_process_exiled` (1 card(s)) -> `P2B114SteamboatAttackProcessExiledSpec` [ExileLinkedBatch]
//!  8. `p2_b1_14_steamboat_etb_exile` (1 card(s)) -> `P2B114SteamboatEtbExileSpec` [ExileLinkedBatch]
//!  9. `p2_b1_15_plasma_caster_coin_exile_or_damage` (1 card(s)) -> `P2B115PlasmaCasterCoinExileOrDamageSpec` [CoinFlipBranch]
//! 10. `p2_b1_15_rex_combat_damage_mill_energy` (1 card(s)) -> `P2B115RexCombatDamageMillEnergySpec` [MillAndEnergyGain]
//! 11. `p2_b1_15_rex_exile_with_brain_counter` (1 card(s)) -> `P2B115RexExileWithBrainCounterSpec` [ExileWithCounterMarker]
//! 12. `p2_b1_15_synth_attack_exile_energy_or_play` (1 card(s)) -> `P2B115SynthAttackExileEnergyOrPlaySpec` [ImpulseExileOrResource]
//! 13. `p2_b1_17_nuka_nuke_arm_rad_watch` (1 card(s)) -> `P2B117NukaNukeArmRadWatchSpec` [EquipmentResourceTrigger]
//! 14. `p2_b1_17_t45_upkeep_pay_energy` (1 card(s)) -> `P2B117T45UpkeepPayEnergySpec` [EquipmentResourceTrigger]
//! 15. `p2_b1_18_boltbender_retarget_any_number` (1 card(s)) -> `P2B118BoltbenderRetargetAnyNumberSpec` [SpellOrAbilityRetarget]
//! 16. `p2_b1_18_experiment_twelve_power_counters` (1 card(s)) -> `P2B118ExperimentTwelvePowerCountersSpec` [PowerScalingCounters]
//! 17. `p2_b1_18_printlifter_ooze_token` (1 card(s)) -> `P2B118PrintlifterOozeTokenSpec` [TokenCreation]
//! 18. `p2_b1_19_locker_grant_escape` (1 card(s)) -> `P2B119LockerGrantEscapeSpec` [GraveyardEscapeGrant]
//! 19. `p2_b1_24_lonis_sac_x_clues_reveal_put` (1 card(s)) -> `P2B124LonisSacXCluesRevealPutSpec` [SacrificeTokensRevealPermanent]
//! 20. `p2_b1_24_serene_sleuth_combat_investigate_ungoad` (1 card(s)) -> `P2B124SereneSleuthCombatInvestigateUngoadSpec` [InvestigateAndUngoad]
//! 21. `p2_b1_25_luck_bobblehead_roll` (1 card(s)) -> `P2B125LuckBobbleheadRollSpec` [DieRollResolution]
//! 22. `p2_b1_25_perception_bobblehead_look_cast` (1 card(s)) -> `P2B125PerceptionBobbleheadLookCastSpec` [LibraryLookAndCast]
//! 23. `p2_b1_w02_breeches_pirate_impulse` (1 card(s)) -> `P2B1W02BreechesPirateImpulseSpec` [ImpulseExileOrResource]
//! 24. `p2_b1_w02_fathom_fleet_captain_attack` (1 card(s)) -> `P2B1W02FathomFleetCaptainAttackSpec` [AttackTokenOrCopy]
//! 25. `p2_b1_w02_havoc_eater_etb` (1 card(s)) -> `P2B1W02HavocEaterEtbSpec` [EtbDynamicStatOrResource]
//! 26. `p2_b1_w02_zara_attack` (1 card(s)) -> `P2B1W02ZaraAttackSpec` [AttackTokenOrCopy]
//! 27. `p2_b1_w05_admiral_brass_reanimate_pirate` (1 card(s)) -> `P2B1W05AdmiralBrassReanimatePirateSpec` [GraveyardReanimateWithCounter]
//! 28. `p2_b1_w05_motherlode_attack_reflexive` (1 card(s)) -> `P2B1W05MotherlodeAttackReflexiveSpec` [ReflexiveEnergyPayment]
//! 29. `p2_b1_w05_motherlode_etb_energy` (1 card(s)) -> `P2B1W05MotherlodeEtbEnergySpec` [EtbDynamicStatOrResource]
//! 30. `p2_b1_w05_shaun_attack_copy_synth` (1 card(s)) -> `P2B1W05ShaunAttackCopySynthSpec` [AttackTokenOrCopy]
//! 31. `p2_b1_w05_shaun_ltb_exile_synths` (1 card(s)) -> `P2B1W05ShaunLtbExileSynthsSpec` [ExileLinkedBatch]
//! 32. `p2_b1_w06_brimaz_block_cat_soldier_token` (1 card(s)) -> `P2B1W06BrimazBlockCatSoldierTokenSpec` [TokenCreation]
//! 33. `p2_b1_w06_mirko_end_step_reanimate_finality` (1 card(s)) -> `P2B1W06MirkoEndStepReanimateFinalitySpec` [GraveyardReanimateWithCounter]
//! 34. `p2_b1_w06_yao_guai_etb_destroy_total_mv_x` (1 card(s)) -> `P2B1W06YaoGuaiEtbDestroyTotalMvXSpec` [TotalManaValueRemoval]
//! 35. `p2_b2_01_mr_house_roll_dice` (1 card(s)) -> `P2B201MrHouseRollDiceSpec` [DieRollResolution]
//! 36. `p2_b2_01_mr_house_roll_trigger` (1 card(s)) -> `P2B201MrHouseRollTriggerSpec` [DieRollResolution]
//! 37. `p2_b2_01_taggerdy_battalion_entry` (1 card(s)) -> `P2B201TaggerdyBattalionEntrySpec` [EtbDynamicStatOrResource]
//! 38. `p2_b2_02_med_kit_activate` (1 card(s)) -> `P2B202MedKitActivateSpec` [ActivatedLifeAndCounterReset]
//! 39. `p2_b2_02_nipton_lottery` (1 card(s)) -> `P2B202NiptonLotterySpec` [MassExileAndRandomReturn]
//! 40. `p2_b2_02_three_dog_attack` (1 card(s)) -> `P2B202ThreeDogAttackSpec` [AuraCopyDistribution]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_p2_legacy_a;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b4_60_ruhan_of_the_fomori" => `super::w8_p2_legacy_a::parse_p2_b4_60_ruhan_of_the_fomori_spec(ctx.schema_version, node)`
//!      - "p2_b1_13_dusk_legion_sergeant_grant_persist" => `super::w8_p2_legacy_a::parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(ctx.schema_version, node)`
//!      - "p2_b1_13_paladin_danse_indestructible" => `super::w8_p2_legacy_a::parse_p2_b1_13_paladin_danse_indestructible_spec(ctx.schema_version, node)`
//!      - "p2_b1_13_tangletrove_kelp_animate_clues" => `super::w8_p2_legacy_a::parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(ctx.schema_version, node)`
//!      - "p2_b1_14_cybership_combat_damage_cybermen" => `super::w8_p2_legacy_a::parse_p2_b1_14_cybership_combat_damage_cybermen_spec(ctx.schema_version, node)`
//!      - "p2_b1_14_prydwen_knight_token" => `super::w8_p2_legacy_a::parse_p2_b1_14_prydwen_knight_token_spec(ctx.schema_version, node)`
//!      - "p2_b1_14_steamboat_attack_process_exiled" => `super::w8_p2_legacy_a::parse_p2_b1_14_steamboat_attack_process_exiled_spec(ctx.schema_version, node)`
//!      - "p2_b1_14_steamboat_etb_exile" => `super::w8_p2_legacy_a::parse_p2_b1_14_steamboat_etb_exile_spec(ctx.schema_version, node)`
//!      - "p2_b1_15_plasma_caster_coin_exile_or_damage" => `super::w8_p2_legacy_a::parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(ctx.schema_version, node)`
//!      - "p2_b1_15_rex_combat_damage_mill_energy" => `super::w8_p2_legacy_a::parse_p2_b1_15_rex_combat_damage_mill_energy_spec(ctx.schema_version, node)`
//!      - "p2_b1_15_rex_exile_with_brain_counter" => `super::w8_p2_legacy_a::parse_p2_b1_15_rex_exile_with_brain_counter_spec(ctx.schema_version, node)`
//!      - "p2_b1_15_synth_attack_exile_energy_or_play" => `super::w8_p2_legacy_a::parse_p2_b1_15_synth_attack_exile_energy_or_play_spec(ctx.schema_version, node)`
//!      - "p2_b1_17_nuka_nuke_arm_rad_watch" => `super::w8_p2_legacy_a::parse_p2_b1_17_nuka_nuke_arm_rad_watch_spec(ctx.schema_version, node)`
//!      - "p2_b1_17_t45_upkeep_pay_energy" => `super::w8_p2_legacy_a::parse_p2_b1_17_t45_upkeep_pay_energy_spec(ctx.schema_version, node)`
//!      - "p2_b1_18_boltbender_retarget_any_number" => `super::w8_p2_legacy_a::parse_p2_b1_18_boltbender_retarget_any_number_spec(ctx.schema_version, node)`
//!      - "p2_b1_18_experiment_twelve_power_counters" => `super::w8_p2_legacy_a::parse_p2_b1_18_experiment_twelve_power_counters_spec(ctx.schema_version, node)`
//!      - "p2_b1_18_printlifter_ooze_token" => `super::w8_p2_legacy_a::parse_p2_b1_18_printlifter_ooze_token_spec(ctx.schema_version, node)`
//!      - "p2_b1_19_locker_grant_escape" => `super::w8_p2_legacy_a::parse_p2_b1_19_locker_grant_escape_spec(ctx.schema_version, node)`
//!      - "p2_b1_24_lonis_sac_x_clues_reveal_put" => `super::w8_p2_legacy_a::parse_p2_b1_24_lonis_sac_x_clues_reveal_put_spec(ctx.schema_version, node)`
//!      - "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => `super::w8_p2_legacy_a::parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(ctx.schema_version, node)`
//!      - "p2_b1_25_luck_bobblehead_roll" => `super::w8_p2_legacy_a::parse_p2_b1_25_luck_bobblehead_roll_spec(ctx.schema_version, node)`
//!      - "p2_b1_25_perception_bobblehead_look_cast" => `super::w8_p2_legacy_a::parse_p2_b1_25_perception_bobblehead_look_cast_spec(ctx.schema_version, node)`
//!      - "p2_b1_w02_breeches_pirate_impulse" => `super::w8_p2_legacy_a::parse_p2_b1_w02_breeches_pirate_impulse_spec(ctx.schema_version, node)`
//!      - "p2_b1_w02_fathom_fleet_captain_attack" => `super::w8_p2_legacy_a::parse_p2_b1_w02_fathom_fleet_captain_attack_spec(ctx.schema_version, node)`
//!      - "p2_b1_w02_havoc_eater_etb" => `super::w8_p2_legacy_a::parse_p2_b1_w02_havoc_eater_etb_spec(ctx.schema_version, node)`
//!      - "p2_b1_w02_zara_attack" => `super::w8_p2_legacy_a::parse_p2_b1_w02_zara_attack_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_admiral_brass_reanimate_pirate" => `super::w8_p2_legacy_a::parse_p2_b1_w05_admiral_brass_reanimate_pirate_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_motherlode_attack_reflexive" => `super::w8_p2_legacy_a::parse_p2_b1_w05_motherlode_attack_reflexive_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_motherlode_etb_energy" => `super::w8_p2_legacy_a::parse_p2_b1_w05_motherlode_etb_energy_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_shaun_attack_copy_synth" => `super::w8_p2_legacy_a::parse_p2_b1_w05_shaun_attack_copy_synth_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_shaun_ltb_exile_synths" => `super::w8_p2_legacy_a::parse_p2_b1_w05_shaun_ltb_exile_synths_spec(ctx.schema_version, node)`
//!      - "p2_b1_w06_brimaz_block_cat_soldier_token" => `super::w8_p2_legacy_a::parse_p2_b1_w06_brimaz_block_cat_soldier_token_spec(ctx.schema_version, node)`
//!      - "p2_b1_w06_mirko_end_step_reanimate_finality" => `super::w8_p2_legacy_a::parse_p2_b1_w06_mirko_end_step_reanimate_finality_spec(ctx.schema_version, node)`
//!      - "p2_b1_w06_yao_guai_etb_destroy_total_mv_x" => `super::w8_p2_legacy_a::parse_p2_b1_w06_yao_guai_etb_destroy_total_mv_x_spec(ctx.schema_version, node)`
//!      - "p2_b2_01_mr_house_roll_dice" => `super::w8_p2_legacy_a::parse_p2_b2_01_mr_house_roll_dice_spec(ctx.schema_version, node)`
//!      - "p2_b2_01_mr_house_roll_trigger" => `super::w8_p2_legacy_a::parse_p2_b2_01_mr_house_roll_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b2_01_taggerdy_battalion_entry" => `super::w8_p2_legacy_a::parse_p2_b2_01_taggerdy_battalion_entry_spec(ctx.schema_version, node)`
//!      - "p2_b2_02_med_kit_activate" => `super::w8_p2_legacy_a::parse_p2_b2_02_med_kit_activate_spec(ctx.schema_version, node)`
//!      - "p2_b2_02_nipton_lottery" => `super::w8_p2_legacy_a::parse_p2_b2_02_nipton_lottery_spec(ctx.schema_version, node)`
//!      - "p2_b2_02_three_dog_attack" => `super::w8_p2_legacy_a::parse_p2_b2_02_three_dog_attack_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_P2_LEGACY_A_SCHEMA_VERSION: u16 = 6;

const TOKEN_CHARACTERISTICS_KEYS: &[&str] = &[
    "colors",
    "keywords",
    "power",
    "toughness",
    "type_line",
];

const EQUIPPED_ATTACHMENT_REF_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "schema_version",
];

const P2_B4_60_RUHAN_OF_THE_FOMORI_KEYS: &[&str] = &["op", "p2_b4_60_version", "player"];
const P2_B1_13_DUSK_LEGION_SERGEANT_GRANT_PERSIST_KEYS: &[&str] = &["keyword", "op", "p2_b1_13_version"];
const P2_B1_13_PALADIN_DANSE_INDESTRUCTIBLE_KEYS: &[&str] = &["keyword", "op", "p2_b1_13_version"];
const P2_B1_13_TANGLETROVE_KELP_ANIMATE_CLUES_KEYS: &[&str] = &["add_card_types", "add_subtypes", "op", "p2_b1_13_version", "power", "toughness"];
const P2_B1_14_CYBERSHIP_COMBAT_DAMAGE_CYBERMEN_KEYS: &[&str] = &["count", "op", "p2_b1_14_version"];
const P2_B1_14_PRYDWEN_KNIGHT_TOKEN_KEYS: &[&str] = &["characteristics", "name", "op", "p2_b1_14_version", "quantity"];
const P2_B1_14_STEAMBOAT_ATTACK_PROCESS_EXILED_KEYS: &[&str] = &["op", "p2_b1_14_version"];
const P2_B1_14_STEAMBOAT_ETB_EXILE_KEYS: &[&str] = &["max_per_player", "op", "p2_b1_14_version"];
const P2_B1_15_PLASMA_CASTER_COIN_EXILE_OR_DAMAGE_KEYS: &[&str] = &["op", "p2_b1_15_version"];
const P2_B1_15_REX_COMBAT_DAMAGE_MILL_ENERGY_KEYS: &[&str] = &["energy", "mill", "op", "p2_b1_15_version"];
const P2_B1_15_REX_EXILE_WITH_BRAIN_COUNTER_KEYS: &[&str] = &["counter", "op", "p2_b1_15_version"];
const P2_B1_15_SYNTH_ATTACK_EXILE_ENERGY_OR_PLAY_KEYS: &[&str] = &["energy", "op", "p2_b1_15_version"];
const P2_B1_17_NUKA_NUKE_ARM_RAD_WATCH_KEYS: &[&str] = &["equipped", "op", "p2_b1_17_version", "rad_amount"];
const P2_B1_17_T45_UPKEEP_PAY_ENERGY_KEYS: &[&str] = &["equipped", "op", "p2_b1_17_version"];
const P2_B1_18_BOLTBENDER_RETARGET_ANY_NUMBER_KEYS: &[&str] = &["op", "p2_b1_18_version"];
const P2_B1_18_EXPERIMENT_TWELVE_POWER_COUNTERS_KEYS: &[&str] = &["counter", "op", "p2_b1_18_version"];
const P2_B1_18_PRINTLIFTER_OOZE_TOKEN_KEYS: &[&str] = &["characteristics", "counter", "name", "op", "p2_b1_18_version", "quantity"];
const P2_B1_19_LOCKER_GRANT_ESCAPE_KEYS: &[&str] = &["exile_count", "mana_cost", "op", "p2_b1_19_version"];
const P2_B1_24_LONIS_SAC_X_CLUES_REVEAL_PUT_KEYS: &[&str] = &["op", "p2_b1_24_version"];
const P2_B1_24_SERENE_SLEUTH_COMBAT_INVESTIGATE_UNGOAD_KEYS: &[&str] = &["op", "p2_b1_24_version"];
const P2_B1_25_LUCK_BOBBLEHEAD_ROLL_KEYS: &[&str] = &["op", "p2_b1_25_version"];
const P2_B1_25_PERCEPTION_BOBBLEHEAD_LOOK_CAST_KEYS: &[&str] = &["max_mana_value", "op", "p2_b1_25_version"];
const P2_B1_W02_BREECHES_PIRATE_IMPULSE_KEYS: &[&str] = &["op", "p2_b1_w02_version"];
const P2_B1_W02_FATHOM_FLEET_CAPTAIN_ATTACK_KEYS: &[&str] = &["op", "p2_b1_w02_version"];
const P2_B1_W02_HAVOC_EATER_ETB_KEYS: &[&str] = &["op", "p2_b1_w02_version"];
const P2_B1_W02_ZARA_ATTACK_KEYS: &[&str] = &["op", "p2_b1_w02_version"];
const P2_B1_W05_ADMIRAL_BRASS_REANIMATE_PIRATE_KEYS: &[&str] = &["base_power", "base_toughness", "counter_kind", "grant_haste", "op", "optional", "p2_b1_w05_version", "subtype"];
const P2_B1_W05_MOTHERLODE_ATTACK_REFLEXIVE_KEYS: &[&str] = &["energy_cost", "op", "p2_b1_w05_version", "reflexive"];
const P2_B1_W05_MOTHERLODE_ETB_ENERGY_KEYS: &[&str] = &["count_filter", "op", "p2_b1_w05_version"];
const P2_B1_W05_SHAUN_ATTACK_COPY_SYNTH_KEYS: &[&str] = &["add_subtypes", "add_types", "op", "optional", "p2_b1_w05_version", "remove_supertype", "tapped_and_attacking"];
const P2_B1_W05_SHAUN_LTB_EXILE_SYNTHS_KEYS: &[&str] = &["destination", "op", "p2_b1_w05_version", "subtype", "tokens_only"];
const P2_B1_W06_BRIMAZ_BLOCK_CAT_SOLDIER_TOKEN_KEYS: &[&str] = &["characteristics", "name", "op", "p2_b1_w06_version", "quantity"];
const P2_B1_W06_MIRKO_END_STEP_REANIMATE_FINALITY_KEYS: &[&str] = &["counter", "op", "optional", "p2_b1_w06_version"];
const P2_B1_W06_YAO_GUAI_ETB_DESTROY_TOTAL_MV_X_KEYS: &[&str] = &["max_total_mana_value", "op", "p2_b1_w06_version", "target_types"];
const P2_B2_01_MR_HOUSE_ROLL_DICE_KEYS: &[&str] = &["op", "p2_b2_01_version"];
const P2_B2_01_MR_HOUSE_ROLL_TRIGGER_KEYS: &[&str] = &["op", "p2_b2_01_version"];
const P2_B2_01_TAGGERDY_BATTALION_ENTRY_KEYS: &[&str] = &["op", "p2_b2_01_version"];
const P2_B2_02_MED_KIT_ACTIVATE_KEYS: &[&str] = &["op", "p2_b2_02_version"];
const P2_B2_02_NIPTON_LOTTERY_KEYS: &[&str] = &["op", "p2_b2_02_version"];
const P2_B2_02_THREE_DOG_ATTACK_KEYS: &[&str] = &["op", "p2_b2_02_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_P2_LEGACY_A_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_P2_LEGACY_A_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    node: &'a Value,
    op: &str,
    expected_keys: &[&str],
) -> LoweringResult<&'a Map<String, Value>> {
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native(format!("legacy op `{op}` payload must be a JSON object"))
    })?;
    if !has_exact_keys(map, expected_keys) {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` must have exact keys {expected_keys:?}"
        )));
    }
    Ok(map)
}

fn require_non_empty(value: &str, op: &str, field: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` field `{field}` must be non-empty"
        )));
    }
    Ok(())
}

fn validate_characteristics(spec: &TokenCharacteristicsSpec, op: &str) -> LoweringResult<()> {
    require_non_empty(&spec.power, op, "characteristics.power")?;
    require_non_empty(&spec.toughness, op, "characteristics.toughness")?;
    require_non_empty(&spec.type_line, op, "characteristics.type_line")?;
    for color in &spec.colors {
        require_non_empty(color, op, "characteristics.colors[]")?;
    }
    for keyword in &spec.keywords {
        require_non_empty(keyword, op, "characteristics.keywords[]")?;
    }
    Ok(())
}

fn validate_equipped_ref(spec: &EquippedAttachmentRefSpec, op: &str) -> LoweringResult<()> {
    if spec.schema_version < 1 {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` field `equipped.schema_version` must be >= 1"
        )));
    }
    if spec.kind != "source_attachment" {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` field `equipped.kind` must be `source_attachment`"
        )));
    }
    if spec.relation != "equipped_object" {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` field `equipped.relation` must be `equipped_object`"
        )));
    }
    require_non_empty(&spec.required_card_type, op, "equipped.required_card_type")?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Classification (Zero Card-Name Dispatch)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SharedMechanicFamily {
    AttackTargetRandomization,
    KeywordGrant,
    PermanentAnimation,
    CombatDamageTokenOrCounter,
    TokenCreation,
    ExileLinkedBatch,
    CoinFlipBranch,
    MillAndEnergyGain,
    ExileWithCounterMarker,
    ImpulseExileOrResource,
    EquipmentResourceTrigger,
    SpellOrAbilityRetarget,
    PowerScalingCounters,
    GraveyardEscapeGrant,
    SacrificeTokensRevealPermanent,
    InvestigateAndUngoad,
    DieRollResolution,
    LibraryLookAndCast,
    AttackTokenOrCopy,
    EtbDynamicStatOrResource,
    GraveyardReanimateWithCounter,
    ReflexiveEnergyPayment,
    TotalManaValueRemoval,
    ActivatedLifeAndCounterReset,
    MassExileAndRandomReturn,
    AuraCopyDistribution,
}

pub fn classify_p2_legacy_a_op(op: &str) -> Option<SharedMechanicFamily> {
    match op {
        "p2_b4_60_ruhan_of_the_fomori" => Some(SharedMechanicFamily::AttackTargetRandomization),
        "p2_b1_13_dusk_legion_sergeant_grant_persist" => Some(SharedMechanicFamily::KeywordGrant),
        "p2_b1_13_paladin_danse_indestructible" => Some(SharedMechanicFamily::KeywordGrant),
        "p2_b1_13_tangletrove_kelp_animate_clues" => Some(SharedMechanicFamily::PermanentAnimation),
        "p2_b1_14_cybership_combat_damage_cybermen" => Some(SharedMechanicFamily::CombatDamageTokenOrCounter),
        "p2_b1_14_prydwen_knight_token" => Some(SharedMechanicFamily::TokenCreation),
        "p2_b1_14_steamboat_attack_process_exiled" => Some(SharedMechanicFamily::ExileLinkedBatch),
        "p2_b1_14_steamboat_etb_exile" => Some(SharedMechanicFamily::ExileLinkedBatch),
        "p2_b1_15_plasma_caster_coin_exile_or_damage" => Some(SharedMechanicFamily::CoinFlipBranch),
        "p2_b1_15_rex_combat_damage_mill_energy" => Some(SharedMechanicFamily::MillAndEnergyGain),
        "p2_b1_15_rex_exile_with_brain_counter" => Some(SharedMechanicFamily::ExileWithCounterMarker),
        "p2_b1_15_synth_attack_exile_energy_or_play" => Some(SharedMechanicFamily::ImpulseExileOrResource),
        "p2_b1_17_nuka_nuke_arm_rad_watch" => Some(SharedMechanicFamily::EquipmentResourceTrigger),
        "p2_b1_17_t45_upkeep_pay_energy" => Some(SharedMechanicFamily::EquipmentResourceTrigger),
        "p2_b1_18_boltbender_retarget_any_number" => Some(SharedMechanicFamily::SpellOrAbilityRetarget),
        "p2_b1_18_experiment_twelve_power_counters" => Some(SharedMechanicFamily::PowerScalingCounters),
        "p2_b1_18_printlifter_ooze_token" => Some(SharedMechanicFamily::TokenCreation),
        "p2_b1_19_locker_grant_escape" => Some(SharedMechanicFamily::GraveyardEscapeGrant),
        "p2_b1_24_lonis_sac_x_clues_reveal_put" => Some(SharedMechanicFamily::SacrificeTokensRevealPermanent),
        "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => Some(SharedMechanicFamily::InvestigateAndUngoad),
        "p2_b1_25_luck_bobblehead_roll" => Some(SharedMechanicFamily::DieRollResolution),
        "p2_b1_25_perception_bobblehead_look_cast" => Some(SharedMechanicFamily::LibraryLookAndCast),
        "p2_b1_w02_breeches_pirate_impulse" => Some(SharedMechanicFamily::ImpulseExileOrResource),
        "p2_b1_w02_fathom_fleet_captain_attack" => Some(SharedMechanicFamily::AttackTokenOrCopy),
        "p2_b1_w02_havoc_eater_etb" => Some(SharedMechanicFamily::EtbDynamicStatOrResource),
        "p2_b1_w02_zara_attack" => Some(SharedMechanicFamily::AttackTokenOrCopy),
        "p2_b1_w05_admiral_brass_reanimate_pirate" => Some(SharedMechanicFamily::GraveyardReanimateWithCounter),
        "p2_b1_w05_motherlode_attack_reflexive" => Some(SharedMechanicFamily::ReflexiveEnergyPayment),
        "p2_b1_w05_motherlode_etb_energy" => Some(SharedMechanicFamily::EtbDynamicStatOrResource),
        "p2_b1_w05_shaun_attack_copy_synth" => Some(SharedMechanicFamily::AttackTokenOrCopy),
        "p2_b1_w05_shaun_ltb_exile_synths" => Some(SharedMechanicFamily::ExileLinkedBatch),
        "p2_b1_w06_brimaz_block_cat_soldier_token" => Some(SharedMechanicFamily::TokenCreation),
        "p2_b1_w06_mirko_end_step_reanimate_finality" => Some(SharedMechanicFamily::GraveyardReanimateWithCounter),
        "p2_b1_w06_yao_guai_etb_destroy_total_mv_x" => Some(SharedMechanicFamily::TotalManaValueRemoval),
        "p2_b2_01_mr_house_roll_dice" => Some(SharedMechanicFamily::DieRollResolution),
        "p2_b2_01_mr_house_roll_trigger" => Some(SharedMechanicFamily::DieRollResolution),
        "p2_b2_01_taggerdy_battalion_entry" => Some(SharedMechanicFamily::EtbDynamicStatOrResource),
        "p2_b2_02_med_kit_activate" => Some(SharedMechanicFamily::ActivatedLifeAndCounterReset),
        "p2_b2_02_nipton_lottery" => Some(SharedMechanicFamily::MassExileAndRandomReturn),
        "p2_b2_02_three_dog_attack" => Some(SharedMechanicFamily::AuraCopyDistribution),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Shared Nested Specs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCharacteristicsSpec {
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub power: String,
    pub toughness: String,
    pub type_line: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquippedAttachmentRefSpec {
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
    pub schema_version: u16,
}

// ---------------------------------------------------------------------------
// Strict Per-Opcode Typed Specs (40 Distinct Families)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B460RuhanOfTheFomoriSpec {
    pub op: String,
    pub p2_b4_60_version: u16,
    pub player: String,
}

pub fn parse_p2_b4_60_ruhan_of_the_fomori_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B460RuhanOfTheFomoriSpec> {
    ensure_schema_v6(schema_version, "p2_b4_60_ruhan_of_the_fomori")?;
    let map = expect_exact_object(node, "p2_b4_60_ruhan_of_the_fomori", P2_B4_60_RUHAN_OF_THE_FOMORI_KEYS)?;
    let spec: P2B460RuhanOfTheFomoriSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b4_60_ruhan_of_the_fomori` spec: {err}"))
    })?;
    if spec.op != "p2_b4_60_ruhan_of_the_fomori" {
        return Err(LoweringError::native(format!("expected op `p2_b4_60_ruhan_of_the_fomori`, got `{}`", spec.op)));
    }
    if spec.p2_b4_60_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b4_60_ruhan_of_the_fomori` field `p2_b4_60_version` must be >= 1"));
    }
    require_non_empty(&spec.player, "p2_b4_60_ruhan_of_the_fomori", "player")?;
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113DuskLegionSergeantGrantPersistSpec {
    pub keyword: String,
    pub op: String,
    pub p2_b1_13_version: u16,
}

pub fn parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B113DuskLegionSergeantGrantPersistSpec> {
    ensure_schema_v6(schema_version, "p2_b1_13_dusk_legion_sergeant_grant_persist")?;
    let map = expect_exact_object(node, "p2_b1_13_dusk_legion_sergeant_grant_persist", P2_B1_13_DUSK_LEGION_SERGEANT_GRANT_PERSIST_KEYS)?;
    let spec: P2B113DuskLegionSergeantGrantPersistSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_13_dusk_legion_sergeant_grant_persist` spec: {err}"))
    })?;
    if spec.op != "p2_b1_13_dusk_legion_sergeant_grant_persist" {
        return Err(LoweringError::native(format!("expected op `p2_b1_13_dusk_legion_sergeant_grant_persist`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.keyword, "p2_b1_13_dusk_legion_sergeant_grant_persist", "keyword")?;
    if spec.p2_b1_13_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_13_dusk_legion_sergeant_grant_persist` field `p2_b1_13_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113PaladinDanseIndestructibleSpec {
    pub keyword: String,
    pub op: String,
    pub p2_b1_13_version: u16,
}

pub fn parse_p2_b1_13_paladin_danse_indestructible_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B113PaladinDanseIndestructibleSpec> {
    ensure_schema_v6(schema_version, "p2_b1_13_paladin_danse_indestructible")?;
    let map = expect_exact_object(node, "p2_b1_13_paladin_danse_indestructible", P2_B1_13_PALADIN_DANSE_INDESTRUCTIBLE_KEYS)?;
    let spec: P2B113PaladinDanseIndestructibleSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_13_paladin_danse_indestructible` spec: {err}"))
    })?;
    if spec.op != "p2_b1_13_paladin_danse_indestructible" {
        return Err(LoweringError::native(format!("expected op `p2_b1_13_paladin_danse_indestructible`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.keyword, "p2_b1_13_paladin_danse_indestructible", "keyword")?;
    if spec.p2_b1_13_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_13_paladin_danse_indestructible` field `p2_b1_13_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113TangletroveKelpAnimateCluesSpec {
    pub add_card_types: Vec<String>,
    pub add_subtypes: Vec<String>,
    pub op: String,
    pub p2_b1_13_version: u16,
    pub power: i32,
    pub toughness: i32,
}

pub fn parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B113TangletroveKelpAnimateCluesSpec> {
    ensure_schema_v6(schema_version, "p2_b1_13_tangletrove_kelp_animate_clues")?;
    let map = expect_exact_object(node, "p2_b1_13_tangletrove_kelp_animate_clues", P2_B1_13_TANGLETROVE_KELP_ANIMATE_CLUES_KEYS)?;
    let spec: P2B113TangletroveKelpAnimateCluesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_13_tangletrove_kelp_animate_clues` spec: {err}"))
    })?;
    if spec.op != "p2_b1_13_tangletrove_kelp_animate_clues" {
        return Err(LoweringError::native(format!("expected op `p2_b1_13_tangletrove_kelp_animate_clues`, got `{}`", spec.op)));
    }
    if spec.add_card_types.is_empty() {
        return Err(LoweringError::native("legacy op `p2_b1_13_tangletrove_kelp_animate_clues` field `add_card_types` must be non-empty"));
    }
    for entry in &spec.add_card_types {
        require_non_empty(entry, "p2_b1_13_tangletrove_kelp_animate_clues", "add_card_types[]")?;
    }
    if spec.add_subtypes.is_empty() {
        return Err(LoweringError::native("legacy op `p2_b1_13_tangletrove_kelp_animate_clues` field `add_subtypes` must be non-empty"));
    }
    for entry in &spec.add_subtypes {
        require_non_empty(entry, "p2_b1_13_tangletrove_kelp_animate_clues", "add_subtypes[]")?;
    }
    if spec.p2_b1_13_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_13_tangletrove_kelp_animate_clues` field `p2_b1_13_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114CybershipCombatDamageCybermenSpec {
    pub count: u32,
    pub op: String,
    pub p2_b1_14_version: u16,
}

pub fn parse_p2_b1_14_cybership_combat_damage_cybermen_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114CybershipCombatDamageCybermenSpec> {
    ensure_schema_v6(schema_version, "p2_b1_14_cybership_combat_damage_cybermen")?;
    let map = expect_exact_object(node, "p2_b1_14_cybership_combat_damage_cybermen", P2_B1_14_CYBERSHIP_COMBAT_DAMAGE_CYBERMEN_KEYS)?;
    let spec: P2B114CybershipCombatDamageCybermenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_14_cybership_combat_damage_cybermen` spec: {err}"))
    })?;
    if spec.op != "p2_b1_14_cybership_combat_damage_cybermen" {
        return Err(LoweringError::native(format!("expected op `p2_b1_14_cybership_combat_damage_cybermen`, got `{}`", spec.op)));
    }
    if spec.count == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_14_cybership_combat_damage_cybermen` field `count` must be >= 1"));
    }
    if spec.p2_b1_14_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_14_cybership_combat_damage_cybermen` field `p2_b1_14_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114PrydwenKnightTokenSpec {
    pub characteristics: TokenCharacteristicsSpec,
    pub name: String,
    pub op: String,
    pub p2_b1_14_version: u16,
    pub quantity: u32,
}

pub fn parse_p2_b1_14_prydwen_knight_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114PrydwenKnightTokenSpec> {
    ensure_schema_v6(schema_version, "p2_b1_14_prydwen_knight_token")?;
    let map = expect_exact_object(node, "p2_b1_14_prydwen_knight_token", P2_B1_14_PRYDWEN_KNIGHT_TOKEN_KEYS)?;
    let chars_val = map.get("characteristics").ok_or_else(|| LoweringError::native("missing characteristics"))?;
    let _ = expect_exact_object(chars_val, "p2_b1_14_prydwen_knight_token.characteristics", TOKEN_CHARACTERISTICS_KEYS)?;
    let spec: P2B114PrydwenKnightTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_14_prydwen_knight_token` spec: {err}"))
    })?;
    if spec.op != "p2_b1_14_prydwen_knight_token" {
        return Err(LoweringError::native(format!("expected op `p2_b1_14_prydwen_knight_token`, got `{}`", spec.op)));
    }
    validate_characteristics(&spec.characteristics, "p2_b1_14_prydwen_knight_token")?;
    require_non_empty(&spec.name, "p2_b1_14_prydwen_knight_token", "name")?;
    if spec.p2_b1_14_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_14_prydwen_knight_token` field `p2_b1_14_version` must be >= 1"));
    }
    if spec.quantity == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_14_prydwen_knight_token` field `quantity` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114SteamboatAttackProcessExiledSpec {
    pub op: String,
    pub p2_b1_14_version: u16,
}

pub fn parse_p2_b1_14_steamboat_attack_process_exiled_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114SteamboatAttackProcessExiledSpec> {
    ensure_schema_v6(schema_version, "p2_b1_14_steamboat_attack_process_exiled")?;
    let map = expect_exact_object(node, "p2_b1_14_steamboat_attack_process_exiled", P2_B1_14_STEAMBOAT_ATTACK_PROCESS_EXILED_KEYS)?;
    let spec: P2B114SteamboatAttackProcessExiledSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_14_steamboat_attack_process_exiled` spec: {err}"))
    })?;
    if spec.op != "p2_b1_14_steamboat_attack_process_exiled" {
        return Err(LoweringError::native(format!("expected op `p2_b1_14_steamboat_attack_process_exiled`, got `{}`", spec.op)));
    }
    if spec.p2_b1_14_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_14_steamboat_attack_process_exiled` field `p2_b1_14_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114SteamboatEtbExileSpec {
    pub max_per_player: u32,
    pub op: String,
    pub p2_b1_14_version: u16,
}

pub fn parse_p2_b1_14_steamboat_etb_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114SteamboatEtbExileSpec> {
    ensure_schema_v6(schema_version, "p2_b1_14_steamboat_etb_exile")?;
    let map = expect_exact_object(node, "p2_b1_14_steamboat_etb_exile", P2_B1_14_STEAMBOAT_ETB_EXILE_KEYS)?;
    let spec: P2B114SteamboatEtbExileSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_14_steamboat_etb_exile` spec: {err}"))
    })?;
    if spec.op != "p2_b1_14_steamboat_etb_exile" {
        return Err(LoweringError::native(format!("expected op `p2_b1_14_steamboat_etb_exile`, got `{}`", spec.op)));
    }
    if spec.max_per_player == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_14_steamboat_etb_exile` field `max_per_player` must be >= 1"));
    }
    if spec.p2_b1_14_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_14_steamboat_etb_exile` field `p2_b1_14_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115PlasmaCasterCoinExileOrDamageSpec {
    pub op: String,
    pub p2_b1_15_version: u16,
}

pub fn parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B115PlasmaCasterCoinExileOrDamageSpec> {
    ensure_schema_v6(schema_version, "p2_b1_15_plasma_caster_coin_exile_or_damage")?;
    let map = expect_exact_object(node, "p2_b1_15_plasma_caster_coin_exile_or_damage", P2_B1_15_PLASMA_CASTER_COIN_EXILE_OR_DAMAGE_KEYS)?;
    let spec: P2B115PlasmaCasterCoinExileOrDamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_15_plasma_caster_coin_exile_or_damage` spec: {err}"))
    })?;
    if spec.op != "p2_b1_15_plasma_caster_coin_exile_or_damage" {
        return Err(LoweringError::native(format!("expected op `p2_b1_15_plasma_caster_coin_exile_or_damage`, got `{}`", spec.op)));
    }
    if spec.p2_b1_15_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_15_plasma_caster_coin_exile_or_damage` field `p2_b1_15_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115RexCombatDamageMillEnergySpec {
    pub energy: u32,
    pub mill: u32,
    pub op: String,
    pub p2_b1_15_version: u16,
}

pub fn parse_p2_b1_15_rex_combat_damage_mill_energy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B115RexCombatDamageMillEnergySpec> {
    ensure_schema_v6(schema_version, "p2_b1_15_rex_combat_damage_mill_energy")?;
    let map = expect_exact_object(node, "p2_b1_15_rex_combat_damage_mill_energy", P2_B1_15_REX_COMBAT_DAMAGE_MILL_ENERGY_KEYS)?;
    let spec: P2B115RexCombatDamageMillEnergySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_15_rex_combat_damage_mill_energy` spec: {err}"))
    })?;
    if spec.op != "p2_b1_15_rex_combat_damage_mill_energy" {
        return Err(LoweringError::native(format!("expected op `p2_b1_15_rex_combat_damage_mill_energy`, got `{}`", spec.op)));
    }
    if spec.energy == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_15_rex_combat_damage_mill_energy` field `energy` must be >= 1"));
    }
    if spec.mill == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_15_rex_combat_damage_mill_energy` field `mill` must be >= 1"));
    }
    if spec.p2_b1_15_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_15_rex_combat_damage_mill_energy` field `p2_b1_15_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115RexExileWithBrainCounterSpec {
    pub counter: String,
    pub op: String,
    pub p2_b1_15_version: u16,
}

pub fn parse_p2_b1_15_rex_exile_with_brain_counter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B115RexExileWithBrainCounterSpec> {
    ensure_schema_v6(schema_version, "p2_b1_15_rex_exile_with_brain_counter")?;
    let map = expect_exact_object(node, "p2_b1_15_rex_exile_with_brain_counter", P2_B1_15_REX_EXILE_WITH_BRAIN_COUNTER_KEYS)?;
    let spec: P2B115RexExileWithBrainCounterSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_15_rex_exile_with_brain_counter` spec: {err}"))
    })?;
    if spec.op != "p2_b1_15_rex_exile_with_brain_counter" {
        return Err(LoweringError::native(format!("expected op `p2_b1_15_rex_exile_with_brain_counter`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.counter, "p2_b1_15_rex_exile_with_brain_counter", "counter")?;
    if spec.p2_b1_15_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_15_rex_exile_with_brain_counter` field `p2_b1_15_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115SynthAttackExileEnergyOrPlaySpec {
    pub energy: u32,
    pub op: String,
    pub p2_b1_15_version: u16,
}

pub fn parse_p2_b1_15_synth_attack_exile_energy_or_play_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B115SynthAttackExileEnergyOrPlaySpec> {
    ensure_schema_v6(schema_version, "p2_b1_15_synth_attack_exile_energy_or_play")?;
    let map = expect_exact_object(node, "p2_b1_15_synth_attack_exile_energy_or_play", P2_B1_15_SYNTH_ATTACK_EXILE_ENERGY_OR_PLAY_KEYS)?;
    let spec: P2B115SynthAttackExileEnergyOrPlaySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_15_synth_attack_exile_energy_or_play` spec: {err}"))
    })?;
    if spec.op != "p2_b1_15_synth_attack_exile_energy_or_play" {
        return Err(LoweringError::native(format!("expected op `p2_b1_15_synth_attack_exile_energy_or_play`, got `{}`", spec.op)));
    }
    if spec.energy == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_15_synth_attack_exile_energy_or_play` field `energy` must be >= 1"));
    }
    if spec.p2_b1_15_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_15_synth_attack_exile_energy_or_play` field `p2_b1_15_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B117NukaNukeArmRadWatchSpec {
    pub equipped: EquippedAttachmentRefSpec,
    pub op: String,
    pub p2_b1_17_version: u16,
    pub rad_amount: u32,
}

pub fn parse_p2_b1_17_nuka_nuke_arm_rad_watch_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B117NukaNukeArmRadWatchSpec> {
    ensure_schema_v6(schema_version, "p2_b1_17_nuka_nuke_arm_rad_watch")?;
    let map = expect_exact_object(node, "p2_b1_17_nuka_nuke_arm_rad_watch", P2_B1_17_NUKA_NUKE_ARM_RAD_WATCH_KEYS)?;
    let eq_val = map.get("equipped").ok_or_else(|| LoweringError::native("missing equipped"))?;
    let _ = expect_exact_object(eq_val, "p2_b1_17_nuka_nuke_arm_rad_watch.equipped", EQUIPPED_ATTACHMENT_REF_KEYS)?;
    let spec: P2B117NukaNukeArmRadWatchSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_17_nuka_nuke_arm_rad_watch` spec: {err}"))
    })?;
    if spec.op != "p2_b1_17_nuka_nuke_arm_rad_watch" {
        return Err(LoweringError::native(format!("expected op `p2_b1_17_nuka_nuke_arm_rad_watch`, got `{}`", spec.op)));
    }
    validate_equipped_ref(&spec.equipped, "p2_b1_17_nuka_nuke_arm_rad_watch")?;
    if spec.p2_b1_17_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_17_nuka_nuke_arm_rad_watch` field `p2_b1_17_version` must be >= 1"));
    }
    if spec.rad_amount == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_17_nuka_nuke_arm_rad_watch` field `rad_amount` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B117T45UpkeepPayEnergySpec {
    pub equipped: EquippedAttachmentRefSpec,
    pub op: String,
    pub p2_b1_17_version: u16,
}

pub fn parse_p2_b1_17_t45_upkeep_pay_energy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B117T45UpkeepPayEnergySpec> {
    ensure_schema_v6(schema_version, "p2_b1_17_t45_upkeep_pay_energy")?;
    let map = expect_exact_object(node, "p2_b1_17_t45_upkeep_pay_energy", P2_B1_17_T45_UPKEEP_PAY_ENERGY_KEYS)?;
    let eq_val = map.get("equipped").ok_or_else(|| LoweringError::native("missing equipped"))?;
    let _ = expect_exact_object(eq_val, "p2_b1_17_t45_upkeep_pay_energy.equipped", EQUIPPED_ATTACHMENT_REF_KEYS)?;
    let spec: P2B117T45UpkeepPayEnergySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_17_t45_upkeep_pay_energy` spec: {err}"))
    })?;
    if spec.op != "p2_b1_17_t45_upkeep_pay_energy" {
        return Err(LoweringError::native(format!("expected op `p2_b1_17_t45_upkeep_pay_energy`, got `{}`", spec.op)));
    }
    validate_equipped_ref(&spec.equipped, "p2_b1_17_t45_upkeep_pay_energy")?;
    if spec.p2_b1_17_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_17_t45_upkeep_pay_energy` field `p2_b1_17_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B118BoltbenderRetargetAnyNumberSpec {
    pub op: String,
    pub p2_b1_18_version: u16,
}

pub fn parse_p2_b1_18_boltbender_retarget_any_number_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B118BoltbenderRetargetAnyNumberSpec> {
    ensure_schema_v6(schema_version, "p2_b1_18_boltbender_retarget_any_number")?;
    let map = expect_exact_object(node, "p2_b1_18_boltbender_retarget_any_number", P2_B1_18_BOLTBENDER_RETARGET_ANY_NUMBER_KEYS)?;
    let spec: P2B118BoltbenderRetargetAnyNumberSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_18_boltbender_retarget_any_number` spec: {err}"))
    })?;
    if spec.op != "p2_b1_18_boltbender_retarget_any_number" {
        return Err(LoweringError::native(format!("expected op `p2_b1_18_boltbender_retarget_any_number`, got `{}`", spec.op)));
    }
    if spec.p2_b1_18_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_18_boltbender_retarget_any_number` field `p2_b1_18_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B118ExperimentTwelvePowerCountersSpec {
    pub counter: String,
    pub op: String,
    pub p2_b1_18_version: u16,
}

pub fn parse_p2_b1_18_experiment_twelve_power_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B118ExperimentTwelvePowerCountersSpec> {
    ensure_schema_v6(schema_version, "p2_b1_18_experiment_twelve_power_counters")?;
    let map = expect_exact_object(node, "p2_b1_18_experiment_twelve_power_counters", P2_B1_18_EXPERIMENT_TWELVE_POWER_COUNTERS_KEYS)?;
    let spec: P2B118ExperimentTwelvePowerCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_18_experiment_twelve_power_counters` spec: {err}"))
    })?;
    if spec.op != "p2_b1_18_experiment_twelve_power_counters" {
        return Err(LoweringError::native(format!("expected op `p2_b1_18_experiment_twelve_power_counters`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.counter, "p2_b1_18_experiment_twelve_power_counters", "counter")?;
    if spec.p2_b1_18_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_18_experiment_twelve_power_counters` field `p2_b1_18_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B118PrintlifterOozeTokenSpec {
    pub characteristics: TokenCharacteristicsSpec,
    pub counter: String,
    pub name: String,
    pub op: String,
    pub p2_b1_18_version: u16,
    pub quantity: u32,
}

pub fn parse_p2_b1_18_printlifter_ooze_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B118PrintlifterOozeTokenSpec> {
    ensure_schema_v6(schema_version, "p2_b1_18_printlifter_ooze_token")?;
    let map = expect_exact_object(node, "p2_b1_18_printlifter_ooze_token", P2_B1_18_PRINTLIFTER_OOZE_TOKEN_KEYS)?;
    let chars_val = map.get("characteristics").ok_or_else(|| LoweringError::native("missing characteristics"))?;
    let _ = expect_exact_object(chars_val, "p2_b1_18_printlifter_ooze_token.characteristics", TOKEN_CHARACTERISTICS_KEYS)?;
    let spec: P2B118PrintlifterOozeTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_18_printlifter_ooze_token` spec: {err}"))
    })?;
    if spec.op != "p2_b1_18_printlifter_ooze_token" {
        return Err(LoweringError::native(format!("expected op `p2_b1_18_printlifter_ooze_token`, got `{}`", spec.op)));
    }
    validate_characteristics(&spec.characteristics, "p2_b1_18_printlifter_ooze_token")?;
    require_non_empty(&spec.counter, "p2_b1_18_printlifter_ooze_token", "counter")?;
    require_non_empty(&spec.name, "p2_b1_18_printlifter_ooze_token", "name")?;
    if spec.p2_b1_18_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_18_printlifter_ooze_token` field `p2_b1_18_version` must be >= 1"));
    }
    if spec.quantity == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_18_printlifter_ooze_token` field `quantity` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B119LockerGrantEscapeSpec {
    pub exile_count: u32,
    pub mana_cost: String,
    pub op: String,
    pub p2_b1_19_version: u16,
}

pub fn parse_p2_b1_19_locker_grant_escape_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B119LockerGrantEscapeSpec> {
    ensure_schema_v6(schema_version, "p2_b1_19_locker_grant_escape")?;
    let map = expect_exact_object(node, "p2_b1_19_locker_grant_escape", P2_B1_19_LOCKER_GRANT_ESCAPE_KEYS)?;
    let spec: P2B119LockerGrantEscapeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_19_locker_grant_escape` spec: {err}"))
    })?;
    if spec.op != "p2_b1_19_locker_grant_escape" {
        return Err(LoweringError::native(format!("expected op `p2_b1_19_locker_grant_escape`, got `{}`", spec.op)));
    }
    if spec.exile_count == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_19_locker_grant_escape` field `exile_count` must be >= 1"));
    }
    require_non_empty(&spec.mana_cost, "p2_b1_19_locker_grant_escape", "mana_cost")?;
    if spec.p2_b1_19_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_19_locker_grant_escape` field `p2_b1_19_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B124LonisSacXCluesRevealPutSpec {
    pub op: String,
    pub p2_b1_24_version: u16,
}

pub fn parse_p2_b1_24_lonis_sac_x_clues_reveal_put_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B124LonisSacXCluesRevealPutSpec> {
    ensure_schema_v6(schema_version, "p2_b1_24_lonis_sac_x_clues_reveal_put")?;
    let map = expect_exact_object(node, "p2_b1_24_lonis_sac_x_clues_reveal_put", P2_B1_24_LONIS_SAC_X_CLUES_REVEAL_PUT_KEYS)?;
    let spec: P2B124LonisSacXCluesRevealPutSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_24_lonis_sac_x_clues_reveal_put` spec: {err}"))
    })?;
    if spec.op != "p2_b1_24_lonis_sac_x_clues_reveal_put" {
        return Err(LoweringError::native(format!("expected op `p2_b1_24_lonis_sac_x_clues_reveal_put`, got `{}`", spec.op)));
    }
    if spec.p2_b1_24_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_24_lonis_sac_x_clues_reveal_put` field `p2_b1_24_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B124SereneSleuthCombatInvestigateUngoadSpec {
    pub op: String,
    pub p2_b1_24_version: u16,
}

pub fn parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B124SereneSleuthCombatInvestigateUngoadSpec> {
    ensure_schema_v6(schema_version, "p2_b1_24_serene_sleuth_combat_investigate_ungoad")?;
    let map = expect_exact_object(node, "p2_b1_24_serene_sleuth_combat_investigate_ungoad", P2_B1_24_SERENE_SLEUTH_COMBAT_INVESTIGATE_UNGOAD_KEYS)?;
    let spec: P2B124SereneSleuthCombatInvestigateUngoadSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_24_serene_sleuth_combat_investigate_ungoad` spec: {err}"))
    })?;
    if spec.op != "p2_b1_24_serene_sleuth_combat_investigate_ungoad" {
        return Err(LoweringError::native(format!("expected op `p2_b1_24_serene_sleuth_combat_investigate_ungoad`, got `{}`", spec.op)));
    }
    if spec.p2_b1_24_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_24_serene_sleuth_combat_investigate_ungoad` field `p2_b1_24_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B125LuckBobbleheadRollSpec {
    pub op: String,
    pub p2_b1_25_version: u16,
}

pub fn parse_p2_b1_25_luck_bobblehead_roll_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B125LuckBobbleheadRollSpec> {
    ensure_schema_v6(schema_version, "p2_b1_25_luck_bobblehead_roll")?;
    let map = expect_exact_object(node, "p2_b1_25_luck_bobblehead_roll", P2_B1_25_LUCK_BOBBLEHEAD_ROLL_KEYS)?;
    let spec: P2B125LuckBobbleheadRollSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_25_luck_bobblehead_roll` spec: {err}"))
    })?;
    if spec.op != "p2_b1_25_luck_bobblehead_roll" {
        return Err(LoweringError::native(format!("expected op `p2_b1_25_luck_bobblehead_roll`, got `{}`", spec.op)));
    }
    if spec.p2_b1_25_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_25_luck_bobblehead_roll` field `p2_b1_25_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B125PerceptionBobbleheadLookCastSpec {
    pub max_mana_value: u32,
    pub op: String,
    pub p2_b1_25_version: u16,
}

pub fn parse_p2_b1_25_perception_bobblehead_look_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B125PerceptionBobbleheadLookCastSpec> {
    ensure_schema_v6(schema_version, "p2_b1_25_perception_bobblehead_look_cast")?;
    let map = expect_exact_object(node, "p2_b1_25_perception_bobblehead_look_cast", P2_B1_25_PERCEPTION_BOBBLEHEAD_LOOK_CAST_KEYS)?;
    let spec: P2B125PerceptionBobbleheadLookCastSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_25_perception_bobblehead_look_cast` spec: {err}"))
    })?;
    if spec.op != "p2_b1_25_perception_bobblehead_look_cast" {
        return Err(LoweringError::native(format!("expected op `p2_b1_25_perception_bobblehead_look_cast`, got `{}`", spec.op)));
    }
    if spec.max_mana_value == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_25_perception_bobblehead_look_cast` field `max_mana_value` must be >= 1"));
    }
    if spec.p2_b1_25_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_25_perception_bobblehead_look_cast` field `p2_b1_25_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W02BreechesPirateImpulseSpec {
    pub op: String,
    pub p2_b1_w02_version: u16,
}

pub fn parse_p2_b1_w02_breeches_pirate_impulse_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W02BreechesPirateImpulseSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w02_breeches_pirate_impulse")?;
    let map = expect_exact_object(node, "p2_b1_w02_breeches_pirate_impulse", P2_B1_W02_BREECHES_PIRATE_IMPULSE_KEYS)?;
    let spec: P2B1W02BreechesPirateImpulseSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w02_breeches_pirate_impulse` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w02_breeches_pirate_impulse" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w02_breeches_pirate_impulse`, got `{}`", spec.op)));
    }
    if spec.p2_b1_w02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w02_breeches_pirate_impulse` field `p2_b1_w02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W02FathomFleetCaptainAttackSpec {
    pub op: String,
    pub p2_b1_w02_version: u16,
}

pub fn parse_p2_b1_w02_fathom_fleet_captain_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W02FathomFleetCaptainAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w02_fathom_fleet_captain_attack")?;
    let map = expect_exact_object(node, "p2_b1_w02_fathom_fleet_captain_attack", P2_B1_W02_FATHOM_FLEET_CAPTAIN_ATTACK_KEYS)?;
    let spec: P2B1W02FathomFleetCaptainAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w02_fathom_fleet_captain_attack` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w02_fathom_fleet_captain_attack" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w02_fathom_fleet_captain_attack`, got `{}`", spec.op)));
    }
    if spec.p2_b1_w02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w02_fathom_fleet_captain_attack` field `p2_b1_w02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W02HavocEaterEtbSpec {
    pub op: String,
    pub p2_b1_w02_version: u16,
}

pub fn parse_p2_b1_w02_havoc_eater_etb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W02HavocEaterEtbSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w02_havoc_eater_etb")?;
    let map = expect_exact_object(node, "p2_b1_w02_havoc_eater_etb", P2_B1_W02_HAVOC_EATER_ETB_KEYS)?;
    let spec: P2B1W02HavocEaterEtbSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w02_havoc_eater_etb` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w02_havoc_eater_etb" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w02_havoc_eater_etb`, got `{}`", spec.op)));
    }
    if spec.p2_b1_w02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w02_havoc_eater_etb` field `p2_b1_w02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W02ZaraAttackSpec {
    pub op: String,
    pub p2_b1_w02_version: u16,
}

pub fn parse_p2_b1_w02_zara_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W02ZaraAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w02_zara_attack")?;
    let map = expect_exact_object(node, "p2_b1_w02_zara_attack", P2_B1_W02_ZARA_ATTACK_KEYS)?;
    let spec: P2B1W02ZaraAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w02_zara_attack` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w02_zara_attack" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w02_zara_attack`, got `{}`", spec.op)));
    }
    if spec.p2_b1_w02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w02_zara_attack` field `p2_b1_w02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05AdmiralBrassReanimatePirateSpec {
    pub base_power: i32,
    pub base_toughness: i32,
    pub counter_kind: String,
    pub grant_haste: String,
    pub op: String,
    pub optional: bool,
    pub p2_b1_w05_version: u16,
    pub subtype: String,
}

pub fn parse_p2_b1_w05_admiral_brass_reanimate_pirate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W05AdmiralBrassReanimatePirateSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_admiral_brass_reanimate_pirate")?;
    let map = expect_exact_object(node, "p2_b1_w05_admiral_brass_reanimate_pirate", P2_B1_W05_ADMIRAL_BRASS_REANIMATE_PIRATE_KEYS)?;
    let spec: P2B1W05AdmiralBrassReanimatePirateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w05_admiral_brass_reanimate_pirate` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w05_admiral_brass_reanimate_pirate" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w05_admiral_brass_reanimate_pirate`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.counter_kind, "p2_b1_w05_admiral_brass_reanimate_pirate", "counter_kind")?;
    require_non_empty(&spec.grant_haste, "p2_b1_w05_admiral_brass_reanimate_pirate", "grant_haste")?;
    if spec.p2_b1_w05_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_admiral_brass_reanimate_pirate` field `p2_b1_w05_version` must be >= 1"));
    }
    require_non_empty(&spec.subtype, "p2_b1_w05_admiral_brass_reanimate_pirate", "subtype")?;
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05MotherlodeAttackReflexiveSpec {
    pub energy_cost: u32,
    pub op: String,
    pub p2_b1_w05_version: u16,
    pub reflexive: bool,
}

pub fn parse_p2_b1_w05_motherlode_attack_reflexive_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W05MotherlodeAttackReflexiveSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_motherlode_attack_reflexive")?;
    let map = expect_exact_object(node, "p2_b1_w05_motherlode_attack_reflexive", P2_B1_W05_MOTHERLODE_ATTACK_REFLEXIVE_KEYS)?;
    let spec: P2B1W05MotherlodeAttackReflexiveSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w05_motherlode_attack_reflexive` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w05_motherlode_attack_reflexive" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w05_motherlode_attack_reflexive`, got `{}`", spec.op)));
    }
    if spec.energy_cost == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_motherlode_attack_reflexive` field `energy_cost` must be >= 1"));
    }
    if spec.p2_b1_w05_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_motherlode_attack_reflexive` field `p2_b1_w05_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05MotherlodeEtbEnergySpec {
    pub count_filter: String,
    pub op: String,
    pub p2_b1_w05_version: u16,
}

pub fn parse_p2_b1_w05_motherlode_etb_energy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W05MotherlodeEtbEnergySpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_motherlode_etb_energy")?;
    let map = expect_exact_object(node, "p2_b1_w05_motherlode_etb_energy", P2_B1_W05_MOTHERLODE_ETB_ENERGY_KEYS)?;
    let spec: P2B1W05MotherlodeEtbEnergySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w05_motherlode_etb_energy` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w05_motherlode_etb_energy" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w05_motherlode_etb_energy`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.count_filter, "p2_b1_w05_motherlode_etb_energy", "count_filter")?;
    if spec.p2_b1_w05_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_motherlode_etb_energy` field `p2_b1_w05_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05ShaunAttackCopySynthSpec {
    pub add_subtypes: Vec<String>,
    pub add_types: Vec<String>,
    pub op: String,
    pub optional: bool,
    pub p2_b1_w05_version: u16,
    pub remove_supertype: String,
    pub tapped_and_attacking: bool,
}

pub fn parse_p2_b1_w05_shaun_attack_copy_synth_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W05ShaunAttackCopySynthSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_shaun_attack_copy_synth")?;
    let map = expect_exact_object(node, "p2_b1_w05_shaun_attack_copy_synth", P2_B1_W05_SHAUN_ATTACK_COPY_SYNTH_KEYS)?;
    let spec: P2B1W05ShaunAttackCopySynthSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w05_shaun_attack_copy_synth` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w05_shaun_attack_copy_synth" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w05_shaun_attack_copy_synth`, got `{}`", spec.op)));
    }
    if spec.add_subtypes.is_empty() {
        return Err(LoweringError::native("legacy op `p2_b1_w05_shaun_attack_copy_synth` field `add_subtypes` must be non-empty"));
    }
    for entry in &spec.add_subtypes {
        require_non_empty(entry, "p2_b1_w05_shaun_attack_copy_synth", "add_subtypes[]")?;
    }
    if spec.add_types.is_empty() {
        return Err(LoweringError::native("legacy op `p2_b1_w05_shaun_attack_copy_synth` field `add_types` must be non-empty"));
    }
    for entry in &spec.add_types {
        require_non_empty(entry, "p2_b1_w05_shaun_attack_copy_synth", "add_types[]")?;
    }
    if spec.p2_b1_w05_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_shaun_attack_copy_synth` field `p2_b1_w05_version` must be >= 1"));
    }
    require_non_empty(&spec.remove_supertype, "p2_b1_w05_shaun_attack_copy_synth", "remove_supertype")?;
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05ShaunLtbExileSynthsSpec {
    pub destination: String,
    pub op: String,
    pub p2_b1_w05_version: u16,
    pub subtype: String,
    pub tokens_only: bool,
}

pub fn parse_p2_b1_w05_shaun_ltb_exile_synths_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W05ShaunLtbExileSynthsSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_shaun_ltb_exile_synths")?;
    let map = expect_exact_object(node, "p2_b1_w05_shaun_ltb_exile_synths", P2_B1_W05_SHAUN_LTB_EXILE_SYNTHS_KEYS)?;
    let spec: P2B1W05ShaunLtbExileSynthsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w05_shaun_ltb_exile_synths` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w05_shaun_ltb_exile_synths" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w05_shaun_ltb_exile_synths`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.destination, "p2_b1_w05_shaun_ltb_exile_synths", "destination")?;
    if spec.p2_b1_w05_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w05_shaun_ltb_exile_synths` field `p2_b1_w05_version` must be >= 1"));
    }
    require_non_empty(&spec.subtype, "p2_b1_w05_shaun_ltb_exile_synths", "subtype")?;
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W06BrimazBlockCatSoldierTokenSpec {
    pub characteristics: TokenCharacteristicsSpec,
    pub name: String,
    pub op: String,
    pub p2_b1_w06_version: u16,
    pub quantity: u32,
}

pub fn parse_p2_b1_w06_brimaz_block_cat_soldier_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W06BrimazBlockCatSoldierTokenSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w06_brimaz_block_cat_soldier_token")?;
    let map = expect_exact_object(node, "p2_b1_w06_brimaz_block_cat_soldier_token", P2_B1_W06_BRIMAZ_BLOCK_CAT_SOLDIER_TOKEN_KEYS)?;
    let chars_val = map.get("characteristics").ok_or_else(|| LoweringError::native("missing characteristics"))?;
    let _ = expect_exact_object(chars_val, "p2_b1_w06_brimaz_block_cat_soldier_token.characteristics", TOKEN_CHARACTERISTICS_KEYS)?;
    let spec: P2B1W06BrimazBlockCatSoldierTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w06_brimaz_block_cat_soldier_token` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w06_brimaz_block_cat_soldier_token" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w06_brimaz_block_cat_soldier_token`, got `{}`", spec.op)));
    }
    validate_characteristics(&spec.characteristics, "p2_b1_w06_brimaz_block_cat_soldier_token")?;
    require_non_empty(&spec.name, "p2_b1_w06_brimaz_block_cat_soldier_token", "name")?;
    if spec.p2_b1_w06_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w06_brimaz_block_cat_soldier_token` field `p2_b1_w06_version` must be >= 1"));
    }
    if spec.quantity == 0 {
        return Err(LoweringError::native("legacy op `p2_b1_w06_brimaz_block_cat_soldier_token` field `quantity` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W06MirkoEndStepReanimateFinalitySpec {
    pub counter: String,
    pub op: String,
    pub optional: bool,
    pub p2_b1_w06_version: u16,
}

pub fn parse_p2_b1_w06_mirko_end_step_reanimate_finality_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W06MirkoEndStepReanimateFinalitySpec> {
    ensure_schema_v6(schema_version, "p2_b1_w06_mirko_end_step_reanimate_finality")?;
    let map = expect_exact_object(node, "p2_b1_w06_mirko_end_step_reanimate_finality", P2_B1_W06_MIRKO_END_STEP_REANIMATE_FINALITY_KEYS)?;
    let spec: P2B1W06MirkoEndStepReanimateFinalitySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w06_mirko_end_step_reanimate_finality` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w06_mirko_end_step_reanimate_finality" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w06_mirko_end_step_reanimate_finality`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.counter, "p2_b1_w06_mirko_end_step_reanimate_finality", "counter")?;
    if spec.p2_b1_w06_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w06_mirko_end_step_reanimate_finality` field `p2_b1_w06_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W06YaoGuaiEtbDestroyTotalMvXSpec {
    pub max_total_mana_value: String,
    pub op: String,
    pub p2_b1_w06_version: u16,
    pub target_types: Vec<String>,
}

pub fn parse_p2_b1_w06_yao_guai_etb_destroy_total_mv_x_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W06YaoGuaiEtbDestroyTotalMvXSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w06_yao_guai_etb_destroy_total_mv_x")?;
    let map = expect_exact_object(node, "p2_b1_w06_yao_guai_etb_destroy_total_mv_x", P2_B1_W06_YAO_GUAI_ETB_DESTROY_TOTAL_MV_X_KEYS)?;
    let spec: P2B1W06YaoGuaiEtbDestroyTotalMvXSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b1_w06_yao_guai_etb_destroy_total_mv_x` spec: {err}"))
    })?;
    if spec.op != "p2_b1_w06_yao_guai_etb_destroy_total_mv_x" {
        return Err(LoweringError::native(format!("expected op `p2_b1_w06_yao_guai_etb_destroy_total_mv_x`, got `{}`", spec.op)));
    }
    require_non_empty(&spec.max_total_mana_value, "p2_b1_w06_yao_guai_etb_destroy_total_mv_x", "max_total_mana_value")?;
    if spec.p2_b1_w06_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b1_w06_yao_guai_etb_destroy_total_mv_x` field `p2_b1_w06_version` must be >= 1"));
    }
    if spec.target_types.is_empty() {
        return Err(LoweringError::native("legacy op `p2_b1_w06_yao_guai_etb_destroy_total_mv_x` field `target_types` must be non-empty"));
    }
    for entry in &spec.target_types {
        require_non_empty(entry, "p2_b1_w06_yao_guai_etb_destroy_total_mv_x", "target_types[]")?;
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B201MrHouseRollDiceSpec {
    pub op: String,
    pub p2_b2_01_version: u16,
}

pub fn parse_p2_b2_01_mr_house_roll_dice_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B201MrHouseRollDiceSpec> {
    ensure_schema_v6(schema_version, "p2_b2_01_mr_house_roll_dice")?;
    let map = expect_exact_object(node, "p2_b2_01_mr_house_roll_dice", P2_B2_01_MR_HOUSE_ROLL_DICE_KEYS)?;
    let spec: P2B201MrHouseRollDiceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_01_mr_house_roll_dice` spec: {err}"))
    })?;
    if spec.op != "p2_b2_01_mr_house_roll_dice" {
        return Err(LoweringError::native(format!("expected op `p2_b2_01_mr_house_roll_dice`, got `{}`", spec.op)));
    }
    if spec.p2_b2_01_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_01_mr_house_roll_dice` field `p2_b2_01_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B201MrHouseRollTriggerSpec {
    pub op: String,
    pub p2_b2_01_version: u16,
}

pub fn parse_p2_b2_01_mr_house_roll_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B201MrHouseRollTriggerSpec> {
    ensure_schema_v6(schema_version, "p2_b2_01_mr_house_roll_trigger")?;
    let map = expect_exact_object(node, "p2_b2_01_mr_house_roll_trigger", P2_B2_01_MR_HOUSE_ROLL_TRIGGER_KEYS)?;
    let spec: P2B201MrHouseRollTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_01_mr_house_roll_trigger` spec: {err}"))
    })?;
    if spec.op != "p2_b2_01_mr_house_roll_trigger" {
        return Err(LoweringError::native(format!("expected op `p2_b2_01_mr_house_roll_trigger`, got `{}`", spec.op)));
    }
    if spec.p2_b2_01_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_01_mr_house_roll_trigger` field `p2_b2_01_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B201TaggerdyBattalionEntrySpec {
    pub op: String,
    pub p2_b2_01_version: u16,
}

pub fn parse_p2_b2_01_taggerdy_battalion_entry_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B201TaggerdyBattalionEntrySpec> {
    ensure_schema_v6(schema_version, "p2_b2_01_taggerdy_battalion_entry")?;
    let map = expect_exact_object(node, "p2_b2_01_taggerdy_battalion_entry", P2_B2_01_TAGGERDY_BATTALION_ENTRY_KEYS)?;
    let spec: P2B201TaggerdyBattalionEntrySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_01_taggerdy_battalion_entry` spec: {err}"))
    })?;
    if spec.op != "p2_b2_01_taggerdy_battalion_entry" {
        return Err(LoweringError::native(format!("expected op `p2_b2_01_taggerdy_battalion_entry`, got `{}`", spec.op)));
    }
    if spec.p2_b2_01_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_01_taggerdy_battalion_entry` field `p2_b2_01_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B202MedKitActivateSpec {
    pub op: String,
    pub p2_b2_02_version: u16,
}

pub fn parse_p2_b2_02_med_kit_activate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B202MedKitActivateSpec> {
    ensure_schema_v6(schema_version, "p2_b2_02_med_kit_activate")?;
    let map = expect_exact_object(node, "p2_b2_02_med_kit_activate", P2_B2_02_MED_KIT_ACTIVATE_KEYS)?;
    let spec: P2B202MedKitActivateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_02_med_kit_activate` spec: {err}"))
    })?;
    if spec.op != "p2_b2_02_med_kit_activate" {
        return Err(LoweringError::native(format!("expected op `p2_b2_02_med_kit_activate`, got `{}`", spec.op)));
    }
    if spec.p2_b2_02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_02_med_kit_activate` field `p2_b2_02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B202NiptonLotterySpec {
    pub op: String,
    pub p2_b2_02_version: u16,
}

pub fn parse_p2_b2_02_nipton_lottery_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B202NiptonLotterySpec> {
    ensure_schema_v6(schema_version, "p2_b2_02_nipton_lottery")?;
    let map = expect_exact_object(node, "p2_b2_02_nipton_lottery", P2_B2_02_NIPTON_LOTTERY_KEYS)?;
    let spec: P2B202NiptonLotterySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_02_nipton_lottery` spec: {err}"))
    })?;
    if spec.op != "p2_b2_02_nipton_lottery" {
        return Err(LoweringError::native(format!("expected op `p2_b2_02_nipton_lottery`, got `{}`", spec.op)));
    }
    if spec.p2_b2_02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_02_nipton_lottery` field `p2_b2_02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B202ThreeDogAttackSpec {
    pub op: String,
    pub p2_b2_02_version: u16,
}

pub fn parse_p2_b2_02_three_dog_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B202ThreeDogAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b2_02_three_dog_attack")?;
    let map = expect_exact_object(node, "p2_b2_02_three_dog_attack", P2_B2_02_THREE_DOG_ATTACK_KEYS)?;
    let spec: P2B202ThreeDogAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid `p2_b2_02_three_dog_attack` spec: {err}"))
    })?;
    if spec.op != "p2_b2_02_three_dog_attack" {
        return Err(LoweringError::native(format!("expected op `p2_b2_02_three_dog_attack`, got `{}`", spec.op)));
    }
    if spec.p2_b2_02_version < 1 {
        return Err(LoweringError::native("legacy op `p2_b2_02_three_dog_attack` field `p2_b2_02_version` must be >= 1"));
    }
    let _ = map;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Dispatch Enum & Entrypoint
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum P2LegacyASpec {
    P2B460RuhanOfTheFomori(P2B460RuhanOfTheFomoriSpec),
    P2B113DuskLegionSergeantGrantPersist(P2B113DuskLegionSergeantGrantPersistSpec),
    P2B113PaladinDanseIndestructible(P2B113PaladinDanseIndestructibleSpec),
    P2B113TangletroveKelpAnimateClues(P2B113TangletroveKelpAnimateCluesSpec),
    P2B114CybershipCombatDamageCybermen(P2B114CybershipCombatDamageCybermenSpec),
    P2B114PrydwenKnightToken(P2B114PrydwenKnightTokenSpec),
    P2B114SteamboatAttackProcessExiled(P2B114SteamboatAttackProcessExiledSpec),
    P2B114SteamboatEtbExile(P2B114SteamboatEtbExileSpec),
    P2B115PlasmaCasterCoinExileOrDamage(P2B115PlasmaCasterCoinExileOrDamageSpec),
    P2B115RexCombatDamageMillEnergy(P2B115RexCombatDamageMillEnergySpec),
    P2B115RexExileWithBrainCounter(P2B115RexExileWithBrainCounterSpec),
    P2B115SynthAttackExileEnergyOrPlay(P2B115SynthAttackExileEnergyOrPlaySpec),
    P2B117NukaNukeArmRadWatch(P2B117NukaNukeArmRadWatchSpec),
    P2B117T45UpkeepPayEnergy(P2B117T45UpkeepPayEnergySpec),
    P2B118BoltbenderRetargetAnyNumber(P2B118BoltbenderRetargetAnyNumberSpec),
    P2B118ExperimentTwelvePowerCounters(P2B118ExperimentTwelvePowerCountersSpec),
    P2B118PrintlifterOozeToken(P2B118PrintlifterOozeTokenSpec),
    P2B119LockerGrantEscape(P2B119LockerGrantEscapeSpec),
    P2B124LonisSacXCluesRevealPut(P2B124LonisSacXCluesRevealPutSpec),
    P2B124SereneSleuthCombatInvestigateUngoad(P2B124SereneSleuthCombatInvestigateUngoadSpec),
    P2B125LuckBobbleheadRoll(P2B125LuckBobbleheadRollSpec),
    P2B125PerceptionBobbleheadLookCast(P2B125PerceptionBobbleheadLookCastSpec),
    P2B1W02BreechesPirateImpulse(P2B1W02BreechesPirateImpulseSpec),
    P2B1W02FathomFleetCaptainAttack(P2B1W02FathomFleetCaptainAttackSpec),
    P2B1W02HavocEaterEtb(P2B1W02HavocEaterEtbSpec),
    P2B1W02ZaraAttack(P2B1W02ZaraAttackSpec),
    P2B1W05AdmiralBrassReanimatePirate(P2B1W05AdmiralBrassReanimatePirateSpec),
    P2B1W05MotherlodeAttackReflexive(P2B1W05MotherlodeAttackReflexiveSpec),
    P2B1W05MotherlodeEtbEnergy(P2B1W05MotherlodeEtbEnergySpec),
    P2B1W05ShaunAttackCopySynth(P2B1W05ShaunAttackCopySynthSpec),
    P2B1W05ShaunLtbExileSynths(P2B1W05ShaunLtbExileSynthsSpec),
    P2B1W06BrimazBlockCatSoldierToken(P2B1W06BrimazBlockCatSoldierTokenSpec),
    P2B1W06MirkoEndStepReanimateFinality(P2B1W06MirkoEndStepReanimateFinalitySpec),
    P2B1W06YaoGuaiEtbDestroyTotalMvX(P2B1W06YaoGuaiEtbDestroyTotalMvXSpec),
    P2B201MrHouseRollDice(P2B201MrHouseRollDiceSpec),
    P2B201MrHouseRollTrigger(P2B201MrHouseRollTriggerSpec),
    P2B201TaggerdyBattalionEntry(P2B201TaggerdyBattalionEntrySpec),
    P2B202MedKitActivate(P2B202MedKitActivateSpec),
    P2B202NiptonLottery(P2B202NiptonLotterySpec),
    P2B202ThreeDogAttack(P2B202ThreeDogAttackSpec),
}

impl P2LegacyASpec {
    pub fn shared_mechanic_family(&self) -> SharedMechanicFamily {
        match self {
            Self::P2B460RuhanOfTheFomori(_) => SharedMechanicFamily::AttackTargetRandomization,
            Self::P2B113DuskLegionSergeantGrantPersist(_) => SharedMechanicFamily::KeywordGrant,
            Self::P2B113PaladinDanseIndestructible(_) => SharedMechanicFamily::KeywordGrant,
            Self::P2B113TangletroveKelpAnimateClues(_) => SharedMechanicFamily::PermanentAnimation,
            Self::P2B114CybershipCombatDamageCybermen(_) => SharedMechanicFamily::CombatDamageTokenOrCounter,
            Self::P2B114PrydwenKnightToken(_) => SharedMechanicFamily::TokenCreation,
            Self::P2B114SteamboatAttackProcessExiled(_) => SharedMechanicFamily::ExileLinkedBatch,
            Self::P2B114SteamboatEtbExile(_) => SharedMechanicFamily::ExileLinkedBatch,
            Self::P2B115PlasmaCasterCoinExileOrDamage(_) => SharedMechanicFamily::CoinFlipBranch,
            Self::P2B115RexCombatDamageMillEnergy(_) => SharedMechanicFamily::MillAndEnergyGain,
            Self::P2B115RexExileWithBrainCounter(_) => SharedMechanicFamily::ExileWithCounterMarker,
            Self::P2B115SynthAttackExileEnergyOrPlay(_) => SharedMechanicFamily::ImpulseExileOrResource,
            Self::P2B117NukaNukeArmRadWatch(_) => SharedMechanicFamily::EquipmentResourceTrigger,
            Self::P2B117T45UpkeepPayEnergy(_) => SharedMechanicFamily::EquipmentResourceTrigger,
            Self::P2B118BoltbenderRetargetAnyNumber(_) => SharedMechanicFamily::SpellOrAbilityRetarget,
            Self::P2B118ExperimentTwelvePowerCounters(_) => SharedMechanicFamily::PowerScalingCounters,
            Self::P2B118PrintlifterOozeToken(_) => SharedMechanicFamily::TokenCreation,
            Self::P2B119LockerGrantEscape(_) => SharedMechanicFamily::GraveyardEscapeGrant,
            Self::P2B124LonisSacXCluesRevealPut(_) => SharedMechanicFamily::SacrificeTokensRevealPermanent,
            Self::P2B124SereneSleuthCombatInvestigateUngoad(_) => SharedMechanicFamily::InvestigateAndUngoad,
            Self::P2B125LuckBobbleheadRoll(_) => SharedMechanicFamily::DieRollResolution,
            Self::P2B125PerceptionBobbleheadLookCast(_) => SharedMechanicFamily::LibraryLookAndCast,
            Self::P2B1W02BreechesPirateImpulse(_) => SharedMechanicFamily::ImpulseExileOrResource,
            Self::P2B1W02FathomFleetCaptainAttack(_) => SharedMechanicFamily::AttackTokenOrCopy,
            Self::P2B1W02HavocEaterEtb(_) => SharedMechanicFamily::EtbDynamicStatOrResource,
            Self::P2B1W02ZaraAttack(_) => SharedMechanicFamily::AttackTokenOrCopy,
            Self::P2B1W05AdmiralBrassReanimatePirate(_) => SharedMechanicFamily::GraveyardReanimateWithCounter,
            Self::P2B1W05MotherlodeAttackReflexive(_) => SharedMechanicFamily::ReflexiveEnergyPayment,
            Self::P2B1W05MotherlodeEtbEnergy(_) => SharedMechanicFamily::EtbDynamicStatOrResource,
            Self::P2B1W05ShaunAttackCopySynth(_) => SharedMechanicFamily::AttackTokenOrCopy,
            Self::P2B1W05ShaunLtbExileSynths(_) => SharedMechanicFamily::ExileLinkedBatch,
            Self::P2B1W06BrimazBlockCatSoldierToken(_) => SharedMechanicFamily::TokenCreation,
            Self::P2B1W06MirkoEndStepReanimateFinality(_) => SharedMechanicFamily::GraveyardReanimateWithCounter,
            Self::P2B1W06YaoGuaiEtbDestroyTotalMvX(_) => SharedMechanicFamily::TotalManaValueRemoval,
            Self::P2B201MrHouseRollDice(_) => SharedMechanicFamily::DieRollResolution,
            Self::P2B201MrHouseRollTrigger(_) => SharedMechanicFamily::DieRollResolution,
            Self::P2B201TaggerdyBattalionEntry(_) => SharedMechanicFamily::EtbDynamicStatOrResource,
            Self::P2B202MedKitActivate(_) => SharedMechanicFamily::ActivatedLifeAndCounterReset,
            Self::P2B202NiptonLottery(_) => SharedMechanicFamily::MassExileAndRandomReturn,
            Self::P2B202ThreeDogAttack(_) => SharedMechanicFamily::AuraCopyDistribution,
        }
    }
}

pub fn parse_p2_legacy_a_spec(schema_version: u16, node: &Value) -> LoweringResult<P2LegacyASpec> {
    ensure_schema_v6(schema_version, "p2_legacy_a")?;
    let op = node
        .as_object()
        .and_then(|map| map.get("op"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("legacy op payload missing string `op`"))?;
    match op {
        "p2_b4_60_ruhan_of_the_fomori" => Ok(P2LegacyASpec::P2B460RuhanOfTheFomori(parse_p2_b4_60_ruhan_of_the_fomori_spec(schema_version, node)?)),
        "p2_b1_13_dusk_legion_sergeant_grant_persist" => Ok(P2LegacyASpec::P2B113DuskLegionSergeantGrantPersist(parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(schema_version, node)?)),
        "p2_b1_13_paladin_danse_indestructible" => Ok(P2LegacyASpec::P2B113PaladinDanseIndestructible(parse_p2_b1_13_paladin_danse_indestructible_spec(schema_version, node)?)),
        "p2_b1_13_tangletrove_kelp_animate_clues" => Ok(P2LegacyASpec::P2B113TangletroveKelpAnimateClues(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(schema_version, node)?)),
        "p2_b1_14_cybership_combat_damage_cybermen" => Ok(P2LegacyASpec::P2B114CybershipCombatDamageCybermen(parse_p2_b1_14_cybership_combat_damage_cybermen_spec(schema_version, node)?)),
        "p2_b1_14_prydwen_knight_token" => Ok(P2LegacyASpec::P2B114PrydwenKnightToken(parse_p2_b1_14_prydwen_knight_token_spec(schema_version, node)?)),
        "p2_b1_14_steamboat_attack_process_exiled" => Ok(P2LegacyASpec::P2B114SteamboatAttackProcessExiled(parse_p2_b1_14_steamboat_attack_process_exiled_spec(schema_version, node)?)),
        "p2_b1_14_steamboat_etb_exile" => Ok(P2LegacyASpec::P2B114SteamboatEtbExile(parse_p2_b1_14_steamboat_etb_exile_spec(schema_version, node)?)),
        "p2_b1_15_plasma_caster_coin_exile_or_damage" => Ok(P2LegacyASpec::P2B115PlasmaCasterCoinExileOrDamage(parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(schema_version, node)?)),
        "p2_b1_15_rex_combat_damage_mill_energy" => Ok(P2LegacyASpec::P2B115RexCombatDamageMillEnergy(parse_p2_b1_15_rex_combat_damage_mill_energy_spec(schema_version, node)?)),
        "p2_b1_15_rex_exile_with_brain_counter" => Ok(P2LegacyASpec::P2B115RexExileWithBrainCounter(parse_p2_b1_15_rex_exile_with_brain_counter_spec(schema_version, node)?)),
        "p2_b1_15_synth_attack_exile_energy_or_play" => Ok(P2LegacyASpec::P2B115SynthAttackExileEnergyOrPlay(parse_p2_b1_15_synth_attack_exile_energy_or_play_spec(schema_version, node)?)),
        "p2_b1_17_nuka_nuke_arm_rad_watch" => Ok(P2LegacyASpec::P2B117NukaNukeArmRadWatch(parse_p2_b1_17_nuka_nuke_arm_rad_watch_spec(schema_version, node)?)),
        "p2_b1_17_t45_upkeep_pay_energy" => Ok(P2LegacyASpec::P2B117T45UpkeepPayEnergy(parse_p2_b1_17_t45_upkeep_pay_energy_spec(schema_version, node)?)),
        "p2_b1_18_boltbender_retarget_any_number" => Ok(P2LegacyASpec::P2B118BoltbenderRetargetAnyNumber(parse_p2_b1_18_boltbender_retarget_any_number_spec(schema_version, node)?)),
        "p2_b1_18_experiment_twelve_power_counters" => Ok(P2LegacyASpec::P2B118ExperimentTwelvePowerCounters(parse_p2_b1_18_experiment_twelve_power_counters_spec(schema_version, node)?)),
        "p2_b1_18_printlifter_ooze_token" => Ok(P2LegacyASpec::P2B118PrintlifterOozeToken(parse_p2_b1_18_printlifter_ooze_token_spec(schema_version, node)?)),
        "p2_b1_19_locker_grant_escape" => Ok(P2LegacyASpec::P2B119LockerGrantEscape(parse_p2_b1_19_locker_grant_escape_spec(schema_version, node)?)),
        "p2_b1_24_lonis_sac_x_clues_reveal_put" => Ok(P2LegacyASpec::P2B124LonisSacXCluesRevealPut(parse_p2_b1_24_lonis_sac_x_clues_reveal_put_spec(schema_version, node)?)),
        "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => Ok(P2LegacyASpec::P2B124SereneSleuthCombatInvestigateUngoad(parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(schema_version, node)?)),
        "p2_b1_25_luck_bobblehead_roll" => Ok(P2LegacyASpec::P2B125LuckBobbleheadRoll(parse_p2_b1_25_luck_bobblehead_roll_spec(schema_version, node)?)),
        "p2_b1_25_perception_bobblehead_look_cast" => Ok(P2LegacyASpec::P2B125PerceptionBobbleheadLookCast(parse_p2_b1_25_perception_bobblehead_look_cast_spec(schema_version, node)?)),
        "p2_b1_w02_breeches_pirate_impulse" => Ok(P2LegacyASpec::P2B1W02BreechesPirateImpulse(parse_p2_b1_w02_breeches_pirate_impulse_spec(schema_version, node)?)),
        "p2_b1_w02_fathom_fleet_captain_attack" => Ok(P2LegacyASpec::P2B1W02FathomFleetCaptainAttack(parse_p2_b1_w02_fathom_fleet_captain_attack_spec(schema_version, node)?)),
        "p2_b1_w02_havoc_eater_etb" => Ok(P2LegacyASpec::P2B1W02HavocEaterEtb(parse_p2_b1_w02_havoc_eater_etb_spec(schema_version, node)?)),
        "p2_b1_w02_zara_attack" => Ok(P2LegacyASpec::P2B1W02ZaraAttack(parse_p2_b1_w02_zara_attack_spec(schema_version, node)?)),
        "p2_b1_w05_admiral_brass_reanimate_pirate" => Ok(P2LegacyASpec::P2B1W05AdmiralBrassReanimatePirate(parse_p2_b1_w05_admiral_brass_reanimate_pirate_spec(schema_version, node)?)),
        "p2_b1_w05_motherlode_attack_reflexive" => Ok(P2LegacyASpec::P2B1W05MotherlodeAttackReflexive(parse_p2_b1_w05_motherlode_attack_reflexive_spec(schema_version, node)?)),
        "p2_b1_w05_motherlode_etb_energy" => Ok(P2LegacyASpec::P2B1W05MotherlodeEtbEnergy(parse_p2_b1_w05_motherlode_etb_energy_spec(schema_version, node)?)),
        "p2_b1_w05_shaun_attack_copy_synth" => Ok(P2LegacyASpec::P2B1W05ShaunAttackCopySynth(parse_p2_b1_w05_shaun_attack_copy_synth_spec(schema_version, node)?)),
        "p2_b1_w05_shaun_ltb_exile_synths" => Ok(P2LegacyASpec::P2B1W05ShaunLtbExileSynths(parse_p2_b1_w05_shaun_ltb_exile_synths_spec(schema_version, node)?)),
        "p2_b1_w06_brimaz_block_cat_soldier_token" => Ok(P2LegacyASpec::P2B1W06BrimazBlockCatSoldierToken(parse_p2_b1_w06_brimaz_block_cat_soldier_token_spec(schema_version, node)?)),
        "p2_b1_w06_mirko_end_step_reanimate_finality" => Ok(P2LegacyASpec::P2B1W06MirkoEndStepReanimateFinality(parse_p2_b1_w06_mirko_end_step_reanimate_finality_spec(schema_version, node)?)),
        "p2_b1_w06_yao_guai_etb_destroy_total_mv_x" => Ok(P2LegacyASpec::P2B1W06YaoGuaiEtbDestroyTotalMvX(parse_p2_b1_w06_yao_guai_etb_destroy_total_mv_x_spec(schema_version, node)?)),
        "p2_b2_01_mr_house_roll_dice" => Ok(P2LegacyASpec::P2B201MrHouseRollDice(parse_p2_b2_01_mr_house_roll_dice_spec(schema_version, node)?)),
        "p2_b2_01_mr_house_roll_trigger" => Ok(P2LegacyASpec::P2B201MrHouseRollTrigger(parse_p2_b2_01_mr_house_roll_trigger_spec(schema_version, node)?)),
        "p2_b2_01_taggerdy_battalion_entry" => Ok(P2LegacyASpec::P2B201TaggerdyBattalionEntry(parse_p2_b2_01_taggerdy_battalion_entry_spec(schema_version, node)?)),
        "p2_b2_02_med_kit_activate" => Ok(P2LegacyASpec::P2B202MedKitActivate(parse_p2_b2_02_med_kit_activate_spec(schema_version, node)?)),
        "p2_b2_02_nipton_lottery" => Ok(P2LegacyASpec::P2B202NiptonLottery(parse_p2_b2_02_nipton_lottery_spec(schema_version, node)?)),
        "p2_b2_02_three_dog_attack" => Ok(P2LegacyASpec::P2B202ThreeDogAttack(parse_p2_b2_02_three_dog_attack_spec(schema_version, node)?)),
        other => Err(LoweringError::native(format!("unsupported p2_legacy_a op `{other}`"))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 Focused Tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_six() {
        let node = json!({"op": "p2_b4_60_ruhan_of_the_fomori", "p2_b4_60_version": 1, "player": "$controller"});
        assert!(parse_p2_b4_60_ruhan_of_the_fomori_spec(5, &node).is_err());
        assert!(parse_p2_legacy_a_spec(0, &node).is_err());
        assert!(parse_p2_b4_60_ruhan_of_the_fomori_spec(6, &node).is_ok());
    }

    #[test]
    fn rejects_extra_and_missing_keys() {
        let extra = json!({"op": "p2_b1_13_dusk_legion_sergeant_grant_persist", "p2_b1_13_version": 1, "keyword": "Persist", "extra": true});
        assert!(parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(6, &extra).is_err());
        let missing = json!({"op": "p2_b1_13_dusk_legion_sergeant_grant_persist", "p2_b1_13_version": 1});
        assert!(parse_p2_b1_13_dusk_legion_sergeant_grant_persist_spec(6, &missing).is_err());
    }

    #[test]
    fn serde_denies_unknown_fields_on_specs_and_nested() {
        let bad_spec = json!({"op": "p2_b1_14_steamboat_attack_process_exiled", "p2_b1_14_version": 1, "rogue": 1});
        assert!(serde_json::from_value::<P2B114SteamboatAttackProcessExiledSpec>(bad_spec).is_err());
        let bad_chars = json!({"colors": ["W"], "keywords": [], "power": "1", "toughness": "1", "type_line": "Token", "extra": 0});
        assert!(serde_json::from_value::<TokenCharacteristicsSpec>(bad_chars).is_err());
        let bad_eq = json!({"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 1, "extra": 0});
        assert!(serde_json::from_value::<EquippedAttachmentRefSpec>(bad_eq).is_err());
    }

    #[test]
    fn parses_b4_and_b1_13_to_14_specs() {
        let node_p2_b4_60_ruhan_of_the_fomori = json!({"op": "p2_b4_60_ruhan_of_the_fomori", "p2_b4_60_version": 1, "player": "$controller"});
        let parsed_p2_b4_60_ruhan_of_the_fomori = parse_p2_legacy_a_spec(6, &node_p2_b4_60_ruhan_of_the_fomori).expect("parse p2_b4_60_ruhan_of_the_fomori");
        assert_eq!(parsed_p2_b4_60_ruhan_of_the_fomori.shared_mechanic_family(), SharedMechanicFamily::AttackTargetRandomization);
        let node_p2_b1_13_dusk_legion_sergeant_grant_persist = json!({"keyword": "Persist", "op": "p2_b1_13_dusk_legion_sergeant_grant_persist", "p2_b1_13_version": 1});
        let parsed_p2_b1_13_dusk_legion_sergeant_grant_persist = parse_p2_legacy_a_spec(6, &node_p2_b1_13_dusk_legion_sergeant_grant_persist).expect("parse p2_b1_13_dusk_legion_sergeant_grant_persist");
        assert_eq!(parsed_p2_b1_13_dusk_legion_sergeant_grant_persist.shared_mechanic_family(), SharedMechanicFamily::KeywordGrant);
        let node_p2_b1_13_paladin_danse_indestructible = json!({"keyword": "Indestructible", "op": "p2_b1_13_paladin_danse_indestructible", "p2_b1_13_version": 1});
        let parsed_p2_b1_13_paladin_danse_indestructible = parse_p2_legacy_a_spec(6, &node_p2_b1_13_paladin_danse_indestructible).expect("parse p2_b1_13_paladin_danse_indestructible");
        assert_eq!(parsed_p2_b1_13_paladin_danse_indestructible.shared_mechanic_family(), SharedMechanicFamily::KeywordGrant);
        let node_p2_b1_13_tangletrove_kelp_animate_clues = json!({"add_card_types": ["Creature"], "add_subtypes": ["Plant"], "op": "p2_b1_13_tangletrove_kelp_animate_clues", "p2_b1_13_version": 1, "power": 6, "toughness": 6});
        let parsed_p2_b1_13_tangletrove_kelp_animate_clues = parse_p2_legacy_a_spec(6, &node_p2_b1_13_tangletrove_kelp_animate_clues).expect("parse p2_b1_13_tangletrove_kelp_animate_clues");
        assert_eq!(parsed_p2_b1_13_tangletrove_kelp_animate_clues.shared_mechanic_family(), SharedMechanicFamily::PermanentAnimation);
        let node_p2_b1_14_cybership_combat_damage_cybermen = json!({"count": 2, "op": "p2_b1_14_cybership_combat_damage_cybermen", "p2_b1_14_version": 1});
        let parsed_p2_b1_14_cybership_combat_damage_cybermen = parse_p2_legacy_a_spec(6, &node_p2_b1_14_cybership_combat_damage_cybermen).expect("parse p2_b1_14_cybership_combat_damage_cybermen");
        assert_eq!(parsed_p2_b1_14_cybership_combat_damage_cybermen.shared_mechanic_family(), SharedMechanicFamily::CombatDamageTokenOrCounter);
        let node_p2_b1_14_prydwen_knight_token = json!({"characteristics": {"colors": ["W"], "keywords": [], "power": "2", "toughness": "2", "type_line": "Token Creature \u{2014} Human Knight"}, "name": "Human Knight Token", "op": "p2_b1_14_prydwen_knight_token", "p2_b1_14_version": 1, "quantity": 1});
        let parsed_p2_b1_14_prydwen_knight_token = parse_p2_legacy_a_spec(6, &node_p2_b1_14_prydwen_knight_token).expect("parse p2_b1_14_prydwen_knight_token");
        assert_eq!(parsed_p2_b1_14_prydwen_knight_token.shared_mechanic_family(), SharedMechanicFamily::TokenCreation);
        let node_p2_b1_14_steamboat_attack_process_exiled = json!({"op": "p2_b1_14_steamboat_attack_process_exiled", "p2_b1_14_version": 1});
        let parsed_p2_b1_14_steamboat_attack_process_exiled = parse_p2_legacy_a_spec(6, &node_p2_b1_14_steamboat_attack_process_exiled).expect("parse p2_b1_14_steamboat_attack_process_exiled");
        assert_eq!(parsed_p2_b1_14_steamboat_attack_process_exiled.shared_mechanic_family(), SharedMechanicFamily::ExileLinkedBatch);
        let node_p2_b1_14_steamboat_etb_exile = json!({"max_per_player": 2, "op": "p2_b1_14_steamboat_etb_exile", "p2_b1_14_version": 1});
        let parsed_p2_b1_14_steamboat_etb_exile = parse_p2_legacy_a_spec(6, &node_p2_b1_14_steamboat_etb_exile).expect("parse p2_b1_14_steamboat_etb_exile");
        assert_eq!(parsed_p2_b1_14_steamboat_etb_exile.shared_mechanic_family(), SharedMechanicFamily::ExileLinkedBatch);
    }

    #[test]
    fn parses_b1_15_to_18_specs() {
        let node_p2_b1_15_plasma_caster_coin_exile_or_damage = json!({"op": "p2_b1_15_plasma_caster_coin_exile_or_damage", "p2_b1_15_version": 1});
        let parsed_p2_b1_15_plasma_caster_coin_exile_or_damage = parse_p2_legacy_a_spec(6, &node_p2_b1_15_plasma_caster_coin_exile_or_damage).expect("parse p2_b1_15_plasma_caster_coin_exile_or_damage");
        assert_eq!(parsed_p2_b1_15_plasma_caster_coin_exile_or_damage.shared_mechanic_family(), SharedMechanicFamily::CoinFlipBranch);
        let node_p2_b1_15_rex_combat_damage_mill_energy = json!({"energy": 2, "mill": 2, "op": "p2_b1_15_rex_combat_damage_mill_energy", "p2_b1_15_version": 1});
        let parsed_p2_b1_15_rex_combat_damage_mill_energy = parse_p2_legacy_a_spec(6, &node_p2_b1_15_rex_combat_damage_mill_energy).expect("parse p2_b1_15_rex_combat_damage_mill_energy");
        assert_eq!(parsed_p2_b1_15_rex_combat_damage_mill_energy.shared_mechanic_family(), SharedMechanicFamily::MillAndEnergyGain);
        let node_p2_b1_15_rex_exile_with_brain_counter = json!({"counter": "brain", "op": "p2_b1_15_rex_exile_with_brain_counter", "p2_b1_15_version": 1});
        let parsed_p2_b1_15_rex_exile_with_brain_counter = parse_p2_legacy_a_spec(6, &node_p2_b1_15_rex_exile_with_brain_counter).expect("parse p2_b1_15_rex_exile_with_brain_counter");
        assert_eq!(parsed_p2_b1_15_rex_exile_with_brain_counter.shared_mechanic_family(), SharedMechanicFamily::ExileWithCounterMarker);
        let node_p2_b1_15_synth_attack_exile_energy_or_play = json!({"energy": 2, "op": "p2_b1_15_synth_attack_exile_energy_or_play", "p2_b1_15_version": 1});
        let parsed_p2_b1_15_synth_attack_exile_energy_or_play = parse_p2_legacy_a_spec(6, &node_p2_b1_15_synth_attack_exile_energy_or_play).expect("parse p2_b1_15_synth_attack_exile_energy_or_play");
        assert_eq!(parsed_p2_b1_15_synth_attack_exile_energy_or_play.shared_mechanic_family(), SharedMechanicFamily::ImpulseExileOrResource);
        let node_p2_b1_17_nuka_nuke_arm_rad_watch = json!({"equipped": {"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 1}, "op": "p2_b1_17_nuka_nuke_arm_rad_watch", "p2_b1_17_version": 1, "rad_amount": 2});
        let parsed_p2_b1_17_nuka_nuke_arm_rad_watch = parse_p2_legacy_a_spec(6, &node_p2_b1_17_nuka_nuke_arm_rad_watch).expect("parse p2_b1_17_nuka_nuke_arm_rad_watch");
        assert_eq!(parsed_p2_b1_17_nuka_nuke_arm_rad_watch.shared_mechanic_family(), SharedMechanicFamily::EquipmentResourceTrigger);
        let node_p2_b1_17_t45_upkeep_pay_energy = json!({"equipped": {"kind": "source_attachment", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 2}, "op": "p2_b1_17_t45_upkeep_pay_energy", "p2_b1_17_version": 1});
        let parsed_p2_b1_17_t45_upkeep_pay_energy = parse_p2_legacy_a_spec(6, &node_p2_b1_17_t45_upkeep_pay_energy).expect("parse p2_b1_17_t45_upkeep_pay_energy");
        assert_eq!(parsed_p2_b1_17_t45_upkeep_pay_energy.shared_mechanic_family(), SharedMechanicFamily::EquipmentResourceTrigger);
        let node_p2_b1_18_boltbender_retarget_any_number = json!({"op": "p2_b1_18_boltbender_retarget_any_number", "p2_b1_18_version": 1});
        let parsed_p2_b1_18_boltbender_retarget_any_number = parse_p2_legacy_a_spec(6, &node_p2_b1_18_boltbender_retarget_any_number).expect("parse p2_b1_18_boltbender_retarget_any_number");
        assert_eq!(parsed_p2_b1_18_boltbender_retarget_any_number.shared_mechanic_family(), SharedMechanicFamily::SpellOrAbilityRetarget);
        let node_p2_b1_18_experiment_twelve_power_counters = json!({"counter": "+1/+1", "op": "p2_b1_18_experiment_twelve_power_counters", "p2_b1_18_version": 1});
        let parsed_p2_b1_18_experiment_twelve_power_counters = parse_p2_legacy_a_spec(6, &node_p2_b1_18_experiment_twelve_power_counters).expect("parse p2_b1_18_experiment_twelve_power_counters");
        assert_eq!(parsed_p2_b1_18_experiment_twelve_power_counters.shared_mechanic_family(), SharedMechanicFamily::PowerScalingCounters);
        let node_p2_b1_18_printlifter_ooze_token = json!({"characteristics": {"colors": ["G"], "keywords": ["Trample"], "power": "0", "toughness": "0", "type_line": "Token Creature \u{2014} Ooze"}, "counter": "+1/+1", "name": "Ooze Token", "op": "p2_b1_18_printlifter_ooze_token", "p2_b1_18_version": 1, "quantity": 1});
        let parsed_p2_b1_18_printlifter_ooze_token = parse_p2_legacy_a_spec(6, &node_p2_b1_18_printlifter_ooze_token).expect("parse p2_b1_18_printlifter_ooze_token");
        assert_eq!(parsed_p2_b1_18_printlifter_ooze_token.shared_mechanic_family(), SharedMechanicFamily::TokenCreation);
    }

    #[test]
    fn parses_b1_19_to_w02_specs() {
        let node_p2_b1_19_locker_grant_escape = json!({"exile_count": 4, "mana_cost": "{3}{B}", "op": "p2_b1_19_locker_grant_escape", "p2_b1_19_version": 1});
        let parsed_p2_b1_19_locker_grant_escape = parse_p2_legacy_a_spec(6, &node_p2_b1_19_locker_grant_escape).expect("parse p2_b1_19_locker_grant_escape");
        assert_eq!(parsed_p2_b1_19_locker_grant_escape.shared_mechanic_family(), SharedMechanicFamily::GraveyardEscapeGrant);
        let node_p2_b1_24_lonis_sac_x_clues_reveal_put = json!({"op": "p2_b1_24_lonis_sac_x_clues_reveal_put", "p2_b1_24_version": 1});
        let parsed_p2_b1_24_lonis_sac_x_clues_reveal_put = parse_p2_legacy_a_spec(6, &node_p2_b1_24_lonis_sac_x_clues_reveal_put).expect("parse p2_b1_24_lonis_sac_x_clues_reveal_put");
        assert_eq!(parsed_p2_b1_24_lonis_sac_x_clues_reveal_put.shared_mechanic_family(), SharedMechanicFamily::SacrificeTokensRevealPermanent);
        let node_p2_b1_24_serene_sleuth_combat_investigate_ungoad = json!({"op": "p2_b1_24_serene_sleuth_combat_investigate_ungoad", "p2_b1_24_version": 1});
        let parsed_p2_b1_24_serene_sleuth_combat_investigate_ungoad = parse_p2_legacy_a_spec(6, &node_p2_b1_24_serene_sleuth_combat_investigate_ungoad).expect("parse p2_b1_24_serene_sleuth_combat_investigate_ungoad");
        assert_eq!(parsed_p2_b1_24_serene_sleuth_combat_investigate_ungoad.shared_mechanic_family(), SharedMechanicFamily::InvestigateAndUngoad);
        let node_p2_b1_25_luck_bobblehead_roll = json!({"op": "p2_b1_25_luck_bobblehead_roll", "p2_b1_25_version": 1});
        let parsed_p2_b1_25_luck_bobblehead_roll = parse_p2_legacy_a_spec(6, &node_p2_b1_25_luck_bobblehead_roll).expect("parse p2_b1_25_luck_bobblehead_roll");
        assert_eq!(parsed_p2_b1_25_luck_bobblehead_roll.shared_mechanic_family(), SharedMechanicFamily::DieRollResolution);
        let node_p2_b1_25_perception_bobblehead_look_cast = json!({"max_mana_value": 3, "op": "p2_b1_25_perception_bobblehead_look_cast", "p2_b1_25_version": 1});
        let parsed_p2_b1_25_perception_bobblehead_look_cast = parse_p2_legacy_a_spec(6, &node_p2_b1_25_perception_bobblehead_look_cast).expect("parse p2_b1_25_perception_bobblehead_look_cast");
        assert_eq!(parsed_p2_b1_25_perception_bobblehead_look_cast.shared_mechanic_family(), SharedMechanicFamily::LibraryLookAndCast);
        let node_p2_b1_w02_breeches_pirate_impulse = json!({"op": "p2_b1_w02_breeches_pirate_impulse", "p2_b1_w02_version": 1});
        let parsed_p2_b1_w02_breeches_pirate_impulse = parse_p2_legacy_a_spec(6, &node_p2_b1_w02_breeches_pirate_impulse).expect("parse p2_b1_w02_breeches_pirate_impulse");
        assert_eq!(parsed_p2_b1_w02_breeches_pirate_impulse.shared_mechanic_family(), SharedMechanicFamily::ImpulseExileOrResource);
        let node_p2_b1_w02_fathom_fleet_captain_attack = json!({"op": "p2_b1_w02_fathom_fleet_captain_attack", "p2_b1_w02_version": 1});
        let parsed_p2_b1_w02_fathom_fleet_captain_attack = parse_p2_legacy_a_spec(6, &node_p2_b1_w02_fathom_fleet_captain_attack).expect("parse p2_b1_w02_fathom_fleet_captain_attack");
        assert_eq!(parsed_p2_b1_w02_fathom_fleet_captain_attack.shared_mechanic_family(), SharedMechanicFamily::AttackTokenOrCopy);
        let node_p2_b1_w02_havoc_eater_etb = json!({"op": "p2_b1_w02_havoc_eater_etb", "p2_b1_w02_version": 1});
        let parsed_p2_b1_w02_havoc_eater_etb = parse_p2_legacy_a_spec(6, &node_p2_b1_w02_havoc_eater_etb).expect("parse p2_b1_w02_havoc_eater_etb");
        assert_eq!(parsed_p2_b1_w02_havoc_eater_etb.shared_mechanic_family(), SharedMechanicFamily::EtbDynamicStatOrResource);
        let node_p2_b1_w02_zara_attack = json!({"op": "p2_b1_w02_zara_attack", "p2_b1_w02_version": 1});
        let parsed_p2_b1_w02_zara_attack = parse_p2_legacy_a_spec(6, &node_p2_b1_w02_zara_attack).expect("parse p2_b1_w02_zara_attack");
        assert_eq!(parsed_p2_b1_w02_zara_attack.shared_mechanic_family(), SharedMechanicFamily::AttackTokenOrCopy);
    }

    #[test]
    fn parses_b1_w05_to_w06_specs() {
        let node_p2_b1_w05_admiral_brass_reanimate_pirate = json!({"base_power": 4, "base_toughness": 4, "counter_kind": "finality", "grant_haste": "until_end_of_turn", "op": "p2_b1_w05_admiral_brass_reanimate_pirate", "optional": true, "p2_b1_w05_version": 1, "subtype": "pirate"});
        let parsed_p2_b1_w05_admiral_brass_reanimate_pirate = parse_p2_legacy_a_spec(6, &node_p2_b1_w05_admiral_brass_reanimate_pirate).expect("parse p2_b1_w05_admiral_brass_reanimate_pirate");
        assert_eq!(parsed_p2_b1_w05_admiral_brass_reanimate_pirate.shared_mechanic_family(), SharedMechanicFamily::GraveyardReanimateWithCounter);
        let node_p2_b1_w05_motherlode_attack_reflexive = json!({"energy_cost": 4, "op": "p2_b1_w05_motherlode_attack_reflexive", "p2_b1_w05_version": 1, "reflexive": true});
        let parsed_p2_b1_w05_motherlode_attack_reflexive = parse_p2_legacy_a_spec(6, &node_p2_b1_w05_motherlode_attack_reflexive).expect("parse p2_b1_w05_motherlode_attack_reflexive");
        assert_eq!(parsed_p2_b1_w05_motherlode_attack_reflexive.shared_mechanic_family(), SharedMechanicFamily::ReflexiveEnergyPayment);
        let node_p2_b1_w05_motherlode_etb_energy = json!({"count_filter": "opponent_nonbasic_lands", "op": "p2_b1_w05_motherlode_etb_energy", "p2_b1_w05_version": 1});
        let parsed_p2_b1_w05_motherlode_etb_energy = parse_p2_legacy_a_spec(6, &node_p2_b1_w05_motherlode_etb_energy).expect("parse p2_b1_w05_motherlode_etb_energy");
        assert_eq!(parsed_p2_b1_w05_motherlode_etb_energy.shared_mechanic_family(), SharedMechanicFamily::EtbDynamicStatOrResource);
        let node_p2_b1_w05_shaun_attack_copy_synth = json!({"add_subtypes": ["synth"], "add_types": ["artifact", "creature"], "op": "p2_b1_w05_shaun_attack_copy_synth", "optional": true, "p2_b1_w05_version": 1, "remove_supertype": "legendary", "tapped_and_attacking": true});
        let parsed_p2_b1_w05_shaun_attack_copy_synth = parse_p2_legacy_a_spec(6, &node_p2_b1_w05_shaun_attack_copy_synth).expect("parse p2_b1_w05_shaun_attack_copy_synth");
        assert_eq!(parsed_p2_b1_w05_shaun_attack_copy_synth.shared_mechanic_family(), SharedMechanicFamily::AttackTokenOrCopy);
        let node_p2_b1_w05_shaun_ltb_exile_synths = json!({"destination": "exile", "op": "p2_b1_w05_shaun_ltb_exile_synths", "p2_b1_w05_version": 1, "subtype": "synth", "tokens_only": true});
        let parsed_p2_b1_w05_shaun_ltb_exile_synths = parse_p2_legacy_a_spec(6, &node_p2_b1_w05_shaun_ltb_exile_synths).expect("parse p2_b1_w05_shaun_ltb_exile_synths");
        assert_eq!(parsed_p2_b1_w05_shaun_ltb_exile_synths.shared_mechanic_family(), SharedMechanicFamily::ExileLinkedBatch);
        let node_p2_b1_w06_brimaz_block_cat_soldier_token = json!({"characteristics": {"colors": ["W"], "keywords": ["Vigilance"], "power": "1", "toughness": "1", "type_line": "Token Creature \u{2014} Cat Soldier"}, "name": "Cat Soldier Token", "op": "p2_b1_w06_brimaz_block_cat_soldier_token", "p2_b1_w06_version": 1, "quantity": 1});
        let parsed_p2_b1_w06_brimaz_block_cat_soldier_token = parse_p2_legacy_a_spec(6, &node_p2_b1_w06_brimaz_block_cat_soldier_token).expect("parse p2_b1_w06_brimaz_block_cat_soldier_token");
        assert_eq!(parsed_p2_b1_w06_brimaz_block_cat_soldier_token.shared_mechanic_family(), SharedMechanicFamily::TokenCreation);
        let node_p2_b1_w06_mirko_end_step_reanimate_finality = json!({"counter": "finality", "op": "p2_b1_w06_mirko_end_step_reanimate_finality", "optional": true, "p2_b1_w06_version": 1});
        let parsed_p2_b1_w06_mirko_end_step_reanimate_finality = parse_p2_legacy_a_spec(6, &node_p2_b1_w06_mirko_end_step_reanimate_finality).expect("parse p2_b1_w06_mirko_end_step_reanimate_finality");
        assert_eq!(parsed_p2_b1_w06_mirko_end_step_reanimate_finality.shared_mechanic_family(), SharedMechanicFamily::GraveyardReanimateWithCounter);
        let node_p2_b1_w06_yao_guai_etb_destroy_total_mv_x = json!({"max_total_mana_value": "$cast_x", "op": "p2_b1_w06_yao_guai_etb_destroy_total_mv_x", "p2_b1_w06_version": 1, "target_types": ["artifact", "enchantment"]});
        let parsed_p2_b1_w06_yao_guai_etb_destroy_total_mv_x = parse_p2_legacy_a_spec(6, &node_p2_b1_w06_yao_guai_etb_destroy_total_mv_x).expect("parse p2_b1_w06_yao_guai_etb_destroy_total_mv_x");
        assert_eq!(parsed_p2_b1_w06_yao_guai_etb_destroy_total_mv_x.shared_mechanic_family(), SharedMechanicFamily::TotalManaValueRemoval);
    }

    #[test]
    fn parses_b2_01_to_02_specs() {
        let node_p2_b2_01_mr_house_roll_dice = json!({"op": "p2_b2_01_mr_house_roll_dice", "p2_b2_01_version": 1});
        let parsed_p2_b2_01_mr_house_roll_dice = parse_p2_legacy_a_spec(6, &node_p2_b2_01_mr_house_roll_dice).expect("parse p2_b2_01_mr_house_roll_dice");
        assert_eq!(parsed_p2_b2_01_mr_house_roll_dice.shared_mechanic_family(), SharedMechanicFamily::DieRollResolution);
        let node_p2_b2_01_mr_house_roll_trigger = json!({"op": "p2_b2_01_mr_house_roll_trigger", "p2_b2_01_version": 1});
        let parsed_p2_b2_01_mr_house_roll_trigger = parse_p2_legacy_a_spec(6, &node_p2_b2_01_mr_house_roll_trigger).expect("parse p2_b2_01_mr_house_roll_trigger");
        assert_eq!(parsed_p2_b2_01_mr_house_roll_trigger.shared_mechanic_family(), SharedMechanicFamily::DieRollResolution);
        let node_p2_b2_01_taggerdy_battalion_entry = json!({"op": "p2_b2_01_taggerdy_battalion_entry", "p2_b2_01_version": 1});
        let parsed_p2_b2_01_taggerdy_battalion_entry = parse_p2_legacy_a_spec(6, &node_p2_b2_01_taggerdy_battalion_entry).expect("parse p2_b2_01_taggerdy_battalion_entry");
        assert_eq!(parsed_p2_b2_01_taggerdy_battalion_entry.shared_mechanic_family(), SharedMechanicFamily::EtbDynamicStatOrResource);
        let node_p2_b2_02_med_kit_activate = json!({"op": "p2_b2_02_med_kit_activate", "p2_b2_02_version": 1});
        let parsed_p2_b2_02_med_kit_activate = parse_p2_legacy_a_spec(6, &node_p2_b2_02_med_kit_activate).expect("parse p2_b2_02_med_kit_activate");
        assert_eq!(parsed_p2_b2_02_med_kit_activate.shared_mechanic_family(), SharedMechanicFamily::ActivatedLifeAndCounterReset);
        let node_p2_b2_02_nipton_lottery = json!({"op": "p2_b2_02_nipton_lottery", "p2_b2_02_version": 1});
        let parsed_p2_b2_02_nipton_lottery = parse_p2_legacy_a_spec(6, &node_p2_b2_02_nipton_lottery).expect("parse p2_b2_02_nipton_lottery");
        assert_eq!(parsed_p2_b2_02_nipton_lottery.shared_mechanic_family(), SharedMechanicFamily::MassExileAndRandomReturn);
        let node_p2_b2_02_three_dog_attack = json!({"op": "p2_b2_02_three_dog_attack", "p2_b2_02_version": 1});
        let parsed_p2_b2_02_three_dog_attack = parse_p2_legacy_a_spec(6, &node_p2_b2_02_three_dog_attack).expect("parse p2_b2_02_three_dog_attack");
        assert_eq!(parsed_p2_b2_02_three_dog_attack.shared_mechanic_family(), SharedMechanicFamily::AuraCopyDistribution);
    }

    #[test]
    fn rejects_invalid_nested_and_version_values() {
        let bad_version = json!({"op": "p2_b1_14_steamboat_etb_exile", "p2_b1_14_version": 0, "max_per_player": 2});
        assert!(parse_p2_b1_14_steamboat_etb_exile_spec(6, &bad_version).is_err());
        let bad_qty = json!({"op": "p2_b1_14_cybership_combat_damage_cybermen", "p2_b1_14_version": 1, "count": 0});
        assert!(parse_p2_b1_14_cybership_combat_damage_cybermen_spec(6, &bad_qty).is_err());
        let bad_empty = json!({"op": "p2_b1_13_paladin_danse_indestructible", "p2_b1_13_version": 1, "keyword": "   "});
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &bad_empty).is_err());
        let bad_eq_kind = json!({"equipped": {"kind": "other", "relation": "equipped_object", "required_card_type": "creature", "schema_version": 1}, "op": "p2_b1_17_t45_upkeep_pay_energy", "p2_b1_17_version": 1});
        assert!(parse_p2_b1_17_t45_upkeep_pay_energy_spec(6, &bad_eq_kind).is_err());
    }

    #[test]
    fn classifies_all_forty_ops_into_neutral_families() {
        let all_ops = [
            "p2_b4_60_ruhan_of_the_fomori",
            "p2_b1_13_dusk_legion_sergeant_grant_persist",
            "p2_b1_13_paladin_danse_indestructible",
            "p2_b1_13_tangletrove_kelp_animate_clues",
            "p2_b1_14_cybership_combat_damage_cybermen",
            "p2_b1_14_prydwen_knight_token",
            "p2_b1_14_steamboat_attack_process_exiled",
            "p2_b1_14_steamboat_etb_exile",
            "p2_b1_15_plasma_caster_coin_exile_or_damage",
            "p2_b1_15_rex_combat_damage_mill_energy",
            "p2_b1_15_rex_exile_with_brain_counter",
            "p2_b1_15_synth_attack_exile_energy_or_play",
            "p2_b1_17_nuka_nuke_arm_rad_watch",
            "p2_b1_17_t45_upkeep_pay_energy",
            "p2_b1_18_boltbender_retarget_any_number",
            "p2_b1_18_experiment_twelve_power_counters",
            "p2_b1_18_printlifter_ooze_token",
            "p2_b1_19_locker_grant_escape",
            "p2_b1_24_lonis_sac_x_clues_reveal_put",
            "p2_b1_24_serene_sleuth_combat_investigate_ungoad",
            "p2_b1_25_luck_bobblehead_roll",
            "p2_b1_25_perception_bobblehead_look_cast",
            "p2_b1_w02_breeches_pirate_impulse",
            "p2_b1_w02_fathom_fleet_captain_attack",
            "p2_b1_w02_havoc_eater_etb",
            "p2_b1_w02_zara_attack",
            "p2_b1_w05_admiral_brass_reanimate_pirate",
            "p2_b1_w05_motherlode_attack_reflexive",
            "p2_b1_w05_motherlode_etb_energy",
            "p2_b1_w05_shaun_attack_copy_synth",
            "p2_b1_w05_shaun_ltb_exile_synths",
            "p2_b1_w06_brimaz_block_cat_soldier_token",
            "p2_b1_w06_mirko_end_step_reanimate_finality",
            "p2_b1_w06_yao_guai_etb_destroy_total_mv_x",
            "p2_b2_01_mr_house_roll_dice",
            "p2_b2_01_mr_house_roll_trigger",
            "p2_b2_01_taggerdy_battalion_entry",
            "p2_b2_02_med_kit_activate",
            "p2_b2_02_nipton_lottery",
            "p2_b2_02_three_dog_attack",
        ];
        assert_eq!(all_ops.len(), 40);
        for op in all_ops {
            assert!(classify_p2_legacy_a_op(op).is_some(), "unclassified op: {op}");
        }
        assert!(classify_p2_legacy_a_op("unknown_legacy_op").is_none());
    }
}
