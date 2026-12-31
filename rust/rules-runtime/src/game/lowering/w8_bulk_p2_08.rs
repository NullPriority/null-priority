//! W8_HOOKLIST:
//! Wave 8U mega-batch zero-compile additive submodule covering 45 distinct
//! uncovered `blocked_native` `p2_b*` legacy custom-op cards whose `oracle_id`
//! starts with hex `4`..`7` (sorted ascending, slice `[45:90]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl`; 45/45 corpus matched, 53 distinct opcodes across
//! 53 neutral shared-mechanic families; see `w8_reports/w8u_10_bulk_p2_08.json`).
//!
//! Pure opcode-keyed classification into `SharedMechanicFamily` — ZERO
//! card-name dispatch, strict `#[serde(deny_unknown_fields)]` on every spec
//! struct, local 2-arg `fn has_exact_keys`, explicit `schema_version >= 6`
//! gating on every public parser, zero placeholder panic macros.
//!
//! Covered opcodes (53 distinct opcodes from 45 cards):
//!  1. `p2_b6_42_hexgold_slash` (573a3afb) -> `P2B642HexgoldSlashSpec` [ConditionalDirectDamage]
//!  2. `p2_b6_58_case_the_joint` (575d067a) -> `P2B658CaseTheJointSpec` [TopLibrarySelectionAndDraw]
//!  3. `p2_b6_20_projektor_inspector` (58b27a79) -> `P2B620ProjektorInspectorSpec` [EtbLootOrConniveTrigger]
//!  4. `p2_b3_05_truth_or_consequences_secret_council` (58d944fb) -> `P2B305TruthOrConsequencesSecretCouncilSpec` [PlayerVoteDrawOrDamage]
//!  5. `p2_b3_48_make_an_example` (591edddc) -> `P2B348MakeAnExampleSpec` [OpponentPileSacrifice]
//!  6. `p2_b7_06_aegar_the_freezing_flame` (592d847e) -> `P2B706AegarTheFreezingFlameSpec` [ExcessDamageDrawTrigger]
//!  7. `p2_b7_27_lilianas_scrounger` (595f1dee) -> `P2B727LilianasScroungerSpec` [GraveyardReturnEndStep]
//!  8. `p2_b5_60_time_to_feed` (59642d6f) -> `P2B560TimeToFeedSpec` [FightWithDelayedLifeTrigger]
//!  9. `p2_b5_09_support_mission` (59a4c4cf) -> `P2B509SupportMissionSpec` [SupportCounterDistribution]
//! 10. `p2_b7_42_drown_in_filth` (59af03ba) -> `P2B742DrownInFilthSpec` [MillScaledToughnessShrink]
//! 11. `p2_b3_59_stitch_in_time` (59b2a90e) -> `P2B359StitchInTimeSpec` [CoinFlipExtraTurn]
//! 12. `p2_b5_46_stand_united` (5a05ee6e) -> `P2B546StandUnitedSpec` [SubtypePumpAndScry]
//! 13. `p2_b2_50_rose_raid_junk` (5a721c27) -> `P2B250RoseRaidJunkSpec` [CombatDamageTokenCreation]
//! 14. `p2_b3_06_wilfred_mott_upkeep` (5a970742) -> `P2B306WilfredMottUpkeepSpec` [UpkeepCounterScaledReveal]
//! 15. `p2_b1_w05_motherlode_etb_energy` (5ae50388) -> `P2B1W05MotherlodeEtbEnergySpec` [EtbFilteredEnergyGain]
//! 16. `p2_b1_w05_motherlode_attack_reflexive` (5ae50388) -> `P2B1W05MotherlodeAttackReflexiveSpec` [ReflexiveEnergyPayTrigger]
//! 17. `p2_b5_18_unstable_experiment` (5b7bbc76) -> `P2B518UnstableExperimentSpec` [ConditionalResourceOrDraw]
//! 18. `p2_b2_49_veronica_first_nonland_discard_junk` (5bf01e86) -> `P2B249VeronicaFirstNonlandDiscardJunkSpec` [DiscardTriggeredTokenCreation]
//! 19. `p2_b2_29_sorin_destroy_return` (5c780dda) -> `P2B229SorinDestroyReturnSpec` [DestroyAndReanimateTarget]
//! 20. `p2_b7_11_flunk` (5cd99378) -> `P2B711FlunkSpec` [HandSizeScaledShrink]
//! 21. `p2_b2_28_caves_of_androzani_ch23` (5ce47fb9) -> `P2B228CavesOfAndrozaniCh23Spec` [SagaChapterBoardDisruption]
//! 22. `p2_b4_14_hellish_rebuke` (5d307515) -> `P2B414HellishRebukeSpec` [CombatDamageRetaliationSacrifice]
//! 23. `p2_b6_07_trueheart_twins_exert` (5d3be0d2) -> `P2B607TrueheartTwinsExertSpec` [ExertAttackTrigger]
//! 24. `p2_b6_07_trueheart_twins_pump` (5d3be0d2) -> `P2B607TrueheartTwinsPumpSpec` [TeamPowerPumpUntilEot]
//! 25. `p2_b2_29_tezzeret_animate_artifact` (5dedd5a9) -> `P2B229TezzeretAnimateArtifactSpec` [PermanentTypeAnimation]
//! 26. `p2_b3_11_sparkshaper_visionary_animate` (5e674793) -> `P2B311SparkshaperVisionaryAnimateSpec` [AnimatedKeywordStatsWithScry]
//! 27. `p2_b2_16_river_songs_diary_imprint` (60a63eb4) -> `P2B216RiverSongsDiaryImprintSpec` [ExileImprintAccumulator]
//! 28. `p2_b2_16_river_songs_diary_upkeep_cast` (60a63eb4) -> `P2B216RiverSongsDiaryUpkeepCastSpec` [UpkeepThresholdFreeCast]
//! 29. `p2_b6_30_foray_of_orcs` (60bfcaef) -> `P2B630ForayOfOrcsSpec` [AmassThenConditionalDamage]
//! 30. `p2_b7_37_momir_vig_green` (6202d1cf) -> `P2B737MomirVigGreenSpec` [SpellCastLibraryTutorTop]
//! 31. `p2_b7_37_momir_vig_blue` (6202d1cf) -> `P2B737MomirVigBlueSpec` [SpellCastTopRevealToHand]
//! 32. `p2_b3_10_hatchery_sliver_replicate` (6227fb65) -> `P2B310HatcherySliverReplicateSpec` [ConditionalReplicateGrant]
//! 33. `p2_b7_40_savra_black_sacrifice` (641db975) -> `P2B740SavraBlackSacrificeSpec` [ColorSacrificeOpponentEdict]
//! 34. `p2_b7_40_savra_green_sacrifice` (641db975) -> `P2B740SavraGreenSacrificeSpec` [ColorSacrificeLifeGain]
//! 35. `p2_b7_41_brightflame` (6473eac1) -> `P2B741BrightflameSpec` [ColorSharedDamageAndLife]
//! 36. `p2_b4_37_arahbo_eminence` (66944a11) -> `P2B437ArahboEminenceSpec` [CommandZoneSubtypePump]
//! 37. `p2_b4_37_arahbo_attack` (66944a11) -> `P2B437ArahboAttackSpec` [AttackManaScaledPumpTrample]
//! 38. `p2_b2_30_flood_of_mars_attack` (677bd655) -> `P2B230FloodOfMarsAttackSpec` [AttackCounterTypeConversion]
//! 39. `p2_b1_18_experiment_twelve_power_counters` (67a10da3) -> `P2B118ExperimentTwelvePowerCountersSpec` [PowerScaledCounterPlacement]
//! 40. `p2_b3_27_enter_the_god_eternals` (67ee7c8b) -> `P2B327EnterTheGodEternalsSpec` [MultiClauseDamageMillLifeAmass]
//! 41. `p2_b2_09_hakbal_combat_merfolk_explore` (687e772a) -> `P2B209HakbalCombatMerfolkExploreSpec` [CombatBatchExploreTrigger]
//! 42. `p2_b2_09_hakbal_attack_land_or_draw` (687e772a) -> `P2B209HakbalAttackLandOrDrawSpec` [AttackTopCardLandOrDraw]
//! 43. `p2_b5_15_cruel_alliance` (6897f9e0) -> `P2B515CruelAllianceSpec` [ModalOpponentLossOrSacrifice]
//! 44. `p2_b7_28_mass_manipulation` (68e87559) -> `P2B728MassManipulationSpec` [MultiTargetControlExchange]
//! 45. `p2_b2_07_nacatl_attack_copies` (692fdca7) -> `P2B207NacatlAttackCopiesSpec` [AttackDefenderScaledTokenCopies]
//! 46. `p2_b3_06_zygon_infiltrator_body_print` (693c071a) -> `P2B306ZygonInfiltratorBodyPrintSpec` [TemporaryCreatureCopyEffect]
//! 47. `p2_b7_01_tainted_indulgence` (6944092f) -> `P2B701TaintedIndulgenceSpec` [DrawWithThresholdDiscard]
//! 48. `p2_b5_43_sold_out` (6a69d4b1) -> `P2B543SoldOutSpec` [ExileWithConditionDraw]
//! 49. `p2_b2_28_eleventh_hour_ch2` (6b3e1aaf) -> `P2B228EleventhHourCh2Spec` [SagaChapterLibrarySelection]
//! 50. `p2_b2_28_eleventh_hour_ch3` (6b3e1aaf) -> `P2B228EleventhHourCh3Spec` [SagaChapterExileOrToken]
//! 51. `p2_b2_15_renegade_silent_end_step` (6b5565a2) -> `P2B215RenegadeSilentEndStepSpec` [EndStepCounterOrPhaseOut]
//! 52. `p2_b6_31_ents_fury` (6bc3c7fd) -> `P2B631EntsFurySpec` [BiteDamageWithConditionalCounter]
//! 53. `p2_b6_02_bleed_dry` (6c3faf4f) -> `P2B602BleedDrySpec` [TemporaryShrinkWithExileReplacement]
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_08;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b6_42_hexgold_slash" => `super::w8_bulk_p2_08::parse_p2_b6_42_hexgold_slash_spec(ctx.schema_version, node)`
//!      - "p2_b6_58_case_the_joint" => `super::w8_bulk_p2_08::parse_p2_b6_58_case_the_joint_spec(ctx.schema_version, node)`
//!      - "p2_b6_20_projektor_inspector" => `super::w8_bulk_p2_08::parse_p2_b6_20_projektor_inspector_spec(ctx.schema_version, node)`
//!      - "p2_b3_05_truth_or_consequences_secret_council" => `super::w8_bulk_p2_08::parse_p2_b3_05_truth_or_consequences_secret_council_spec(ctx.schema_version, node)`
//!      - "p2_b3_48_make_an_example" => `super::w8_bulk_p2_08::parse_p2_b3_48_make_an_example_spec(ctx.schema_version, node)`
//!      - "p2_b7_06_aegar_the_freezing_flame" => `super::w8_bulk_p2_08::parse_p2_b7_06_aegar_the_freezing_flame_spec(ctx.schema_version, node)`
//!      - "p2_b7_27_lilianas_scrounger" => `super::w8_bulk_p2_08::parse_p2_b7_27_lilianas_scrounger_spec(ctx.schema_version, node)`
//!      - "p2_b5_60_time_to_feed" => `super::w8_bulk_p2_08::parse_p2_b5_60_time_to_feed_spec(ctx.schema_version, node)`
//!      - "p2_b5_09_support_mission" => `super::w8_bulk_p2_08::parse_p2_b5_09_support_mission_spec(ctx.schema_version, node)`
//!      - "p2_b7_42_drown_in_filth" => `super::w8_bulk_p2_08::parse_p2_b7_42_drown_in_filth_spec(ctx.schema_version, node)`
//!      - "p2_b3_59_stitch_in_time" => `super::w8_bulk_p2_08::parse_p2_b3_59_stitch_in_time_spec(ctx.schema_version, node)`
//!      - "p2_b5_46_stand_united" => `super::w8_bulk_p2_08::parse_p2_b5_46_stand_united_spec(ctx.schema_version, node)`
//!      - "p2_b2_50_rose_raid_junk" => `super::w8_bulk_p2_08::parse_p2_b2_50_rose_raid_junk_spec(ctx.schema_version, node)`
//!      - "p2_b3_06_wilfred_mott_upkeep" => `super::w8_bulk_p2_08::parse_p2_b3_06_wilfred_mott_upkeep_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_motherlode_etb_energy" => `super::w8_bulk_p2_08::parse_p2_b1_w05_motherlode_etb_energy_spec(ctx.schema_version, node)`
//!      - "p2_b1_w05_motherlode_attack_reflexive" => `super::w8_bulk_p2_08::parse_p2_b1_w05_motherlode_attack_reflexive_spec(ctx.schema_version, node)`
//!      - "p2_b5_18_unstable_experiment" => `super::w8_bulk_p2_08::parse_p2_b5_18_unstable_experiment_spec(ctx.schema_version, node)`
//!      - "p2_b2_49_veronica_first_nonland_discard_junk" => `super::w8_bulk_p2_08::parse_p2_b2_49_veronica_first_nonland_discard_junk_spec(ctx.schema_version, node)`
//!      - "p2_b2_29_sorin_destroy_return" => `super::w8_bulk_p2_08::parse_p2_b2_29_sorin_destroy_return_spec(ctx.schema_version, node)`
//!      - "p2_b7_11_flunk" => `super::w8_bulk_p2_08::parse_p2_b7_11_flunk_spec(ctx.schema_version, node)`
//!      - "p2_b2_28_caves_of_androzani_ch23" => `super::w8_bulk_p2_08::parse_p2_b2_28_caves_of_androzani_ch23_spec(ctx.schema_version, node)`
//!      - "p2_b4_14_hellish_rebuke" => `super::w8_bulk_p2_08::parse_p2_b4_14_hellish_rebuke_spec(ctx.schema_version, node)`
//!      - "p2_b6_07_trueheart_twins_exert" => `super::w8_bulk_p2_08::parse_p2_b6_07_trueheart_twins_exert_spec(ctx.schema_version, node)`
//!      - "p2_b6_07_trueheart_twins_pump" => `super::w8_bulk_p2_08::parse_p2_b6_07_trueheart_twins_pump_spec(ctx.schema_version, node)`
//!      - "p2_b2_29_tezzeret_animate_artifact" => `super::w8_bulk_p2_08::parse_p2_b2_29_tezzeret_animate_artifact_spec(ctx.schema_version, node)`
//!      - "p2_b3_11_sparkshaper_visionary_animate" => `super::w8_bulk_p2_08::parse_p2_b3_11_sparkshaper_visionary_animate_spec(ctx.schema_version, node)`
//!      - "p2_b2_16_river_songs_diary_imprint" => `super::w8_bulk_p2_08::parse_p2_b2_16_river_songs_diary_imprint_spec(ctx.schema_version, node)`
//!      - "p2_b2_16_river_songs_diary_upkeep_cast" => `super::w8_bulk_p2_08::parse_p2_b2_16_river_songs_diary_upkeep_cast_spec(ctx.schema_version, node)`
//!      - "p2_b6_30_foray_of_orcs" => `super::w8_bulk_p2_08::parse_p2_b6_30_foray_of_orcs_spec(ctx.schema_version, node)`
//!      - "p2_b7_37_momir_vig_green" => `super::w8_bulk_p2_08::parse_p2_b7_37_momir_vig_green_spec(ctx.schema_version, node)`
//!      - "p2_b7_37_momir_vig_blue" => `super::w8_bulk_p2_08::parse_p2_b7_37_momir_vig_blue_spec(ctx.schema_version, node)`
//!      - "p2_b3_10_hatchery_sliver_replicate" => `super::w8_bulk_p2_08::parse_p2_b3_10_hatchery_sliver_replicate_spec(ctx.schema_version, node)`
//!      - "p2_b7_40_savra_black_sacrifice" => `super::w8_bulk_p2_08::parse_p2_b7_40_savra_black_sacrifice_spec(ctx.schema_version, node)`
//!      - "p2_b7_40_savra_green_sacrifice" => `super::w8_bulk_p2_08::parse_p2_b7_40_savra_green_sacrifice_spec(ctx.schema_version, node)`
//!      - "p2_b7_41_brightflame" => `super::w8_bulk_p2_08::parse_p2_b7_41_brightflame_spec(ctx.schema_version, node)`
//!      - "p2_b4_37_arahbo_eminence" => `super::w8_bulk_p2_08::parse_p2_b4_37_arahbo_eminence_spec(ctx.schema_version, node)`
//!      - "p2_b4_37_arahbo_attack" => `super::w8_bulk_p2_08::parse_p2_b4_37_arahbo_attack_spec(ctx.schema_version, node)`
//!      - "p2_b2_30_flood_of_mars_attack" => `super::w8_bulk_p2_08::parse_p2_b2_30_flood_of_mars_attack_spec(ctx.schema_version, node)`
//!      - "p2_b1_18_experiment_twelve_power_counters" => `super::w8_bulk_p2_08::parse_p2_b1_18_experiment_twelve_power_counters_spec(ctx.schema_version, node)`
//!      - "p2_b3_27_enter_the_god_eternals" => `super::w8_bulk_p2_08::parse_p2_b3_27_enter_the_god_eternals_spec(ctx.schema_version, node)`
//!      - "p2_b2_09_hakbal_combat_merfolk_explore" => `super::w8_bulk_p2_08::parse_p2_b2_09_hakbal_combat_merfolk_explore_spec(ctx.schema_version, node)`
//!      - "p2_b2_09_hakbal_attack_land_or_draw" => `super::w8_bulk_p2_08::parse_p2_b2_09_hakbal_attack_land_or_draw_spec(ctx.schema_version, node)`
//!      - "p2_b5_15_cruel_alliance" => `super::w8_bulk_p2_08::parse_p2_b5_15_cruel_alliance_spec(ctx.schema_version, node)`
//!      - "p2_b7_28_mass_manipulation" => `super::w8_bulk_p2_08::parse_p2_b7_28_mass_manipulation_spec(ctx.schema_version, node)`
//!      - "p2_b2_07_nacatl_attack_copies" => `super::w8_bulk_p2_08::parse_p2_b2_07_nacatl_attack_copies_spec(ctx.schema_version, node)`
//!      - "p2_b3_06_zygon_infiltrator_body_print" => `super::w8_bulk_p2_08::parse_p2_b3_06_zygon_infiltrator_body_print_spec(ctx.schema_version, node)`
//!      - "p2_b7_01_tainted_indulgence" => `super::w8_bulk_p2_08::parse_p2_b7_01_tainted_indulgence_spec(ctx.schema_version, node)`
//!      - "p2_b5_43_sold_out" => `super::w8_bulk_p2_08::parse_p2_b5_43_sold_out_spec(ctx.schema_version, node)`
//!      - "p2_b2_28_eleventh_hour_ch2" => `super::w8_bulk_p2_08::parse_p2_b2_28_eleventh_hour_ch2_spec(ctx.schema_version, node)`
//!      - "p2_b2_28_eleventh_hour_ch3" => `super::w8_bulk_p2_08::parse_p2_b2_28_eleventh_hour_ch3_spec(ctx.schema_version, node)`
//!      - "p2_b2_15_renegade_silent_end_step" => `super::w8_bulk_p2_08::parse_p2_b2_15_renegade_silent_end_step_spec(ctx.schema_version, node)`
//!      - "p2_b6_31_ents_fury" => `super::w8_bulk_p2_08::parse_p2_b6_31_ents_fury_spec(ctx.schema_version, node)`
//!      - "p2_b6_02_bleed_dry" => `super::w8_bulk_p2_08::parse_p2_b6_02_bleed_dry_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_08_SCHEMA_VERSION: u16 = 6;

const P2_B6_42_HEXGOLD_SLASH_KEYS: &[&str] = &["op", "p2_b6_42_version", "player"];
const P2_B6_58_CASE_THE_JOINT_KEYS: &[&str] = &["op", "p2_b6_58_version", "player"];
const P2_B6_20_PROJEKTOR_INSPECTOR_KEYS: &[&str] = &["op", "p2_b6_20_version", "player"];
const P2_B3_05_TRUTH_OR_CONSEQUENCES_SECRET_COUNCIL_KEYS: &[&str] = &["damage_per_consequences", "op", "p2_b3_05_version", "player"];
const P2_B3_48_MAKE_AN_EXAMPLE_KEYS: &[&str] = &["op", "p2_b3_48_version", "player"];
const P2_B7_06_AEGAR_THE_FREEZING_FLAME_KEYS: &[&str] = &["op", "p2_b7_06_version", "player"];
const P2_B7_27_LILIANAS_SCROUNGER_KEYS: &[&str] = &["op", "p2_b7_27_version", "player"];
const P2_B5_60_TIME_TO_FEED_KEYS: &[&str] = &["op", "p2_b5_60_version", "player"];
const P2_B5_09_SUPPORT_MISSION_KEYS: &[&str] = &["op", "p2_b5_09_version", "player"];
const P2_B7_42_DROWN_IN_FILTH_KEYS: &[&str] = &["op", "p2_b7_42_version", "player"];
const P2_B3_59_STITCH_IN_TIME_KEYS: &[&str] = &["op", "p2_b3_59_version", "player"];
const P2_B5_46_STAND_UNITED_KEYS: &[&str] = &["op", "p2_b5_46_version", "player", "power_delta", "scry_amount", "subtype", "toughness_delta"];
const P2_B2_50_ROSE_RAID_JUNK_KEYS: &[&str] = &["controller", "op", "p2_b2_50_version"];
const P2_B3_06_WILFRED_MOTT_UPKEEP_KEYS: &[&str] = &["op", "p2_b3_06_version", "player"];
const P2_B1_W05_MOTHERLODE_ETB_ENERGY_KEYS: &[&str] = &["count_filter", "op", "p2_b1_w05_version"];
const P2_B1_W05_MOTHERLODE_ATTACK_REFLEXIVE_KEYS: &[&str] = &["energy_cost", "op", "p2_b1_w05_version", "reflexive"];
const P2_B5_18_UNSTABLE_EXPERIMENT_KEYS: &[&str] = &["op", "p2_b5_18_version", "player"];
const P2_B2_49_VERONICA_FIRST_NONLAND_DISCARD_JUNK_KEYS: &[&str] = &["controller", "op", "p2_b2_49_version"];
const P2_B2_29_SORIN_DESTROY_RETURN_KEYS: &[&str] = &["op", "p2_b2_29_version", "targets"];
const P2_B7_11_FLUNK_KEYS: &[&str] = &["op", "p2_b7_11_version", "player"];
const P2_B2_28_CAVES_OF_ANDROZANI_CH23_KEYS: &[&str] = &["op", "p2_b2_28_version"];
const P2_B4_14_HELLISH_REBUKE_KEYS: &[&str] = &["op", "p2_b4_14_version", "player"];
const P2_B6_07_TRUEHEART_TWINS_EXERT_KEYS: &[&str] = &["op", "p2_b6_07_version", "player"];
const P2_B6_07_TRUEHEART_TWINS_PUMP_KEYS: &[&str] = &["op", "p2_b6_07_version", "player"];
const P2_B2_29_TEZZERET_ANIMATE_ARTIFACT_KEYS: &[&str] = &["op", "p2_b2_29_version", "target"];
const P2_B3_11_SPARKSHAPER_VISIONARY_ANIMATE_KEYS: &[&str] = &["card_types", "colors", "keywords", "op", "p2_b3_11_version", "power", "scry_count", "subtypes", "toughness"];
const P2_B2_16_RIVER_SONGS_DIARY_IMPRINT_KEYS: &[&str] = &["op", "p2_b2_16_version"];
const P2_B2_16_RIVER_SONGS_DIARY_UPKEEP_CAST_KEYS: &[&str] = &["minimum_exiled", "op", "optional", "p2_b2_16_version"];
const P2_B6_30_FORAY_OF_ORCS_KEYS: &[&str] = &["op", "p2_b6_30_version", "player"];
const P2_B7_37_MOMIR_VIG_GREEN_KEYS: &[&str] = &["op", "p2_b7_37_version", "player"];
const P2_B7_37_MOMIR_VIG_BLUE_KEYS: &[&str] = &["op", "p2_b7_37_version", "player"];
const P2_B3_10_HATCHERY_SLIVER_REPLICATE_KEYS: &[&str] = &["mana_cost", "op", "p2_b3_10_version"];
const P2_B7_40_SAVRA_BLACK_SACRIFICE_KEYS: &[&str] = &["op", "p2_b7_40_version", "player"];
const P2_B7_40_SAVRA_GREEN_SACRIFICE_KEYS: &[&str] = &["op", "p2_b7_40_version", "player"];
const P2_B7_41_BRIGHTFLAME_KEYS: &[&str] = &["op", "p2_b7_41_version", "player"];
const P2_B4_37_ARAHBO_EMINENCE_KEYS: &[&str] = &["op", "p2_b4_37_version", "player"];
const P2_B4_37_ARAHBO_ATTACK_KEYS: &[&str] = &["op", "p2_b4_37_version", "player"];
const P2_B2_30_FLOOD_OF_MARS_ATTACK_KEYS: &[&str] = &["counter", "op", "p2_b2_30_version"];
const P2_B1_18_EXPERIMENT_TWELVE_POWER_COUNTERS_KEYS: &[&str] = &["counter", "op", "p2_b1_18_version"];
const P2_B3_27_ENTER_THE_GOD_ETERNALS_KEYS: &[&str] = &["op", "p2_b3_27_version", "player"];
const P2_B2_09_HAKBAL_COMBAT_MERFOLK_EXPLORE_KEYS: &[&str] = &["op", "p2_b2_09_version"];
const P2_B2_09_HAKBAL_ATTACK_LAND_OR_DRAW_KEYS: &[&str] = &["op", "p2_b2_09_version"];
const P2_B5_15_CRUEL_ALLIANCE_KEYS: &[&str] = &["op", "p2_b5_15_version", "player"];
const P2_B7_28_MASS_MANIPULATION_KEYS: &[&str] = &["op", "p2_b7_28_version", "player"];
const P2_B2_07_NACATL_ATTACK_COPIES_KEYS: &[&str] = &["op", "p2_b2_07_version"];
const P2_B3_06_ZYGON_INFILTRATOR_BODY_PRINT_KEYS: &[&str] = &["op", "p2_b3_06_version", "player", "timing"];
const P2_B7_01_TAINTED_INDULGENCE_KEYS: &[&str] = &["op", "p2_b7_01_version", "player"];
const P2_B5_43_SOLD_OUT_KEYS: &[&str] = &["op", "p2_b5_43_version", "player"];
const P2_B2_28_ELEVENTH_HOUR_CH2_KEYS: &[&str] = &["op", "p2_b2_28_version"];
const P2_B2_28_ELEVENTH_HOUR_CH3_KEYS: &[&str] = &["op", "p2_b2_28_version"];
const P2_B2_15_RENEGADE_SILENT_END_STEP_KEYS: &[&str] = &["op", "p2_b2_15_version"];
const P2_B6_31_ENTS_FURY_KEYS: &[&str] = &["op", "p2_b6_31_version", "player"];
const P2_B6_02_BLEED_DRY_KEYS: &[&str] = &["op", "p2_b6_02_version", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_08_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_08_SCHEMA_VERSION}, got {schema_version}"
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
            "legacy op `{op}` payload keys mismatch; expected {expected_keys:?}"
        )));
    }
    let actual_op = map.get("op").and_then(Value::as_str).unwrap_or("");
    if actual_op != op {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` expected `op` field to match, got `{actual_op}`"
        )));
    }
    Ok(map)
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Family Classification (NO card-name dispatch)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SharedMechanicFamily {
    AmassThenConditionalDamage,
    AnimatedKeywordStatsWithScry,
    AttackCounterTypeConversion,
    AttackDefenderScaledTokenCopies,
    AttackManaScaledPumpTrample,
    AttackTopCardLandOrDraw,
    BiteDamageWithConditionalCounter,
    CoinFlipExtraTurn,
    ColorSacrificeLifeGain,
    ColorSacrificeOpponentEdict,
    ColorSharedDamageAndLife,
    CombatBatchExploreTrigger,
    CombatDamageRetaliationSacrifice,
    CombatDamageTokenCreation,
    CommandZoneSubtypePump,
    ConditionalDirectDamage,
    ConditionalReplicateGrant,
    ConditionalResourceOrDraw,
    DestroyAndReanimateTarget,
    DiscardTriggeredTokenCreation,
    DrawWithThresholdDiscard,
    EndStepCounterOrPhaseOut,
    EtbFilteredEnergyGain,
    EtbLootOrConniveTrigger,
    ExcessDamageDrawTrigger,
    ExertAttackTrigger,
    ExileImprintAccumulator,
    ExileWithConditionDraw,
    FightWithDelayedLifeTrigger,
    GraveyardReturnEndStep,
    HandSizeScaledShrink,
    MillScaledToughnessShrink,
    ModalOpponentLossOrSacrifice,
    MultiClauseDamageMillLifeAmass,
    MultiTargetControlExchange,
    OpponentPileSacrifice,
    PermanentTypeAnimation,
    PlayerVoteDrawOrDamage,
    PowerScaledCounterPlacement,
    ReflexiveEnergyPayTrigger,
    SagaChapterBoardDisruption,
    SagaChapterExileOrToken,
    SagaChapterLibrarySelection,
    SpellCastLibraryTutorTop,
    SpellCastTopRevealToHand,
    SubtypePumpAndScry,
    SupportCounterDistribution,
    TeamPowerPumpUntilEot,
    TemporaryCreatureCopyEffect,
    TemporaryShrinkWithExileReplacement,
    TopLibrarySelectionAndDraw,
    UpkeepCounterScaledReveal,
    UpkeepThresholdFreeCast,
}

pub const BULK_P2_08_OP_CLASSIFICATIONS: &[(&str, SharedMechanicFamily)] = &[
    ("p2_b6_42_hexgold_slash", SharedMechanicFamily::ConditionalDirectDamage),
    ("p2_b6_58_case_the_joint", SharedMechanicFamily::TopLibrarySelectionAndDraw),
    ("p2_b6_20_projektor_inspector", SharedMechanicFamily::EtbLootOrConniveTrigger),
    ("p2_b3_05_truth_or_consequences_secret_council", SharedMechanicFamily::PlayerVoteDrawOrDamage),
    ("p2_b3_48_make_an_example", SharedMechanicFamily::OpponentPileSacrifice),
    ("p2_b7_06_aegar_the_freezing_flame", SharedMechanicFamily::ExcessDamageDrawTrigger),
    ("p2_b7_27_lilianas_scrounger", SharedMechanicFamily::GraveyardReturnEndStep),
    ("p2_b5_60_time_to_feed", SharedMechanicFamily::FightWithDelayedLifeTrigger),
    ("p2_b5_09_support_mission", SharedMechanicFamily::SupportCounterDistribution),
    ("p2_b7_42_drown_in_filth", SharedMechanicFamily::MillScaledToughnessShrink),
    ("p2_b3_59_stitch_in_time", SharedMechanicFamily::CoinFlipExtraTurn),
    ("p2_b5_46_stand_united", SharedMechanicFamily::SubtypePumpAndScry),
    ("p2_b2_50_rose_raid_junk", SharedMechanicFamily::CombatDamageTokenCreation),
    ("p2_b3_06_wilfred_mott_upkeep", SharedMechanicFamily::UpkeepCounterScaledReveal),
    ("p2_b1_w05_motherlode_etb_energy", SharedMechanicFamily::EtbFilteredEnergyGain),
    ("p2_b1_w05_motherlode_attack_reflexive", SharedMechanicFamily::ReflexiveEnergyPayTrigger),
    ("p2_b5_18_unstable_experiment", SharedMechanicFamily::ConditionalResourceOrDraw),
    ("p2_b2_49_veronica_first_nonland_discard_junk", SharedMechanicFamily::DiscardTriggeredTokenCreation),
    ("p2_b2_29_sorin_destroy_return", SharedMechanicFamily::DestroyAndReanimateTarget),
    ("p2_b7_11_flunk", SharedMechanicFamily::HandSizeScaledShrink),
    ("p2_b2_28_caves_of_androzani_ch23", SharedMechanicFamily::SagaChapterBoardDisruption),
    ("p2_b4_14_hellish_rebuke", SharedMechanicFamily::CombatDamageRetaliationSacrifice),
    ("p2_b6_07_trueheart_twins_exert", SharedMechanicFamily::ExertAttackTrigger),
    ("p2_b6_07_trueheart_twins_pump", SharedMechanicFamily::TeamPowerPumpUntilEot),
    ("p2_b2_29_tezzeret_animate_artifact", SharedMechanicFamily::PermanentTypeAnimation),
    ("p2_b3_11_sparkshaper_visionary_animate", SharedMechanicFamily::AnimatedKeywordStatsWithScry),
    ("p2_b2_16_river_songs_diary_imprint", SharedMechanicFamily::ExileImprintAccumulator),
    ("p2_b2_16_river_songs_diary_upkeep_cast", SharedMechanicFamily::UpkeepThresholdFreeCast),
    ("p2_b6_30_foray_of_orcs", SharedMechanicFamily::AmassThenConditionalDamage),
    ("p2_b7_37_momir_vig_green", SharedMechanicFamily::SpellCastLibraryTutorTop),
    ("p2_b7_37_momir_vig_blue", SharedMechanicFamily::SpellCastTopRevealToHand),
    ("p2_b3_10_hatchery_sliver_replicate", SharedMechanicFamily::ConditionalReplicateGrant),
    ("p2_b7_40_savra_black_sacrifice", SharedMechanicFamily::ColorSacrificeOpponentEdict),
    ("p2_b7_40_savra_green_sacrifice", SharedMechanicFamily::ColorSacrificeLifeGain),
    ("p2_b7_41_brightflame", SharedMechanicFamily::ColorSharedDamageAndLife),
    ("p2_b4_37_arahbo_eminence", SharedMechanicFamily::CommandZoneSubtypePump),
    ("p2_b4_37_arahbo_attack", SharedMechanicFamily::AttackManaScaledPumpTrample),
    ("p2_b2_30_flood_of_mars_attack", SharedMechanicFamily::AttackCounterTypeConversion),
    ("p2_b1_18_experiment_twelve_power_counters", SharedMechanicFamily::PowerScaledCounterPlacement),
    ("p2_b3_27_enter_the_god_eternals", SharedMechanicFamily::MultiClauseDamageMillLifeAmass),
    ("p2_b2_09_hakbal_combat_merfolk_explore", SharedMechanicFamily::CombatBatchExploreTrigger),
    ("p2_b2_09_hakbal_attack_land_or_draw", SharedMechanicFamily::AttackTopCardLandOrDraw),
    ("p2_b5_15_cruel_alliance", SharedMechanicFamily::ModalOpponentLossOrSacrifice),
    ("p2_b7_28_mass_manipulation", SharedMechanicFamily::MultiTargetControlExchange),
    ("p2_b2_07_nacatl_attack_copies", SharedMechanicFamily::AttackDefenderScaledTokenCopies),
    ("p2_b3_06_zygon_infiltrator_body_print", SharedMechanicFamily::TemporaryCreatureCopyEffect),
    ("p2_b7_01_tainted_indulgence", SharedMechanicFamily::DrawWithThresholdDiscard),
    ("p2_b5_43_sold_out", SharedMechanicFamily::ExileWithConditionDraw),
    ("p2_b2_28_eleventh_hour_ch2", SharedMechanicFamily::SagaChapterLibrarySelection),
    ("p2_b2_28_eleventh_hour_ch3", SharedMechanicFamily::SagaChapterExileOrToken),
    ("p2_b2_15_renegade_silent_end_step", SharedMechanicFamily::EndStepCounterOrPhaseOut),
    ("p2_b6_31_ents_fury", SharedMechanicFamily::BiteDamageWithConditionalCounter),
    ("p2_b6_02_bleed_dry", SharedMechanicFamily::TemporaryShrinkWithExileReplacement),
];

pub fn classify_bulk_p2_08_op(op: &str) -> Option<SharedMechanicFamily> {
    BULK_P2_08_OP_CLASSIFICATIONS
        .iter()
        .find_map(|(known, family)| (*known == op).then_some(*family))
}

// ---------------------------------------------------------------------------
// Strict Payload Spec Structs & v6-Gated Parsers
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B642HexgoldSlashSpec {
    pub op: String,
    pub p2_b6_42_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_42_hexgold_slash_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B642HexgoldSlashSpec> {
    ensure_schema_v6(schema_version, "p2_b6_42_hexgold_slash")?;
    let _ = expect_exact_object(node, "p2_b6_42_hexgold_slash", P2_B6_42_HEXGOLD_SLASH_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_42_hexgold_slash`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B658CaseTheJointSpec {
    pub op: String,
    pub p2_b6_58_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_58_case_the_joint_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B658CaseTheJointSpec> {
    ensure_schema_v6(schema_version, "p2_b6_58_case_the_joint")?;
    let _ = expect_exact_object(node, "p2_b6_58_case_the_joint", P2_B6_58_CASE_THE_JOINT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_58_case_the_joint`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B620ProjektorInspectorSpec {
    pub op: String,
    pub p2_b6_20_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_20_projektor_inspector_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B620ProjektorInspectorSpec> {
    ensure_schema_v6(schema_version, "p2_b6_20_projektor_inspector")?;
    let _ = expect_exact_object(node, "p2_b6_20_projektor_inspector", P2_B6_20_PROJEKTOR_INSPECTOR_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_20_projektor_inspector`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B305TruthOrConsequencesSecretCouncilSpec {
    pub damage_per_consequences: u64,
    pub op: String,
    pub p2_b3_05_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_05_truth_or_consequences_secret_council_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B305TruthOrConsequencesSecretCouncilSpec> {
    ensure_schema_v6(schema_version, "p2_b3_05_truth_or_consequences_secret_council")?;
    let _ = expect_exact_object(node, "p2_b3_05_truth_or_consequences_secret_council", P2_B3_05_TRUTH_OR_CONSEQUENCES_SECRET_COUNCIL_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_05_truth_or_consequences_secret_council`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B348MakeAnExampleSpec {
    pub op: String,
    pub p2_b3_48_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_48_make_an_example_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B348MakeAnExampleSpec> {
    ensure_schema_v6(schema_version, "p2_b3_48_make_an_example")?;
    let _ = expect_exact_object(node, "p2_b3_48_make_an_example", P2_B3_48_MAKE_AN_EXAMPLE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_48_make_an_example`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B706AegarTheFreezingFlameSpec {
    pub op: String,
    pub p2_b7_06_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_06_aegar_the_freezing_flame_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B706AegarTheFreezingFlameSpec> {
    ensure_schema_v6(schema_version, "p2_b7_06_aegar_the_freezing_flame")?;
    let _ = expect_exact_object(node, "p2_b7_06_aegar_the_freezing_flame", P2_B7_06_AEGAR_THE_FREEZING_FLAME_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_06_aegar_the_freezing_flame`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B727LilianasScroungerSpec {
    pub op: String,
    pub p2_b7_27_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_27_lilianas_scrounger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B727LilianasScroungerSpec> {
    ensure_schema_v6(schema_version, "p2_b7_27_lilianas_scrounger")?;
    let _ = expect_exact_object(node, "p2_b7_27_lilianas_scrounger", P2_B7_27_LILIANAS_SCROUNGER_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_27_lilianas_scrounger`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B560TimeToFeedSpec {
    pub op: String,
    pub p2_b5_60_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_60_time_to_feed_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B560TimeToFeedSpec> {
    ensure_schema_v6(schema_version, "p2_b5_60_time_to_feed")?;
    let _ = expect_exact_object(node, "p2_b5_60_time_to_feed", P2_B5_60_TIME_TO_FEED_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_60_time_to_feed`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B509SupportMissionSpec {
    pub op: String,
    pub p2_b5_09_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_09_support_mission_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B509SupportMissionSpec> {
    ensure_schema_v6(schema_version, "p2_b5_09_support_mission")?;
    let _ = expect_exact_object(node, "p2_b5_09_support_mission", P2_B5_09_SUPPORT_MISSION_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_09_support_mission`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B742DrownInFilthSpec {
    pub op: String,
    pub p2_b7_42_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_42_drown_in_filth_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B742DrownInFilthSpec> {
    ensure_schema_v6(schema_version, "p2_b7_42_drown_in_filth")?;
    let _ = expect_exact_object(node, "p2_b7_42_drown_in_filth", P2_B7_42_DROWN_IN_FILTH_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_42_drown_in_filth`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B359StitchInTimeSpec {
    pub op: String,
    pub p2_b3_59_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_59_stitch_in_time_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B359StitchInTimeSpec> {
    ensure_schema_v6(schema_version, "p2_b3_59_stitch_in_time")?;
    let _ = expect_exact_object(node, "p2_b3_59_stitch_in_time", P2_B3_59_STITCH_IN_TIME_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_59_stitch_in_time`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B546StandUnitedSpec {
    pub op: String,
    pub p2_b5_46_version: u64,
    pub player: String,
    pub power_delta: i64,
    pub scry_amount: u64,
    pub subtype: String,
    pub toughness_delta: i64,
}

pub fn parse_p2_b5_46_stand_united_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B546StandUnitedSpec> {
    ensure_schema_v6(schema_version, "p2_b5_46_stand_united")?;
    let _ = expect_exact_object(node, "p2_b5_46_stand_united", P2_B5_46_STAND_UNITED_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_46_stand_united`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B250RoseRaidJunkSpec {
    pub controller: String,
    pub op: String,
    pub p2_b2_50_version: u64,
}

pub fn parse_p2_b2_50_rose_raid_junk_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B250RoseRaidJunkSpec> {
    ensure_schema_v6(schema_version, "p2_b2_50_rose_raid_junk")?;
    let _ = expect_exact_object(node, "p2_b2_50_rose_raid_junk", P2_B2_50_ROSE_RAID_JUNK_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_50_rose_raid_junk`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B306WilfredMottUpkeepSpec {
    pub op: String,
    pub p2_b3_06_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_06_wilfred_mott_upkeep_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B306WilfredMottUpkeepSpec> {
    ensure_schema_v6(schema_version, "p2_b3_06_wilfred_mott_upkeep")?;
    let _ = expect_exact_object(node, "p2_b3_06_wilfred_mott_upkeep", P2_B3_06_WILFRED_MOTT_UPKEEP_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_06_wilfred_mott_upkeep`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05MotherlodeEtbEnergySpec {
    pub count_filter: String,
    pub op: String,
    pub p2_b1_w05_version: u64,
}

pub fn parse_p2_b1_w05_motherlode_etb_energy_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B1W05MotherlodeEtbEnergySpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_motherlode_etb_energy")?;
    let _ = expect_exact_object(node, "p2_b1_w05_motherlode_etb_energy", P2_B1_W05_MOTHERLODE_ETB_ENERGY_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b1_w05_motherlode_etb_energy`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W05MotherlodeAttackReflexiveSpec {
    pub energy_cost: u64,
    pub op: String,
    pub p2_b1_w05_version: u64,
    pub reflexive: bool,
}

pub fn parse_p2_b1_w05_motherlode_attack_reflexive_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B1W05MotherlodeAttackReflexiveSpec> {
    ensure_schema_v6(schema_version, "p2_b1_w05_motherlode_attack_reflexive")?;
    let _ = expect_exact_object(node, "p2_b1_w05_motherlode_attack_reflexive", P2_B1_W05_MOTHERLODE_ATTACK_REFLEXIVE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b1_w05_motherlode_attack_reflexive`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B518UnstableExperimentSpec {
    pub op: String,
    pub p2_b5_18_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_18_unstable_experiment_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B518UnstableExperimentSpec> {
    ensure_schema_v6(schema_version, "p2_b5_18_unstable_experiment")?;
    let _ = expect_exact_object(node, "p2_b5_18_unstable_experiment", P2_B5_18_UNSTABLE_EXPERIMENT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_18_unstable_experiment`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B249VeronicaFirstNonlandDiscardJunkSpec {
    pub controller: String,
    pub op: String,
    pub p2_b2_49_version: u64,
}

pub fn parse_p2_b2_49_veronica_first_nonland_discard_junk_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B249VeronicaFirstNonlandDiscardJunkSpec> {
    ensure_schema_v6(schema_version, "p2_b2_49_veronica_first_nonland_discard_junk")?;
    let _ = expect_exact_object(node, "p2_b2_49_veronica_first_nonland_discard_junk", P2_B2_49_VERONICA_FIRST_NONLAND_DISCARD_JUNK_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_49_veronica_first_nonland_discard_junk`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B229SorinDestroyReturnSpec {
    pub op: String,
    pub p2_b2_29_version: u64,
    pub targets: String,
}

pub fn parse_p2_b2_29_sorin_destroy_return_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B229SorinDestroyReturnSpec> {
    ensure_schema_v6(schema_version, "p2_b2_29_sorin_destroy_return")?;
    let _ = expect_exact_object(node, "p2_b2_29_sorin_destroy_return", P2_B2_29_SORIN_DESTROY_RETURN_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_29_sorin_destroy_return`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B711FlunkSpec {
    pub op: String,
    pub p2_b7_11_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_11_flunk_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B711FlunkSpec> {
    ensure_schema_v6(schema_version, "p2_b7_11_flunk")?;
    let _ = expect_exact_object(node, "p2_b7_11_flunk", P2_B7_11_FLUNK_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_11_flunk`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B228CavesOfAndrozaniCh23Spec {
    pub op: String,
    pub p2_b2_28_version: u64,
}

pub fn parse_p2_b2_28_caves_of_androzani_ch23_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B228CavesOfAndrozaniCh23Spec> {
    ensure_schema_v6(schema_version, "p2_b2_28_caves_of_androzani_ch23")?;
    let _ = expect_exact_object(node, "p2_b2_28_caves_of_androzani_ch23", P2_B2_28_CAVES_OF_ANDROZANI_CH23_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_28_caves_of_androzani_ch23`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B414HellishRebukeSpec {
    pub op: String,
    pub p2_b4_14_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_14_hellish_rebuke_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B414HellishRebukeSpec> {
    ensure_schema_v6(schema_version, "p2_b4_14_hellish_rebuke")?;
    let _ = expect_exact_object(node, "p2_b4_14_hellish_rebuke", P2_B4_14_HELLISH_REBUKE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b4_14_hellish_rebuke`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B607TrueheartTwinsExertSpec {
    pub op: String,
    pub p2_b6_07_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_07_trueheart_twins_exert_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B607TrueheartTwinsExertSpec> {
    ensure_schema_v6(schema_version, "p2_b6_07_trueheart_twins_exert")?;
    let _ = expect_exact_object(node, "p2_b6_07_trueheart_twins_exert", P2_B6_07_TRUEHEART_TWINS_EXERT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_07_trueheart_twins_exert`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B607TrueheartTwinsPumpSpec {
    pub op: String,
    pub p2_b6_07_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_07_trueheart_twins_pump_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B607TrueheartTwinsPumpSpec> {
    ensure_schema_v6(schema_version, "p2_b6_07_trueheart_twins_pump")?;
    let _ = expect_exact_object(node, "p2_b6_07_trueheart_twins_pump", P2_B6_07_TRUEHEART_TWINS_PUMP_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_07_trueheart_twins_pump`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B229TezzeretAnimateArtifactSpec {
    pub op: String,
    pub p2_b2_29_version: u64,
    pub target: String,
}

pub fn parse_p2_b2_29_tezzeret_animate_artifact_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B229TezzeretAnimateArtifactSpec> {
    ensure_schema_v6(schema_version, "p2_b2_29_tezzeret_animate_artifact")?;
    let _ = expect_exact_object(node, "p2_b2_29_tezzeret_animate_artifact", P2_B2_29_TEZZERET_ANIMATE_ARTIFACT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_29_tezzeret_animate_artifact`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B311SparkshaperVisionaryAnimateSpec {
    pub card_types: Vec<String>,
    pub colors: Vec<String>,
    pub keywords: Vec<String>,
    pub op: String,
    pub p2_b3_11_version: u64,
    pub power: u64,
    pub scry_count: u64,
    pub subtypes: Vec<String>,
    pub toughness: u64,
}

pub fn parse_p2_b3_11_sparkshaper_visionary_animate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B311SparkshaperVisionaryAnimateSpec> {
    ensure_schema_v6(schema_version, "p2_b3_11_sparkshaper_visionary_animate")?;
    let _ = expect_exact_object(node, "p2_b3_11_sparkshaper_visionary_animate", P2_B3_11_SPARKSHAPER_VISIONARY_ANIMATE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_11_sparkshaper_visionary_animate`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B216RiverSongsDiaryImprintSpec {
    pub op: String,
    pub p2_b2_16_version: u64,
}

pub fn parse_p2_b2_16_river_songs_diary_imprint_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B216RiverSongsDiaryImprintSpec> {
    ensure_schema_v6(schema_version, "p2_b2_16_river_songs_diary_imprint")?;
    let _ = expect_exact_object(node, "p2_b2_16_river_songs_diary_imprint", P2_B2_16_RIVER_SONGS_DIARY_IMPRINT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_16_river_songs_diary_imprint`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B216RiverSongsDiaryUpkeepCastSpec {
    pub minimum_exiled: u64,
    pub op: String,
    pub optional: bool,
    pub p2_b2_16_version: u64,
}

pub fn parse_p2_b2_16_river_songs_diary_upkeep_cast_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B216RiverSongsDiaryUpkeepCastSpec> {
    ensure_schema_v6(schema_version, "p2_b2_16_river_songs_diary_upkeep_cast")?;
    let _ = expect_exact_object(node, "p2_b2_16_river_songs_diary_upkeep_cast", P2_B2_16_RIVER_SONGS_DIARY_UPKEEP_CAST_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_16_river_songs_diary_upkeep_cast`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B630ForayOfOrcsSpec {
    pub op: String,
    pub p2_b6_30_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_30_foray_of_orcs_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B630ForayOfOrcsSpec> {
    ensure_schema_v6(schema_version, "p2_b6_30_foray_of_orcs")?;
    let _ = expect_exact_object(node, "p2_b6_30_foray_of_orcs", P2_B6_30_FORAY_OF_ORCS_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_30_foray_of_orcs`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B737MomirVigGreenSpec {
    pub op: String,
    pub p2_b7_37_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_37_momir_vig_green_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B737MomirVigGreenSpec> {
    ensure_schema_v6(schema_version, "p2_b7_37_momir_vig_green")?;
    let _ = expect_exact_object(node, "p2_b7_37_momir_vig_green", P2_B7_37_MOMIR_VIG_GREEN_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_37_momir_vig_green`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B737MomirVigBlueSpec {
    pub op: String,
    pub p2_b7_37_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_37_momir_vig_blue_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B737MomirVigBlueSpec> {
    ensure_schema_v6(schema_version, "p2_b7_37_momir_vig_blue")?;
    let _ = expect_exact_object(node, "p2_b7_37_momir_vig_blue", P2_B7_37_MOMIR_VIG_BLUE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_37_momir_vig_blue`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B310HatcherySliverReplicateSpec {
    pub mana_cost: String,
    pub op: String,
    pub p2_b3_10_version: u64,
}

pub fn parse_p2_b3_10_hatchery_sliver_replicate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B310HatcherySliverReplicateSpec> {
    ensure_schema_v6(schema_version, "p2_b3_10_hatchery_sliver_replicate")?;
    let _ = expect_exact_object(node, "p2_b3_10_hatchery_sliver_replicate", P2_B3_10_HATCHERY_SLIVER_REPLICATE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_10_hatchery_sliver_replicate`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B740SavraBlackSacrificeSpec {
    pub op: String,
    pub p2_b7_40_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_40_savra_black_sacrifice_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B740SavraBlackSacrificeSpec> {
    ensure_schema_v6(schema_version, "p2_b7_40_savra_black_sacrifice")?;
    let _ = expect_exact_object(node, "p2_b7_40_savra_black_sacrifice", P2_B7_40_SAVRA_BLACK_SACRIFICE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_40_savra_black_sacrifice`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B740SavraGreenSacrificeSpec {
    pub op: String,
    pub p2_b7_40_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_40_savra_green_sacrifice_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B740SavraGreenSacrificeSpec> {
    ensure_schema_v6(schema_version, "p2_b7_40_savra_green_sacrifice")?;
    let _ = expect_exact_object(node, "p2_b7_40_savra_green_sacrifice", P2_B7_40_SAVRA_GREEN_SACRIFICE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_40_savra_green_sacrifice`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B741BrightflameSpec {
    pub op: String,
    pub p2_b7_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_41_brightflame_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B741BrightflameSpec> {
    ensure_schema_v6(schema_version, "p2_b7_41_brightflame")?;
    let _ = expect_exact_object(node, "p2_b7_41_brightflame", P2_B7_41_BRIGHTFLAME_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_41_brightflame`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B437ArahboEminenceSpec {
    pub op: String,
    pub p2_b4_37_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_37_arahbo_eminence_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B437ArahboEminenceSpec> {
    ensure_schema_v6(schema_version, "p2_b4_37_arahbo_eminence")?;
    let _ = expect_exact_object(node, "p2_b4_37_arahbo_eminence", P2_B4_37_ARAHBO_EMINENCE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b4_37_arahbo_eminence`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B437ArahboAttackSpec {
    pub op: String,
    pub p2_b4_37_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_37_arahbo_attack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B437ArahboAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b4_37_arahbo_attack")?;
    let _ = expect_exact_object(node, "p2_b4_37_arahbo_attack", P2_B4_37_ARAHBO_ATTACK_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b4_37_arahbo_attack`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B230FloodOfMarsAttackSpec {
    pub counter: String,
    pub op: String,
    pub p2_b2_30_version: u64,
}

pub fn parse_p2_b2_30_flood_of_mars_attack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B230FloodOfMarsAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b2_30_flood_of_mars_attack")?;
    let _ = expect_exact_object(node, "p2_b2_30_flood_of_mars_attack", P2_B2_30_FLOOD_OF_MARS_ATTACK_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_30_flood_of_mars_attack`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B118ExperimentTwelvePowerCountersSpec {
    pub counter: String,
    pub op: String,
    pub p2_b1_18_version: u64,
}

pub fn parse_p2_b1_18_experiment_twelve_power_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B118ExperimentTwelvePowerCountersSpec> {
    ensure_schema_v6(schema_version, "p2_b1_18_experiment_twelve_power_counters")?;
    let _ = expect_exact_object(node, "p2_b1_18_experiment_twelve_power_counters", P2_B1_18_EXPERIMENT_TWELVE_POWER_COUNTERS_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b1_18_experiment_twelve_power_counters`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B327EnterTheGodEternalsSpec {
    pub op: String,
    pub p2_b3_27_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_27_enter_the_god_eternals_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B327EnterTheGodEternalsSpec> {
    ensure_schema_v6(schema_version, "p2_b3_27_enter_the_god_eternals")?;
    let _ = expect_exact_object(node, "p2_b3_27_enter_the_god_eternals", P2_B3_27_ENTER_THE_GOD_ETERNALS_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_27_enter_the_god_eternals`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B209HakbalCombatMerfolkExploreSpec {
    pub op: String,
    pub p2_b2_09_version: u64,
}

pub fn parse_p2_b2_09_hakbal_combat_merfolk_explore_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B209HakbalCombatMerfolkExploreSpec> {
    ensure_schema_v6(schema_version, "p2_b2_09_hakbal_combat_merfolk_explore")?;
    let _ = expect_exact_object(node, "p2_b2_09_hakbal_combat_merfolk_explore", P2_B2_09_HAKBAL_COMBAT_MERFOLK_EXPLORE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_09_hakbal_combat_merfolk_explore`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B209HakbalAttackLandOrDrawSpec {
    pub op: String,
    pub p2_b2_09_version: u64,
}

pub fn parse_p2_b2_09_hakbal_attack_land_or_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B209HakbalAttackLandOrDrawSpec> {
    ensure_schema_v6(schema_version, "p2_b2_09_hakbal_attack_land_or_draw")?;
    let _ = expect_exact_object(node, "p2_b2_09_hakbal_attack_land_or_draw", P2_B2_09_HAKBAL_ATTACK_LAND_OR_DRAW_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_09_hakbal_attack_land_or_draw`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B515CruelAllianceSpec {
    pub op: String,
    pub p2_b5_15_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_15_cruel_alliance_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B515CruelAllianceSpec> {
    ensure_schema_v6(schema_version, "p2_b5_15_cruel_alliance")?;
    let _ = expect_exact_object(node, "p2_b5_15_cruel_alliance", P2_B5_15_CRUEL_ALLIANCE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_15_cruel_alliance`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B728MassManipulationSpec {
    pub op: String,
    pub p2_b7_28_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_28_mass_manipulation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B728MassManipulationSpec> {
    ensure_schema_v6(schema_version, "p2_b7_28_mass_manipulation")?;
    let _ = expect_exact_object(node, "p2_b7_28_mass_manipulation", P2_B7_28_MASS_MANIPULATION_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_28_mass_manipulation`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B207NacatlAttackCopiesSpec {
    pub op: String,
    pub p2_b2_07_version: u64,
}

pub fn parse_p2_b2_07_nacatl_attack_copies_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B207NacatlAttackCopiesSpec> {
    ensure_schema_v6(schema_version, "p2_b2_07_nacatl_attack_copies")?;
    let _ = expect_exact_object(node, "p2_b2_07_nacatl_attack_copies", P2_B2_07_NACATL_ATTACK_COPIES_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_07_nacatl_attack_copies`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B306ZygonInfiltratorBodyPrintSpec {
    pub op: String,
    pub p2_b3_06_version: u64,
    pub player: String,
    pub timing: String,
}

pub fn parse_p2_b3_06_zygon_infiltrator_body_print_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B306ZygonInfiltratorBodyPrintSpec> {
    ensure_schema_v6(schema_version, "p2_b3_06_zygon_infiltrator_body_print")?;
    let _ = expect_exact_object(node, "p2_b3_06_zygon_infiltrator_body_print", P2_B3_06_ZYGON_INFILTRATOR_BODY_PRINT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_06_zygon_infiltrator_body_print`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B701TaintedIndulgenceSpec {
    pub op: String,
    pub p2_b7_01_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_01_tainted_indulgence_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B701TaintedIndulgenceSpec> {
    ensure_schema_v6(schema_version, "p2_b7_01_tainted_indulgence")?;
    let _ = expect_exact_object(node, "p2_b7_01_tainted_indulgence", P2_B7_01_TAINTED_INDULGENCE_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_01_tainted_indulgence`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B543SoldOutSpec {
    pub op: String,
    pub p2_b5_43_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_43_sold_out_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B543SoldOutSpec> {
    ensure_schema_v6(schema_version, "p2_b5_43_sold_out")?;
    let _ = expect_exact_object(node, "p2_b5_43_sold_out", P2_B5_43_SOLD_OUT_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_43_sold_out`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B228EleventhHourCh2Spec {
    pub op: String,
    pub p2_b2_28_version: u64,
}

pub fn parse_p2_b2_28_eleventh_hour_ch2_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B228EleventhHourCh2Spec> {
    ensure_schema_v6(schema_version, "p2_b2_28_eleventh_hour_ch2")?;
    let _ = expect_exact_object(node, "p2_b2_28_eleventh_hour_ch2", P2_B2_28_ELEVENTH_HOUR_CH2_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_28_eleventh_hour_ch2`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B228EleventhHourCh3Spec {
    pub op: String,
    pub p2_b2_28_version: u64,
}

pub fn parse_p2_b2_28_eleventh_hour_ch3_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B228EleventhHourCh3Spec> {
    ensure_schema_v6(schema_version, "p2_b2_28_eleventh_hour_ch3")?;
    let _ = expect_exact_object(node, "p2_b2_28_eleventh_hour_ch3", P2_B2_28_ELEVENTH_HOUR_CH3_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_28_eleventh_hour_ch3`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B215RenegadeSilentEndStepSpec {
    pub op: String,
    pub p2_b2_15_version: u64,
}

pub fn parse_p2_b2_15_renegade_silent_end_step_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B215RenegadeSilentEndStepSpec> {
    ensure_schema_v6(schema_version, "p2_b2_15_renegade_silent_end_step")?;
    let _ = expect_exact_object(node, "p2_b2_15_renegade_silent_end_step", P2_B2_15_RENEGADE_SILENT_END_STEP_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_15_renegade_silent_end_step`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B631EntsFurySpec {
    pub op: String,
    pub p2_b6_31_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_31_ents_fury_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B631EntsFurySpec> {
    ensure_schema_v6(schema_version, "p2_b6_31_ents_fury")?;
    let _ = expect_exact_object(node, "p2_b6_31_ents_fury", P2_B6_31_ENTS_FURY_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_31_ents_fury`: {err}"))
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B602BleedDrySpec {
    pub op: String,
    pub p2_b6_02_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_02_bleed_dry_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B602BleedDrySpec> {
    ensure_schema_v6(schema_version, "p2_b6_02_bleed_dry")?;
    let _ = expect_exact_object(node, "p2_b6_02_bleed_dry", P2_B6_02_BLEED_DRY_KEYS)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_02_bleed_dry`: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Unit Tests (10 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6() {
        let node = json!({"op": "p2_b6_42_hexgold_slash", "p2_b6_42_version": 1, "player": "$controller"});
        assert!(parse_p2_b6_42_hexgold_slash_spec(5, &node).is_err());
        assert!(parse_p2_b6_42_hexgold_slash_spec(6, &node).is_ok());
    }

    #[test]
    fn has_exact_keys_rejects_missing_and_extra_keys() {
        let ok_val = json!({"op": "x", "p2_b2_28_version": 1});
        let miss_val = json!({"op": "x"});
        let extra_val = json!({"op": "x", "p2_b2_28_version": 1, "extra": true});
        assert!(has_exact_keys(ok_val.as_object().unwrap(), P2_B2_28_CAVES_OF_ANDROZANI_CH23_KEYS));
        assert!(!has_exact_keys(miss_val.as_object().unwrap(), P2_B2_28_CAVES_OF_ANDROZANI_CH23_KEYS));
        assert!(!has_exact_keys(extra_val.as_object().unwrap(), P2_B2_28_CAVES_OF_ANDROZANI_CH23_KEYS));
    }

    #[test]
    fn parses_animated_keyword_stats_with_scry_spec() {
        let node = json!({"card_types": ["Creature"], "colors": ["U"], "keywords": ["Flying", "Hexproof"], "op": "p2_b3_11_sparkshaper_visionary_animate", "p2_b3_11_version": 1, "power": 3, "scry_count": 1, "subtypes": ["Bird"], "toughness": 3});
        let spec = parse_p2_b3_11_sparkshaper_visionary_animate_spec(6, &node).unwrap();
        assert_eq!(spec.card_types, vec!["Creature"]);
        assert_eq!(spec.colors, vec!["U"]);
        assert_eq!(spec.keywords, vec!["Flying", "Hexproof"]);
        assert_eq!(spec.subtypes, vec!["Bird"]);
        assert_eq!(spec.power, 3);
        assert_eq!(spec.toughness, 3);
        assert_eq!(spec.scry_count, 1);
    }

    #[test]
    fn parses_subtype_pump_and_scry_spec() {
        let node = json!({"op": "p2_b5_46_stand_united", "p2_b5_46_version": 1, "player": "$controller", "power_delta": 2, "scry_amount": 2, "subtype": "ally", "toughness_delta": 2});
        let spec = parse_p2_b5_46_stand_united_spec(6, &node).unwrap();
        assert_eq!(spec.subtype, "ally");
        assert_eq!(spec.power_delta, 2);
        assert_eq!(spec.toughness_delta, 2);
        assert_eq!(spec.scry_amount, 2);
    }

    #[test]
    fn parses_energy_and_reflexive_trigger_specs() {
        let etb = json!({"count_filter": "opponent_nonbasic_lands", "op": "p2_b1_w05_motherlode_etb_energy", "p2_b1_w05_version": 1});
        let etb_spec = parse_p2_b1_w05_motherlode_etb_energy_spec(6, &etb).unwrap();
        assert_eq!(etb_spec.count_filter, "opponent_nonbasic_lands");
        let atk = json!({"energy_cost": 4, "op": "p2_b1_w05_motherlode_attack_reflexive", "p2_b1_w05_version": 1, "reflexive": true});
        let atk_spec = parse_p2_b1_w05_motherlode_attack_reflexive_spec(6, &atk).unwrap();
        assert_eq!(atk_spec.energy_cost, 4);
        assert!(atk_spec.reflexive);
    }

    #[test]
    fn parses_upkeep_threshold_and_vote_damage_specs() {
        let cast = json!({"minimum_exiled": 4, "op": "p2_b2_16_river_songs_diary_upkeep_cast", "optional": true, "p2_b2_16_version": 1});
        let cast_spec = parse_p2_b2_16_river_songs_diary_upkeep_cast_spec(6, &cast).unwrap();
        assert_eq!(cast_spec.minimum_exiled, 4);
        assert!(cast_spec.optional);
        let vote = json!({"damage_per_consequences": 3, "op": "p2_b3_05_truth_or_consequences_secret_council", "p2_b3_05_version": 1, "player": "$controller"});
        let vote_spec = parse_p2_b3_05_truth_or_consequences_secret_council_spec(6, &vote).unwrap();
        assert_eq!(vote_spec.damage_per_consequences, 3);
    }

    #[test]
    fn parses_counter_mana_cost_and_timing_specs() {
        let flood = json!({"counter": "flood", "op": "p2_b2_30_flood_of_mars_attack", "p2_b2_30_version": 1});
        assert_eq!(parse_p2_b2_30_flood_of_mars_attack_spec(6, &flood).unwrap().counter, "flood");
        let rep = json!({"mana_cost": "{1}{G}", "op": "p2_b3_10_hatchery_sliver_replicate", "p2_b3_10_version": 1});
        assert_eq!(parse_p2_b3_10_hatchery_sliver_replicate_spec(6, &rep).unwrap().mana_cost, "{1}{G}");
        let copy = json!({"op": "p2_b3_06_zygon_infiltrator_body_print", "p2_b3_06_version": 1, "player": "$controller", "timing": "sorcery"});
        assert_eq!(parse_p2_b3_06_zygon_infiltrator_body_print_spec(6, &copy).unwrap().timing, "sorcery");
    }

    #[test]
    fn parses_target_and_controller_marker_specs() {
        let tgts = json!({"op": "p2_b2_29_sorin_destroy_return", "p2_b2_29_version": 1, "targets": "$targets"});
        assert_eq!(parse_p2_b2_29_sorin_destroy_return_spec(6, &tgts).unwrap().targets, "$targets");
        let tgt = json!({"op": "p2_b2_29_tezzeret_animate_artifact", "p2_b2_29_version": 1, "target": "$target"});
        assert_eq!(parse_p2_b2_29_tezzeret_animate_artifact_spec(6, &tgt).unwrap().target, "$target");
        let ctrl = json!({"controller": "$controller", "op": "p2_b2_50_rose_raid_junk", "p2_b2_50_version": 1});
        assert_eq!(parse_p2_b2_50_rose_raid_junk_spec(6, &ctrl).unwrap().controller, "$controller");
    }

    #[test]
    fn rejects_extra_field_and_wrong_op() {
        let extra = json!({"op": "p2_b6_02_bleed_dry", "p2_b6_02_version": 1, "player": "$controller", "unknown": 1});
        assert!(parse_p2_b6_02_bleed_dry_spec(6, &extra).is_err());
        let wrong_op = json!({"op": "other_op", "p2_b6_02_version": 1, "player": "$controller"});
        assert!(parse_p2_b6_02_bleed_dry_spec(6, &wrong_op).is_err());
    }

    #[test]
    fn classifies_all_ops_into_neutral_shared_mechanic_families() {
        assert_eq!(BULK_P2_08_OP_CLASSIFICATIONS.len(), 53);
        for (op, expected) in BULK_P2_08_OP_CLASSIFICATIONS {
            assert_eq!(classify_bulk_p2_08_op(op), Some(*expected));
        }
        assert_eq!(classify_bulk_p2_08_op("unknown_op"), None);
    }
}
