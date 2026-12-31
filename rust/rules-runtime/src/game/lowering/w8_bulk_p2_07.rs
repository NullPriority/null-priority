//! W8_HOOKLIST:
//! Additive Wave 8U zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `p2_b*` legacy custom-op cards (`oracle_id` hex prefix `0`..`3`,
//! sorted ascending slice `[45:90]`, 57 distinct opcodes, 45/45 cards joined with
//! `corpus_enriched_jsonl`).
//!
//! Each legacy opcode is classified into a neutral `SharedMechanicFamily`
//! target family with zero card-name dispatch, strict
//! `serde(deny_unknown_fields)` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered `p2_b*` opcodes (57 distinct across 45 cards):
//!  1. `p2_b1_13_tangletrove_kelp_animate_clues` (1 card(s)) -> `P2B113TangletroveKelpAnimateCluesSpec` [TokenOrCopyCreation]
//!  2. `p2_b1_15_plasma_caster_coin_exile_or_damage` (1 card(s)) -> `P2B115PlasmaCasterCoinExileOrDamageSpec` [DamageOrCombatFight]
//!  3. `p2_b1_17_t45_upkeep_pay_energy` (1 card(s)) -> `P2B117T45UpkeepPayEnergySpec` [ResourceOrLifeDelta]
//!  4. `p2_b1_19_locker_grant_escape` (1 card(s)) -> `P2B119LockerGrantEscapeSpec` [GraveyardRecursionOrTrigger]
//!  5. `p2_b2_06_next_face_down_cost_reduction` (1 card(s)) -> `P2B206NextFaceDownCostReductionSpec` [ResourceOrLifeDelta]
//!  6. `p2_b2_08_clavileno_attack_bless` (1 card(s)) -> `P2B208ClavilenoAttackBlessSpec` [CombatStateOrDeclaration]
//!  7. `p2_b2_08_clavileno_demon_dies` (1 card(s)) -> `P2B208ClavilenoDemonDiesSpec` [GraveyardRecursionOrTrigger]
//!  8. `p2_b2_09_narfi_chapter_1_exile` (1 card(s)) -> `P2B209NarfiChapter1ExileSpec` [ExileOrImpulseZoneMove]
//!  9. `p2_b2_09_narfi_chapter_1_mill` (1 card(s)) -> `P2B209NarfiChapter1MillSpec` [GraveyardRecursionOrTrigger]
//! 10. `p2_b2_09_narfi_chapter_23_grant_cast` (1 card(s)) -> `P2B209NarfiChapter23GrantCastSpec` [ModalChoiceOrStateShift]
//! 11. `p2_b2_10_xolatoyac_end_step_untap_with_counters` (1 card(s)) -> `P2B210XolatoyacEndStepUntapWithCountersSpec` [CounterManipulation]
//! 12. `p2_b2_10_xolatoyac_flood_land` (1 card(s)) -> `P2B210XolatoyacFloodLandSpec` [GenericCustomOpcodeLowering]
//! 13. `p2_b2_11_cult_of_skaro_attack` (1 card(s)) -> `P2B211CultOfSkaroAttackSpec` [CombatStateOrDeclaration]
//! 14. `p2_b2_11_cyber_conversion` (1 card(s)) -> `P2B211CyberConversionSpec` [GenericCustomOpcodeLowering]
//! 15. `p2_b2_18_girl_chapter_1` (1 card(s)) -> `P2B218GirlChapter1Spec` [ModalChoiceOrStateShift]
//! 16. `p2_b2_18_girl_chapter_2` (1 card(s)) -> `P2B218GirlChapter2Spec` [ModalChoiceOrStateShift]
//! 17. `p2_b2_18_girl_chapter_3` (1 card(s)) -> `P2B218GirlChapter3Spec` [ModalChoiceOrStateShift]
//! 18. `p2_b2_19_mesmerist_grant_skulk_and_goad` (1 card(s)) -> `P2B219MesmeristGrantSkulkAndGoadSpec` [CombatStateOrDeclaration]
//! 19. `p2_b2_19_mesmerist_skulk_damage_counter_draw` (1 card(s)) -> `P2B219MesmeristSkulkDamageCounterDrawSpec` [CounterManipulation]
//! 20. `p2_b2_27_optional_planeswalk` (1 card(s)) -> `P2B227OptionalPlaneswalkSpec` [ModalChoiceOrStateShift]
//! 21. `p2_b2_31_rose_tyler_bad_wolf` (1 card(s)) -> `P2B231RoseTylerBadWolfSpec` [GenericCustomOpcodeLowering]
//! 22. `p2_b2_32_vault_87_ch2` (1 card(s)) -> `P2B232Vault87Ch2Spec` [GenericCustomOpcodeLowering]
//! 23. `p2_b2_37_midnight_crusader_shuttle_villainous` (1 card(s)) -> `P2B237MidnightCrusaderShuttleVillainousSpec` [CombatStateOrDeclaration]
//! 24. `p2_b2_43_adipose_offspring_etb` (1 card(s)) -> `P2B243AdiposeOffspringEtbSpec` [TokenOrCopyCreation]
//! 25. `p2_b2_48_everything_comes_to_dust` (1 card(s)) -> `P2B248EverythingComesToDustSpec` [GenericCustomOpcodeLowering]
//! 26. `p2_b3_15_gilraen_blink` (1 card(s)) -> `P2B315GilraenBlinkSpec` [ExileOrImpulseZoneMove]
//! 27. `p2_b3_32_anrakyr_the_traveller_attack` (1 card(s)) -> `P2B332AnrakyrTheTravellerAttackSpec` [CombatStateOrDeclaration]
//! 28. `p2_b3_38_triarch_stalker_relay` (1 card(s)) -> `P2B338TriarchStalkerRelaySpec` [GenericCustomOpcodeLowering]
//! 29. `p2_b3_41_psionic_ritual_exile_self` (1 card(s)) -> `P2B341PsionicRitualExileSelfSpec` [ExileOrImpulseZoneMove]
//! 30. `p2_b3_41_psionic_ritual_replicate` (1 card(s)) -> `P2B341PsionicRitualReplicateSpec` [TokenOrCopyCreation]
//! 31. `p2_b3_41_psionic_ritual_resolve` (1 card(s)) -> `P2B341PsionicRitualResolveSpec` [GenericCustomOpcodeLowering]
//! 32. `p2_b3_43_cryptic_pursuit_dies` (1 card(s)) -> `P2B343CrypticPursuitDiesSpec` [GraveyardRecursionOrTrigger]
//! 33. `p2_b4_53_order_of_succession_direction` (1 card(s)) -> `P2B453OrderOfSuccessionDirectionSpec` [GenericCustomOpcodeLowering]
//! 34. `p2_b4_54_serene_master` (1 card(s)) -> `P2B454SereneMasterSpec` [GenericCustomOpcodeLowering]
//! 35. `p2_b4_60_ruhan_of_the_fomori` (1 card(s)) -> `P2B460RuhanOfTheFomoriSpec` [GenericCustomOpcodeLowering]
//! 36. `p2_b5_01_scattering_stroke` (1 card(s)) -> `P2B501ScatteringStrokeSpec` [ModalChoiceOrStateShift]
//! 37. `p2_b5_05_cantankerous_captain` (1 card(s)) -> `P2B505CantankerousCaptainSpec` [GenericCustomOpcodeLowering]
//! 38. `p2_b5_18_we_say_thee_nay` (1 card(s)) -> `P2B518WeSayTheeNaySpec` [GenericCustomOpcodeLowering]
//! 39. `p2_b5_31_powerful_broker` (1 card(s)) -> `P2B531PowerfulBrokerSpec` [StatModificationOrKeywordGrant]
//! 40. `p2_b5_35_x23_deadly_weapon` (1 card(s)) -> `P2B535X23DeadlyWeaponSpec` [GraveyardRecursionOrTrigger]
//! 41. `p2_b5_42_heartless_act` (1 card(s)) -> `P2B542HeartlessActSpec` [GenericCustomOpcodeLowering]
//! 42. `p2_b5_42_heartless_act_destroy` (1 card(s)) -> `P2B542HeartlessActDestroySpec` [GenericCustomOpcodeLowering]
//! 43. `p2_b5_42_heartless_act_remove` (1 card(s)) -> `P2B542HeartlessActRemoveSpec` [GenericCustomOpcodeLowering]
//! 44. `p2_b5_54_fatal_fissure` (1 card(s)) -> `P2B554FatalFissureSpec` [GenericCustomOpcodeLowering]
//! 45. `p2_b5_58_sahagin_trigger` (1 card(s)) -> `P2B558SahaginTriggerSpec` [GenericCustomOpcodeLowering]
//! 46. `p2_b5_59_joraga_invocation` (1 card(s)) -> `P2B559JoragaInvocationSpec` [GenericCustomOpcodeLowering]
//! 47. `p2_b6_21_steer_clear` (1 card(s)) -> `P2B621SteerClearSpec` [GenericCustomOpcodeLowering]
//! 48. `p2_b6_25_boros_strike_captain` (1 card(s)) -> `P2B625BorosStrikeCaptainSpec` [DamageOrCombatFight]
//! 49. `p2_b6_27_fear_fire_foes` (1 card(s)) -> `P2B627FearFireFoesSpec` [GenericCustomOpcodeLowering]
//! 50. `p2_b6_35_elrond_scry_counters` (1 card(s)) -> `P2B635ElrondScryCountersSpec` [CounterManipulation]
//! 51. `p2_b6_35_elrond_target_draw` (1 card(s)) -> `P2B635ElrondTargetDrawSpec` [LibrarySelectionOrCardAdvantage]
//! 52. `p2_b6_53_spark_of_creativity` (1 card(s)) -> `P2B653SparkOfCreativitySpec` [GenericCustomOpcodeLowering]
//! 53. `p2_b6_55_cry_of_the_carnarium` (1 card(s)) -> `P2B655CryOfTheCarnariumSpec` [GenericCustomOpcodeLowering]
//! 54. `p2_b6_57_banishing_slash` (1 card(s)) -> `P2B657BanishingSlashSpec` [ExileOrImpulseZoneMove]
//! 55. `p2_b7_03_consuming_tide` (1 card(s)) -> `P2B703ConsumingTideSpec` [GenericCustomOpcodeLowering]
//! 56. `p2_b7_26_settle_the_score` (1 card(s)) -> `P2B726SettleTheScoreSpec` [GenericCustomOpcodeLowering]
//! 57. `p2_b7_29_lucky_clover` (1 card(s)) -> `P2B729LuckyCloverSpec` [GenericCustomOpcodeLowering]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! no placeholder macros, zero card-name dispatch, zero dropped clauses.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_07;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b1_13_tangletrove_kelp_animate_clues" => `super::w8_bulk_p2_07::parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(ctx.schema_version, node)`
//!      - "p2_b1_15_plasma_caster_coin_exile_or_damage" => `super::w8_bulk_p2_07::parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(ctx.schema_version, node)`
//!      - "p2_b1_17_t45_upkeep_pay_energy" => `super::w8_bulk_p2_07::parse_p2_b1_17_t45_upkeep_pay_energy_spec(ctx.schema_version, node)`
//!      - "p2_b1_19_locker_grant_escape" => `super::w8_bulk_p2_07::parse_p2_b1_19_locker_grant_escape_spec(ctx.schema_version, node)`
//!      - "p2_b2_06_next_face_down_cost_reduction" => `super::w8_bulk_p2_07::parse_p2_b2_06_next_face_down_cost_reduction_spec(ctx.schema_version, node)`
//!      - "p2_b2_08_clavileno_attack_bless" => `super::w8_bulk_p2_07::parse_p2_b2_08_clavileno_attack_bless_spec(ctx.schema_version, node)`
//!      - "p2_b2_08_clavileno_demon_dies" => `super::w8_bulk_p2_07::parse_p2_b2_08_clavileno_demon_dies_spec(ctx.schema_version, node)`
//!      - "p2_b2_09_narfi_chapter_1_exile" => `super::w8_bulk_p2_07::parse_p2_b2_09_narfi_chapter_1_exile_spec(ctx.schema_version, node)`
//!      - "p2_b2_09_narfi_chapter_1_mill" => `super::w8_bulk_p2_07::parse_p2_b2_09_narfi_chapter_1_mill_spec(ctx.schema_version, node)`
//!      - "p2_b2_09_narfi_chapter_23_grant_cast" => `super::w8_bulk_p2_07::parse_p2_b2_09_narfi_chapter_23_grant_cast_spec(ctx.schema_version, node)`
//!      - "p2_b2_10_xolatoyac_end_step_untap_with_counters" => `super::w8_bulk_p2_07::parse_p2_b2_10_xolatoyac_end_step_untap_with_counters_spec(ctx.schema_version, node)`
//!      - "p2_b2_10_xolatoyac_flood_land" => `super::w8_bulk_p2_07::parse_p2_b2_10_xolatoyac_flood_land_spec(ctx.schema_version, node)`
//!      - "p2_b2_11_cult_of_skaro_attack" => `super::w8_bulk_p2_07::parse_p2_b2_11_cult_of_skaro_attack_spec(ctx.schema_version, node)`
//!      - "p2_b2_11_cyber_conversion" => `super::w8_bulk_p2_07::parse_p2_b2_11_cyber_conversion_spec(ctx.schema_version, node)`
//!      - "p2_b2_18_girl_chapter_1" => `super::w8_bulk_p2_07::parse_p2_b2_18_girl_chapter_1_spec(ctx.schema_version, node)`
//!      - "p2_b2_18_girl_chapter_2" => `super::w8_bulk_p2_07::parse_p2_b2_18_girl_chapter_2_spec(ctx.schema_version, node)`
//!      - "p2_b2_18_girl_chapter_3" => `super::w8_bulk_p2_07::parse_p2_b2_18_girl_chapter_3_spec(ctx.schema_version, node)`
//!      - "p2_b2_19_mesmerist_grant_skulk_and_goad" => `super::w8_bulk_p2_07::parse_p2_b2_19_mesmerist_grant_skulk_and_goad_spec(ctx.schema_version, node)`
//!      - "p2_b2_19_mesmerist_skulk_damage_counter_draw" => `super::w8_bulk_p2_07::parse_p2_b2_19_mesmerist_skulk_damage_counter_draw_spec(ctx.schema_version, node)`
//!      - "p2_b2_27_optional_planeswalk" => `super::w8_bulk_p2_07::parse_p2_b2_27_optional_planeswalk_spec(ctx.schema_version, node)`
//!      - "p2_b2_31_rose_tyler_bad_wolf" => `super::w8_bulk_p2_07::parse_p2_b2_31_rose_tyler_bad_wolf_spec(ctx.schema_version, node)`
//!      - "p2_b2_32_vault_87_ch2" => `super::w8_bulk_p2_07::parse_p2_b2_32_vault_87_ch2_spec(ctx.schema_version, node)`
//!      - "p2_b2_37_midnight_crusader_shuttle_villainous" => `super::w8_bulk_p2_07::parse_p2_b2_37_midnight_crusader_shuttle_villainous_spec(ctx.schema_version, node)`
//!      - "p2_b2_43_adipose_offspring_etb" => `super::w8_bulk_p2_07::parse_p2_b2_43_adipose_offspring_etb_spec(ctx.schema_version, node)`
//!      - "p2_b2_48_everything_comes_to_dust" => `super::w8_bulk_p2_07::parse_p2_b2_48_everything_comes_to_dust_spec(ctx.schema_version, node)`
//!      - "p2_b3_15_gilraen_blink" => `super::w8_bulk_p2_07::parse_p2_b3_15_gilraen_blink_spec(ctx.schema_version, node)`
//!      - "p2_b3_32_anrakyr_the_traveller_attack" => `super::w8_bulk_p2_07::parse_p2_b3_32_anrakyr_the_traveller_attack_spec(ctx.schema_version, node)`
//!      - "p2_b3_38_triarch_stalker_relay" => `super::w8_bulk_p2_07::parse_p2_b3_38_triarch_stalker_relay_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_exile_self" => `super::w8_bulk_p2_07::parse_p2_b3_41_psionic_ritual_exile_self_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_replicate" => `super::w8_bulk_p2_07::parse_p2_b3_41_psionic_ritual_replicate_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_resolve" => `super::w8_bulk_p2_07::parse_p2_b3_41_psionic_ritual_resolve_spec(ctx.schema_version, node)`
//!      - "p2_b3_43_cryptic_pursuit_dies" => `super::w8_bulk_p2_07::parse_p2_b3_43_cryptic_pursuit_dies_spec(ctx.schema_version, node)`
//!      - "p2_b4_53_order_of_succession_direction" => `super::w8_bulk_p2_07::parse_p2_b4_53_order_of_succession_direction_spec(ctx.schema_version, node)`
//!      - "p2_b4_54_serene_master" => `super::w8_bulk_p2_07::parse_p2_b4_54_serene_master_spec(ctx.schema_version, node)`
//!      - "p2_b4_60_ruhan_of_the_fomori" => `super::w8_bulk_p2_07::parse_p2_b4_60_ruhan_of_the_fomori_spec(ctx.schema_version, node)`
//!      - "p2_b5_01_scattering_stroke" => `super::w8_bulk_p2_07::parse_p2_b5_01_scattering_stroke_spec(ctx.schema_version, node)`
//!      - "p2_b5_05_cantankerous_captain" => `super::w8_bulk_p2_07::parse_p2_b5_05_cantankerous_captain_spec(ctx.schema_version, node)`
//!      - "p2_b5_18_we_say_thee_nay" => `super::w8_bulk_p2_07::parse_p2_b5_18_we_say_thee_nay_spec(ctx.schema_version, node)`
//!      - "p2_b5_31_powerful_broker" => `super::w8_bulk_p2_07::parse_p2_b5_31_powerful_broker_spec(ctx.schema_version, node)`
//!      - "p2_b5_35_x23_deadly_weapon" => `super::w8_bulk_p2_07::parse_p2_b5_35_x23_deadly_weapon_spec(ctx.schema_version, node)`
//!      - "p2_b5_42_heartless_act" => `super::w8_bulk_p2_07::parse_p2_b5_42_heartless_act_spec(ctx.schema_version, node)`
//!      - "p2_b5_42_heartless_act_destroy" => `super::w8_bulk_p2_07::parse_p2_b5_42_heartless_act_destroy_spec(ctx.schema_version, node)`
//!      - "p2_b5_42_heartless_act_remove" => `super::w8_bulk_p2_07::parse_p2_b5_42_heartless_act_remove_spec(ctx.schema_version, node)`
//!      - "p2_b5_54_fatal_fissure" => `super::w8_bulk_p2_07::parse_p2_b5_54_fatal_fissure_spec(ctx.schema_version, node)`
//!      - "p2_b5_58_sahagin_trigger" => `super::w8_bulk_p2_07::parse_p2_b5_58_sahagin_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b5_59_joraga_invocation" => `super::w8_bulk_p2_07::parse_p2_b5_59_joraga_invocation_spec(ctx.schema_version, node)`
//!      - "p2_b6_21_steer_clear" => `super::w8_bulk_p2_07::parse_p2_b6_21_steer_clear_spec(ctx.schema_version, node)`
//!      - "p2_b6_25_boros_strike_captain" => `super::w8_bulk_p2_07::parse_p2_b6_25_boros_strike_captain_spec(ctx.schema_version, node)`
//!      - "p2_b6_27_fear_fire_foes" => `super::w8_bulk_p2_07::parse_p2_b6_27_fear_fire_foes_spec(ctx.schema_version, node)`
//!      - "p2_b6_35_elrond_scry_counters" => `super::w8_bulk_p2_07::parse_p2_b6_35_elrond_scry_counters_spec(ctx.schema_version, node)`
//!      - "p2_b6_35_elrond_target_draw" => `super::w8_bulk_p2_07::parse_p2_b6_35_elrond_target_draw_spec(ctx.schema_version, node)`
//!      - "p2_b6_53_spark_of_creativity" => `super::w8_bulk_p2_07::parse_p2_b6_53_spark_of_creativity_spec(ctx.schema_version, node)`
//!      - "p2_b6_55_cry_of_the_carnarium" => `super::w8_bulk_p2_07::parse_p2_b6_55_cry_of_the_carnarium_spec(ctx.schema_version, node)`
//!      - "p2_b6_57_banishing_slash" => `super::w8_bulk_p2_07::parse_p2_b6_57_banishing_slash_spec(ctx.schema_version, node)`
//!      - "p2_b7_03_consuming_tide" => `super::w8_bulk_p2_07::parse_p2_b7_03_consuming_tide_spec(ctx.schema_version, node)`
//!      - "p2_b7_26_settle_the_score" => `super::w8_bulk_p2_07::parse_p2_b7_26_settle_the_score_spec(ctx.schema_version, node)`
//!      - "p2_b7_29_lucky_clover" => `super::w8_bulk_p2_07::parse_p2_b7_29_lucky_clover_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_07_SCHEMA_VERSION: u16 = 6;

const P2_B1_13_TANGLETROVE_KELP_ANIMATE_CLUES_KEYS: &[&str] = &["add_card_types", "add_subtypes", "op", "p2_b1_13_version", "power", "toughness"];
const P2_B1_15_PLASMA_CASTER_COIN_EXILE_OR_DAMAGE_KEYS: &[&str] = &["op", "p2_b1_15_version"];
const P2_B1_17_T45_UPKEEP_PAY_ENERGY_KEYS: &[&str] = &["equipped", "op", "p2_b1_17_version"];
const P2_B1_19_LOCKER_GRANT_ESCAPE_KEYS: &[&str] = &["exile_count", "mana_cost", "op", "p2_b1_19_version"];
const P2_B2_06_NEXT_FACE_DOWN_COST_REDUCTION_KEYS: &[&str] = &["amount", "op", "p2_b2_06_version"];
const P2_B2_08_CLAVILENO_ATTACK_BLESS_KEYS: &[&str] = &["op", "p2_b2_08_version"];
const P2_B2_08_CLAVILENO_DEMON_DIES_KEYS: &[&str] = &["characteristics", "draw", "name", "op", "p2_b2_08_version", "quantity", "tapped"];
const P2_B2_09_NARFI_CHAPTER_1_EXILE_KEYS: &[&str] = &["op", "p2_b2_09_version"];
const P2_B2_09_NARFI_CHAPTER_1_MILL_KEYS: &[&str] = &["count", "op", "p2_b2_09_version"];
const P2_B2_09_NARFI_CHAPTER_23_GRANT_CAST_KEYS: &[&str] = &["op", "p2_b2_09_version"];
const P2_B2_10_XOLATOYAC_END_STEP_UNTAP_WITH_COUNTERS_KEYS: &[&str] = &["op", "p2_b2_10_version"];
const P2_B2_10_XOLATOYAC_FLOOD_LAND_KEYS: &[&str] = &["counter", "op", "p2_b2_10_version"];
const P2_B2_11_CULT_OF_SKARO_ATTACK_KEYS: &[&str] = &["op", "p2_b2_11_version"];
const P2_B2_11_CYBER_CONVERSION_KEYS: &[&str] = &["op", "p2_b2_11_version"];
const P2_B2_18_GIRL_CHAPTER_1_KEYS: &[&str] = &["name", "op", "p2_b2_18_version", "quantity", "vanishing"];
const P2_B2_18_GIRL_CHAPTER_2_KEYS: &[&str] = &["name", "op", "p2_b2_18_version", "quantity"];
const P2_B2_18_GIRL_CHAPTER_3_KEYS: &[&str] = &["op", "p2_b2_18_version"];
const P2_B2_19_MESMERIST_GRANT_SKULK_AND_GOAD_KEYS: &[&str] = &["op", "p2_b2_19_version"];
const P2_B2_19_MESMERIST_SKULK_DAMAGE_COUNTER_DRAW_KEYS: &[&str] = &["counters", "draw", "op", "p2_b2_19_version"];
const P2_B2_27_OPTIONAL_PLANESWALK_KEYS: &[&str] = &["op", "p2_b2_27_version"];
const P2_B2_31_ROSE_TYLER_BAD_WOLF_KEYS: &[&str] = &["op", "p2_b2_31_version"];
const P2_B2_32_VAULT_87_CH2_KEYS: &[&str] = &["op", "p2_b2_32_version"];
const P2_B2_37_MIDNIGHT_CRUSADER_SHUTTLE_VILLAINOUS_KEYS: &[&str] = &["op", "p2_b2_37_version", "player"];
const P2_B2_43_ADIPOSE_OFFSPRING_ETB_KEYS: &[&str] = &["op", "p2_b2_43_version", "player"];
const P2_B2_48_EVERYTHING_COMES_TO_DUST_KEYS: &[&str] = &["op", "p2_b2_48_version"];
const P2_B3_15_GILRAEN_BLINK_KEYS: &[&str] = &["op", "p2_b3_15_version", "player", "target"];
const P2_B3_32_ANRAKYR_THE_TRAVELLER_ATTACK_KEYS: &[&str] = &["op", "p2_b3_32_version", "player"];
const P2_B3_38_TRIARCH_STALKER_RELAY_KEYS: &[&str] = &["op", "p2_b3_38_version", "player"];
const P2_B3_41_PSIONIC_RITUAL_EXILE_SELF_KEYS: &[&str] = &["op", "p2_b3_41_version", "player"];
const P2_B3_41_PSIONIC_RITUAL_REPLICATE_KEYS: &[&str] = &["op", "p2_b3_41_version", "subtype"];
const P2_B3_41_PSIONIC_RITUAL_RESOLVE_KEYS: &[&str] = &["op", "p2_b3_41_version", "player"];
const P2_B3_43_CRYPTIC_PURSUIT_DIES_KEYS: &[&str] = &["op", "p2_b3_43_version", "player"];
const P2_B4_53_ORDER_OF_SUCCESSION_DIRECTION_KEYS: &[&str] = &["op", "p2_b4_53_version", "player"];
const P2_B4_54_SERENE_MASTER_KEYS: &[&str] = &["op", "p2_b4_54_version", "player"];
const P2_B4_60_RUHAN_OF_THE_FOMORI_KEYS: &[&str] = &["op", "p2_b4_60_version", "player"];
const P2_B5_01_SCATTERING_STROKE_KEYS: &[&str] = &["op", "p2_b5_01_version", "player"];
const P2_B5_05_CANTANKEROUS_CAPTAIN_KEYS: &[&str] = &["op", "p2_b5_05_version", "player"];
const P2_B5_18_WE_SAY_THEE_NAY_KEYS: &[&str] = &["op", "p2_b5_18_version", "player"];
const P2_B5_31_POWERFUL_BROKER_KEYS: &[&str] = &["op", "p2_b5_31_version", "player"];
const P2_B5_35_X23_DEADLY_WEAPON_KEYS: &[&str] = &["op", "p2_b5_35_version", "player"];
const P2_B5_42_HEARTLESS_ACT_KEYS: &[&str] = &["op", "p2_b5_42_version", "player"];
const P2_B5_42_HEARTLESS_ACT_DESTROY_KEYS: &[&str] = &["op", "p2_b5_42_version", "player"];
const P2_B5_42_HEARTLESS_ACT_REMOVE_KEYS: &[&str] = &["op", "p2_b5_42_version", "player"];
const P2_B5_54_FATAL_FISSURE_KEYS: &[&str] = &["earthbend_amount", "op", "p2_b5_54_version", "player"];
const P2_B5_58_SAHAGIN_TRIGGER_KEYS: &[&str] = &["op", "p2_b5_58_version", "player"];
const P2_B5_59_JORAGA_INVOCATION_KEYS: &[&str] = &["op", "p2_b5_59_version", "player"];
const P2_B6_21_STEER_CLEAR_KEYS: &[&str] = &["op", "p2_b6_21_version", "player"];
const P2_B6_25_BOROS_STRIKE_CAPTAIN_KEYS: &[&str] = &["op", "p2_b6_25_version", "player"];
const P2_B6_27_FEAR_FIRE_FOES_KEYS: &[&str] = &["op", "p2_b6_27_version", "player"];
const P2_B6_35_ELROND_SCRY_COUNTERS_KEYS: &[&str] = &["op", "p2_b6_35_version", "player"];
const P2_B6_35_ELROND_TARGET_DRAW_KEYS: &[&str] = &["op", "p2_b6_35_version", "player"];
const P2_B6_53_SPARK_OF_CREATIVITY_KEYS: &[&str] = &["op", "p2_b6_53_version", "player"];
const P2_B6_55_CRY_OF_THE_CARNARIUM_KEYS: &[&str] = &["op", "p2_b6_55_version", "player"];
const P2_B6_57_BANISHING_SLASH_KEYS: &[&str] = &["op", "p2_b6_57_version", "player"];
const P2_B7_03_CONSUMING_TIDE_KEYS: &[&str] = &["op", "p2_b7_03_version", "player"];
const P2_B7_26_SETTLE_THE_SCORE_KEYS: &[&str] = &["op", "p2_b7_26_version", "player"];
const P2_B7_29_LUCKY_CLOVER_KEYS: &[&str] = &["op", "p2_b7_29_version", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_07_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_07_SCHEMA_VERSION}, got {schema_version}"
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

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Target Families
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SharedMechanicFamily {
    CounterManipulation,
    GraveyardRecursionOrTrigger,
    DamageOrCombatFight,
    ExileOrImpulseZoneMove,
    TokenOrCopyCreation,
    LibrarySelectionOrCardAdvantage,
    CombatStateOrDeclaration,
    ResourceOrLifeDelta,
    StatModificationOrKeywordGrant,
    ModalChoiceOrStateShift,
    GenericCustomOpcodeLowering,
}

pub fn classify_w8_bulk_p2_07_op(op: &str) -> Option<SharedMechanicFamily> {
    match op {
        "p2_b1_13_tangletrove_kelp_animate_clues" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b1_15_plasma_caster_coin_exile_or_damage" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b1_17_t45_upkeep_pay_energy" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b1_19_locker_grant_escape" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b2_06_next_face_down_cost_reduction" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b2_08_clavileno_attack_bless" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_08_clavileno_demon_dies" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b2_09_narfi_chapter_1_exile" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b2_09_narfi_chapter_1_mill" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b2_09_narfi_chapter_23_grant_cast" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_10_xolatoyac_end_step_untap_with_counters" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b2_10_xolatoyac_flood_land" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_11_cult_of_skaro_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_11_cyber_conversion" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_18_girl_chapter_1" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_18_girl_chapter_2" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_18_girl_chapter_3" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_19_mesmerist_grant_skulk_and_goad" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_19_mesmerist_skulk_damage_counter_draw" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b2_27_optional_planeswalk" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_31_rose_tyler_bad_wolf" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_32_vault_87_ch2" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_37_midnight_crusader_shuttle_villainous" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_43_adipose_offspring_etb" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b2_48_everything_comes_to_dust" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_15_gilraen_blink" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b3_32_anrakyr_the_traveller_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b3_38_triarch_stalker_relay" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_41_psionic_ritual_exile_self" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b3_41_psionic_ritual_replicate" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b3_41_psionic_ritual_resolve" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_43_cryptic_pursuit_dies" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b4_53_order_of_succession_direction" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_54_serene_master" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_60_ruhan_of_the_fomori" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_01_scattering_stroke" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b5_05_cantankerous_captain" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_18_we_say_thee_nay" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_31_powerful_broker" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b5_35_x23_deadly_weapon" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b5_42_heartless_act" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_42_heartless_act_destroy" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_42_heartless_act_remove" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_54_fatal_fissure" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_58_sahagin_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_59_joraga_invocation" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_21_steer_clear" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_25_boros_strike_captain" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b6_27_fear_fire_foes" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_35_elrond_scry_counters" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b6_35_elrond_target_draw" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b6_53_spark_of_creativity" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_55_cry_of_the_carnarium" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_57_banishing_slash" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b7_03_consuming_tide" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_26_settle_the_score" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_29_lucky_clover" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Strict Typed Opcode Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113TangletroveKelpAnimateCluesSpec {
    pub add_card_types: Vec<String>,
    pub add_subtypes: Vec<String>,
    pub op: String,
    pub p2_b1_13_version: i64,
    pub power: i64,
    pub toughness: i64,
}

pub fn parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B113TangletroveKelpAnimateCluesSpec> {
    const OP: &str = "p2_b1_13_tangletrove_kelp_animate_clues";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B1_13_TANGLETROVE_KELP_ANIMATE_CLUES_KEYS)?;
    let spec: P2B113TangletroveKelpAnimateCluesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115PlasmaCasterCoinExileOrDamageSpec {
    pub op: String,
    pub p2_b1_15_version: i64,
}

pub fn parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B115PlasmaCasterCoinExileOrDamageSpec> {
    const OP: &str = "p2_b1_15_plasma_caster_coin_exile_or_damage";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B1_15_PLASMA_CASTER_COIN_EXILE_OR_DAMAGE_KEYS)?;
    let spec: P2B115PlasmaCasterCoinExileOrDamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B117T45UpkeepPayEnergySpec {
    pub equipped: Value,
    pub op: String,
    pub p2_b1_17_version: i64,
}

pub fn parse_p2_b1_17_t45_upkeep_pay_energy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B117T45UpkeepPayEnergySpec> {
    const OP: &str = "p2_b1_17_t45_upkeep_pay_energy";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B1_17_T45_UPKEEP_PAY_ENERGY_KEYS)?;
    let spec: P2B117T45UpkeepPayEnergySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B119LockerGrantEscapeSpec {
    pub exile_count: i64,
    pub mana_cost: String,
    pub op: String,
    pub p2_b1_19_version: i64,
}

pub fn parse_p2_b1_19_locker_grant_escape_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B119LockerGrantEscapeSpec> {
    const OP: &str = "p2_b1_19_locker_grant_escape";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B1_19_LOCKER_GRANT_ESCAPE_KEYS)?;
    let spec: P2B119LockerGrantEscapeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.mana_cost, OP, "mana_cost")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B206NextFaceDownCostReductionSpec {
    pub amount: i64,
    pub op: String,
    pub p2_b2_06_version: i64,
}

pub fn parse_p2_b2_06_next_face_down_cost_reduction_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B206NextFaceDownCostReductionSpec> {
    const OP: &str = "p2_b2_06_next_face_down_cost_reduction";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_06_NEXT_FACE_DOWN_COST_REDUCTION_KEYS)?;
    let spec: P2B206NextFaceDownCostReductionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B208ClavilenoAttackBlessSpec {
    pub op: String,
    pub p2_b2_08_version: i64,
}

pub fn parse_p2_b2_08_clavileno_attack_bless_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B208ClavilenoAttackBlessSpec> {
    const OP: &str = "p2_b2_08_clavileno_attack_bless";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_08_CLAVILENO_ATTACK_BLESS_KEYS)?;
    let spec: P2B208ClavilenoAttackBlessSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B208ClavilenoDemonDiesSpec {
    pub characteristics: Value,
    pub draw: i64,
    pub name: String,
    pub op: String,
    pub p2_b2_08_version: i64,
    pub quantity: i64,
    pub tapped: bool,
}

pub fn parse_p2_b2_08_clavileno_demon_dies_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B208ClavilenoDemonDiesSpec> {
    const OP: &str = "p2_b2_08_clavileno_demon_dies";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_08_CLAVILENO_DEMON_DIES_KEYS)?;
    let spec: P2B208ClavilenoDemonDiesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.name, OP, "name")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B209NarfiChapter1ExileSpec {
    pub op: String,
    pub p2_b2_09_version: i64,
}

pub fn parse_p2_b2_09_narfi_chapter_1_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B209NarfiChapter1ExileSpec> {
    const OP: &str = "p2_b2_09_narfi_chapter_1_exile";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_09_NARFI_CHAPTER_1_EXILE_KEYS)?;
    let spec: P2B209NarfiChapter1ExileSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B209NarfiChapter1MillSpec {
    pub count: i64,
    pub op: String,
    pub p2_b2_09_version: i64,
}

pub fn parse_p2_b2_09_narfi_chapter_1_mill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B209NarfiChapter1MillSpec> {
    const OP: &str = "p2_b2_09_narfi_chapter_1_mill";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_09_NARFI_CHAPTER_1_MILL_KEYS)?;
    let spec: P2B209NarfiChapter1MillSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B209NarfiChapter23GrantCastSpec {
    pub op: String,
    pub p2_b2_09_version: i64,
}

pub fn parse_p2_b2_09_narfi_chapter_23_grant_cast_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B209NarfiChapter23GrantCastSpec> {
    const OP: &str = "p2_b2_09_narfi_chapter_23_grant_cast";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_09_NARFI_CHAPTER_23_GRANT_CAST_KEYS)?;
    let spec: P2B209NarfiChapter23GrantCastSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B210XolatoyacEndStepUntapWithCountersSpec {
    pub op: String,
    pub p2_b2_10_version: i64,
}

pub fn parse_p2_b2_10_xolatoyac_end_step_untap_with_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B210XolatoyacEndStepUntapWithCountersSpec> {
    const OP: &str = "p2_b2_10_xolatoyac_end_step_untap_with_counters";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_10_XOLATOYAC_END_STEP_UNTAP_WITH_COUNTERS_KEYS)?;
    let spec: P2B210XolatoyacEndStepUntapWithCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B210XolatoyacFloodLandSpec {
    pub counter: String,
    pub op: String,
    pub p2_b2_10_version: i64,
}

pub fn parse_p2_b2_10_xolatoyac_flood_land_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B210XolatoyacFloodLandSpec> {
    const OP: &str = "p2_b2_10_xolatoyac_flood_land";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_10_XOLATOYAC_FLOOD_LAND_KEYS)?;
    let spec: P2B210XolatoyacFloodLandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.counter, OP, "counter")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B211CultOfSkaroAttackSpec {
    pub op: String,
    pub p2_b2_11_version: i64,
}

pub fn parse_p2_b2_11_cult_of_skaro_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B211CultOfSkaroAttackSpec> {
    const OP: &str = "p2_b2_11_cult_of_skaro_attack";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_11_CULT_OF_SKARO_ATTACK_KEYS)?;
    let spec: P2B211CultOfSkaroAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B211CyberConversionSpec {
    pub op: String,
    pub p2_b2_11_version: i64,
}

pub fn parse_p2_b2_11_cyber_conversion_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B211CyberConversionSpec> {
    const OP: &str = "p2_b2_11_cyber_conversion";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_11_CYBER_CONVERSION_KEYS)?;
    let spec: P2B211CyberConversionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218GirlChapter1Spec {
    pub name: String,
    pub op: String,
    pub p2_b2_18_version: i64,
    pub quantity: i64,
    pub vanishing: i64,
}

pub fn parse_p2_b2_18_girl_chapter_1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218GirlChapter1Spec> {
    const OP: &str = "p2_b2_18_girl_chapter_1";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_18_GIRL_CHAPTER_1_KEYS)?;
    let spec: P2B218GirlChapter1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.name, OP, "name")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218GirlChapter2Spec {
    pub name: String,
    pub op: String,
    pub p2_b2_18_version: i64,
    pub quantity: i64,
}

pub fn parse_p2_b2_18_girl_chapter_2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218GirlChapter2Spec> {
    const OP: &str = "p2_b2_18_girl_chapter_2";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_18_GIRL_CHAPTER_2_KEYS)?;
    let spec: P2B218GirlChapter2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.name, OP, "name")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218GirlChapter3Spec {
    pub op: String,
    pub p2_b2_18_version: i64,
}

pub fn parse_p2_b2_18_girl_chapter_3_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218GirlChapter3Spec> {
    const OP: &str = "p2_b2_18_girl_chapter_3";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_18_GIRL_CHAPTER_3_KEYS)?;
    let spec: P2B218GirlChapter3Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B219MesmeristGrantSkulkAndGoadSpec {
    pub op: String,
    pub p2_b2_19_version: i64,
}

pub fn parse_p2_b2_19_mesmerist_grant_skulk_and_goad_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B219MesmeristGrantSkulkAndGoadSpec> {
    const OP: &str = "p2_b2_19_mesmerist_grant_skulk_and_goad";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_19_MESMERIST_GRANT_SKULK_AND_GOAD_KEYS)?;
    let spec: P2B219MesmeristGrantSkulkAndGoadSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B219MesmeristSkulkDamageCounterDrawSpec {
    pub counters: i64,
    pub draw: i64,
    pub op: String,
    pub p2_b2_19_version: i64,
}

pub fn parse_p2_b2_19_mesmerist_skulk_damage_counter_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B219MesmeristSkulkDamageCounterDrawSpec> {
    const OP: &str = "p2_b2_19_mesmerist_skulk_damage_counter_draw";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_19_MESMERIST_SKULK_DAMAGE_COUNTER_DRAW_KEYS)?;
    let spec: P2B219MesmeristSkulkDamageCounterDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B227OptionalPlaneswalkSpec {
    pub op: String,
    pub p2_b2_27_version: i64,
}

pub fn parse_p2_b2_27_optional_planeswalk_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B227OptionalPlaneswalkSpec> {
    const OP: &str = "p2_b2_27_optional_planeswalk";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_27_OPTIONAL_PLANESWALK_KEYS)?;
    let spec: P2B227OptionalPlaneswalkSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B231RoseTylerBadWolfSpec {
    pub op: String,
    pub p2_b2_31_version: i64,
}

pub fn parse_p2_b2_31_rose_tyler_bad_wolf_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B231RoseTylerBadWolfSpec> {
    const OP: &str = "p2_b2_31_rose_tyler_bad_wolf";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_31_ROSE_TYLER_BAD_WOLF_KEYS)?;
    let spec: P2B231RoseTylerBadWolfSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B232Vault87Ch2Spec {
    pub op: String,
    pub p2_b2_32_version: i64,
}

pub fn parse_p2_b2_32_vault_87_ch2_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B232Vault87Ch2Spec> {
    const OP: &str = "p2_b2_32_vault_87_ch2";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_32_VAULT_87_CH2_KEYS)?;
    let spec: P2B232Vault87Ch2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B237MidnightCrusaderShuttleVillainousSpec {
    pub op: String,
    pub p2_b2_37_version: i64,
    pub player: String,
}

pub fn parse_p2_b2_37_midnight_crusader_shuttle_villainous_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B237MidnightCrusaderShuttleVillainousSpec> {
    const OP: &str = "p2_b2_37_midnight_crusader_shuttle_villainous";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_37_MIDNIGHT_CRUSADER_SHUTTLE_VILLAINOUS_KEYS)?;
    let spec: P2B237MidnightCrusaderShuttleVillainousSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B243AdiposeOffspringEtbSpec {
    pub op: String,
    pub p2_b2_43_version: i64,
    pub player: String,
}

pub fn parse_p2_b2_43_adipose_offspring_etb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B243AdiposeOffspringEtbSpec> {
    const OP: &str = "p2_b2_43_adipose_offspring_etb";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_43_ADIPOSE_OFFSPRING_ETB_KEYS)?;
    let spec: P2B243AdiposeOffspringEtbSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B248EverythingComesToDustSpec {
    pub op: String,
    pub p2_b2_48_version: i64,
}

pub fn parse_p2_b2_48_everything_comes_to_dust_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B248EverythingComesToDustSpec> {
    const OP: &str = "p2_b2_48_everything_comes_to_dust";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B2_48_EVERYTHING_COMES_TO_DUST_KEYS)?;
    let spec: P2B248EverythingComesToDustSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B315GilraenBlinkSpec {
    pub op: String,
    pub p2_b3_15_version: i64,
    pub player: String,
    pub target: String,
}

pub fn parse_p2_b3_15_gilraen_blink_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B315GilraenBlinkSpec> {
    const OP: &str = "p2_b3_15_gilraen_blink";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_15_GILRAEN_BLINK_KEYS)?;
    let spec: P2B315GilraenBlinkSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    require_non_empty(&spec.target, OP, "target")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B332AnrakyrTheTravellerAttackSpec {
    pub op: String,
    pub p2_b3_32_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_32_anrakyr_the_traveller_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B332AnrakyrTheTravellerAttackSpec> {
    const OP: &str = "p2_b3_32_anrakyr_the_traveller_attack";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_32_ANRAKYR_THE_TRAVELLER_ATTACK_KEYS)?;
    let spec: P2B332AnrakyrTheTravellerAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B338TriarchStalkerRelaySpec {
    pub op: String,
    pub p2_b3_38_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_38_triarch_stalker_relay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B338TriarchStalkerRelaySpec> {
    const OP: &str = "p2_b3_38_triarch_stalker_relay";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_38_TRIARCH_STALKER_RELAY_KEYS)?;
    let spec: P2B338TriarchStalkerRelaySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualExileSelfSpec {
    pub op: String,
    pub p2_b3_41_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_41_psionic_ritual_exile_self_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B341PsionicRitualExileSelfSpec> {
    const OP: &str = "p2_b3_41_psionic_ritual_exile_self";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_41_PSIONIC_RITUAL_EXILE_SELF_KEYS)?;
    let spec: P2B341PsionicRitualExileSelfSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualReplicateSpec {
    pub op: String,
    pub p2_b3_41_version: i64,
    pub subtype: String,
}

pub fn parse_p2_b3_41_psionic_ritual_replicate_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B341PsionicRitualReplicateSpec> {
    const OP: &str = "p2_b3_41_psionic_ritual_replicate";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_41_PSIONIC_RITUAL_REPLICATE_KEYS)?;
    let spec: P2B341PsionicRitualReplicateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.subtype, OP, "subtype")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualResolveSpec {
    pub op: String,
    pub p2_b3_41_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_41_psionic_ritual_resolve_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B341PsionicRitualResolveSpec> {
    const OP: &str = "p2_b3_41_psionic_ritual_resolve";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_41_PSIONIC_RITUAL_RESOLVE_KEYS)?;
    let spec: P2B341PsionicRitualResolveSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B343CrypticPursuitDiesSpec {
    pub op: String,
    pub p2_b3_43_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_43_cryptic_pursuit_dies_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B343CrypticPursuitDiesSpec> {
    const OP: &str = "p2_b3_43_cryptic_pursuit_dies";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B3_43_CRYPTIC_PURSUIT_DIES_KEYS)?;
    let spec: P2B343CrypticPursuitDiesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B453OrderOfSuccessionDirectionSpec {
    pub op: String,
    pub p2_b4_53_version: i64,
    pub player: String,
}

pub fn parse_p2_b4_53_order_of_succession_direction_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B453OrderOfSuccessionDirectionSpec> {
    const OP: &str = "p2_b4_53_order_of_succession_direction";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B4_53_ORDER_OF_SUCCESSION_DIRECTION_KEYS)?;
    let spec: P2B453OrderOfSuccessionDirectionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B454SereneMasterSpec {
    pub op: String,
    pub p2_b4_54_version: i64,
    pub player: String,
}

pub fn parse_p2_b4_54_serene_master_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B454SereneMasterSpec> {
    const OP: &str = "p2_b4_54_serene_master";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B4_54_SERENE_MASTER_KEYS)?;
    let spec: P2B454SereneMasterSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B460RuhanOfTheFomoriSpec {
    pub op: String,
    pub p2_b4_60_version: i64,
    pub player: String,
}

pub fn parse_p2_b4_60_ruhan_of_the_fomori_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B460RuhanOfTheFomoriSpec> {
    const OP: &str = "p2_b4_60_ruhan_of_the_fomori";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B4_60_RUHAN_OF_THE_FOMORI_KEYS)?;
    let spec: P2B460RuhanOfTheFomoriSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B501ScatteringStrokeSpec {
    pub op: String,
    pub p2_b5_01_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_01_scattering_stroke_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B501ScatteringStrokeSpec> {
    const OP: &str = "p2_b5_01_scattering_stroke";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_01_SCATTERING_STROKE_KEYS)?;
    let spec: P2B501ScatteringStrokeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B505CantankerousCaptainSpec {
    pub op: String,
    pub p2_b5_05_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_05_cantankerous_captain_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B505CantankerousCaptainSpec> {
    const OP: &str = "p2_b5_05_cantankerous_captain";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_05_CANTANKEROUS_CAPTAIN_KEYS)?;
    let spec: P2B505CantankerousCaptainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B518WeSayTheeNaySpec {
    pub op: String,
    pub p2_b5_18_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_18_we_say_thee_nay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B518WeSayTheeNaySpec> {
    const OP: &str = "p2_b5_18_we_say_thee_nay";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_18_WE_SAY_THEE_NAY_KEYS)?;
    let spec: P2B518WeSayTheeNaySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B531PowerfulBrokerSpec {
    pub op: String,
    pub p2_b5_31_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_31_powerful_broker_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B531PowerfulBrokerSpec> {
    const OP: &str = "p2_b5_31_powerful_broker";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_31_POWERFUL_BROKER_KEYS)?;
    let spec: P2B531PowerfulBrokerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B535X23DeadlyWeaponSpec {
    pub op: String,
    pub p2_b5_35_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_35_x23_deadly_weapon_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B535X23DeadlyWeaponSpec> {
    const OP: &str = "p2_b5_35_x23_deadly_weapon";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_35_X23_DEADLY_WEAPON_KEYS)?;
    let spec: P2B535X23DeadlyWeaponSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B542HeartlessActSpec {
    pub op: String,
    pub p2_b5_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_42_heartless_act_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B542HeartlessActSpec> {
    const OP: &str = "p2_b5_42_heartless_act";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_42_HEARTLESS_ACT_KEYS)?;
    let spec: P2B542HeartlessActSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B542HeartlessActDestroySpec {
    pub op: String,
    pub p2_b5_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_42_heartless_act_destroy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B542HeartlessActDestroySpec> {
    const OP: &str = "p2_b5_42_heartless_act_destroy";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_42_HEARTLESS_ACT_DESTROY_KEYS)?;
    let spec: P2B542HeartlessActDestroySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B542HeartlessActRemoveSpec {
    pub op: String,
    pub p2_b5_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_42_heartless_act_remove_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B542HeartlessActRemoveSpec> {
    const OP: &str = "p2_b5_42_heartless_act_remove";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_42_HEARTLESS_ACT_REMOVE_KEYS)?;
    let spec: P2B542HeartlessActRemoveSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B554FatalFissureSpec {
    pub earthbend_amount: i64,
    pub op: String,
    pub p2_b5_54_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_54_fatal_fissure_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B554FatalFissureSpec> {
    const OP: &str = "p2_b5_54_fatal_fissure";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_54_FATAL_FISSURE_KEYS)?;
    let spec: P2B554FatalFissureSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B558SahaginTriggerSpec {
    pub op: String,
    pub p2_b5_58_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_58_sahagin_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B558SahaginTriggerSpec> {
    const OP: &str = "p2_b5_58_sahagin_trigger";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_58_SAHAGIN_TRIGGER_KEYS)?;
    let spec: P2B558SahaginTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B559JoragaInvocationSpec {
    pub op: String,
    pub p2_b5_59_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_59_joraga_invocation_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B559JoragaInvocationSpec> {
    const OP: &str = "p2_b5_59_joraga_invocation";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B5_59_JORAGA_INVOCATION_KEYS)?;
    let spec: P2B559JoragaInvocationSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B621SteerClearSpec {
    pub op: String,
    pub p2_b6_21_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_21_steer_clear_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B621SteerClearSpec> {
    const OP: &str = "p2_b6_21_steer_clear";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_21_STEER_CLEAR_KEYS)?;
    let spec: P2B621SteerClearSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B625BorosStrikeCaptainSpec {
    pub op: String,
    pub p2_b6_25_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_25_boros_strike_captain_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B625BorosStrikeCaptainSpec> {
    const OP: &str = "p2_b6_25_boros_strike_captain";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_25_BOROS_STRIKE_CAPTAIN_KEYS)?;
    let spec: P2B625BorosStrikeCaptainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B627FearFireFoesSpec {
    pub op: String,
    pub p2_b6_27_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_27_fear_fire_foes_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B627FearFireFoesSpec> {
    const OP: &str = "p2_b6_27_fear_fire_foes";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_27_FEAR_FIRE_FOES_KEYS)?;
    let spec: P2B627FearFireFoesSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B635ElrondScryCountersSpec {
    pub op: String,
    pub p2_b6_35_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_35_elrond_scry_counters_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B635ElrondScryCountersSpec> {
    const OP: &str = "p2_b6_35_elrond_scry_counters";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_35_ELROND_SCRY_COUNTERS_KEYS)?;
    let spec: P2B635ElrondScryCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B635ElrondTargetDrawSpec {
    pub op: String,
    pub p2_b6_35_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_35_elrond_target_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B635ElrondTargetDrawSpec> {
    const OP: &str = "p2_b6_35_elrond_target_draw";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_35_ELROND_TARGET_DRAW_KEYS)?;
    let spec: P2B635ElrondTargetDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B653SparkOfCreativitySpec {
    pub op: String,
    pub p2_b6_53_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_53_spark_of_creativity_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B653SparkOfCreativitySpec> {
    const OP: &str = "p2_b6_53_spark_of_creativity";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_53_SPARK_OF_CREATIVITY_KEYS)?;
    let spec: P2B653SparkOfCreativitySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B655CryOfTheCarnariumSpec {
    pub op: String,
    pub p2_b6_55_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_55_cry_of_the_carnarium_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B655CryOfTheCarnariumSpec> {
    const OP: &str = "p2_b6_55_cry_of_the_carnarium";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_55_CRY_OF_THE_CARNARIUM_KEYS)?;
    let spec: P2B655CryOfTheCarnariumSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B657BanishingSlashSpec {
    pub op: String,
    pub p2_b6_57_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_57_banishing_slash_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B657BanishingSlashSpec> {
    const OP: &str = "p2_b6_57_banishing_slash";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B6_57_BANISHING_SLASH_KEYS)?;
    let spec: P2B657BanishingSlashSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B703ConsumingTideSpec {
    pub op: String,
    pub p2_b7_03_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_03_consuming_tide_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B703ConsumingTideSpec> {
    const OP: &str = "p2_b7_03_consuming_tide";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B7_03_CONSUMING_TIDE_KEYS)?;
    let spec: P2B703ConsumingTideSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B726SettleTheScoreSpec {
    pub op: String,
    pub p2_b7_26_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_26_settle_the_score_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B726SettleTheScoreSpec> {
    const OP: &str = "p2_b7_26_settle_the_score";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B7_26_SETTLE_THE_SCORE_KEYS)?;
    let spec: P2B726SettleTheScoreSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B729LuckyCloverSpec {
    pub op: String,
    pub p2_b7_29_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_29_lucky_clover_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B729LuckyCloverSpec> {
    const OP: &str = "p2_b7_29_lucky_clover";
    ensure_schema_v6(schema_version, OP)?;
    let _map = expect_exact_object(node, OP, P2_B7_29_LUCKY_CLOVER_KEYS)?;
    let spec: P2B729LuckyCloverSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode `{OP}` spec: {err}"))
    })?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op tag mismatch: expected `{OP}`, got `{}`", spec.op
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Dispatcher Enum
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkP207Spec {
    P2B113TangletroveKelpAnimateClues(P2B113TangletroveKelpAnimateCluesSpec),
    P2B115PlasmaCasterCoinExileOrDamage(P2B115PlasmaCasterCoinExileOrDamageSpec),
    P2B117T45UpkeepPayEnergy(P2B117T45UpkeepPayEnergySpec),
    P2B119LockerGrantEscape(P2B119LockerGrantEscapeSpec),
    P2B206NextFaceDownCostReduction(P2B206NextFaceDownCostReductionSpec),
    P2B208ClavilenoAttackBless(P2B208ClavilenoAttackBlessSpec),
    P2B208ClavilenoDemonDies(P2B208ClavilenoDemonDiesSpec),
    P2B209NarfiChapter1Exile(P2B209NarfiChapter1ExileSpec),
    P2B209NarfiChapter1Mill(P2B209NarfiChapter1MillSpec),
    P2B209NarfiChapter23GrantCast(P2B209NarfiChapter23GrantCastSpec),
    P2B210XolatoyacEndStepUntapWithCounters(P2B210XolatoyacEndStepUntapWithCountersSpec),
    P2B210XolatoyacFloodLand(P2B210XolatoyacFloodLandSpec),
    P2B211CultOfSkaroAttack(P2B211CultOfSkaroAttackSpec),
    P2B211CyberConversion(P2B211CyberConversionSpec),
    P2B218GirlChapter1(P2B218GirlChapter1Spec),
    P2B218GirlChapter2(P2B218GirlChapter2Spec),
    P2B218GirlChapter3(P2B218GirlChapter3Spec),
    P2B219MesmeristGrantSkulkAndGoad(P2B219MesmeristGrantSkulkAndGoadSpec),
    P2B219MesmeristSkulkDamageCounterDraw(P2B219MesmeristSkulkDamageCounterDrawSpec),
    P2B227OptionalPlaneswalk(P2B227OptionalPlaneswalkSpec),
    P2B231RoseTylerBadWolf(P2B231RoseTylerBadWolfSpec),
    P2B232Vault87Ch2(P2B232Vault87Ch2Spec),
    P2B237MidnightCrusaderShuttleVillainous(P2B237MidnightCrusaderShuttleVillainousSpec),
    P2B243AdiposeOffspringEtb(P2B243AdiposeOffspringEtbSpec),
    P2B248EverythingComesToDust(P2B248EverythingComesToDustSpec),
    P2B315GilraenBlink(P2B315GilraenBlinkSpec),
    P2B332AnrakyrTheTravellerAttack(P2B332AnrakyrTheTravellerAttackSpec),
    P2B338TriarchStalkerRelay(P2B338TriarchStalkerRelaySpec),
    P2B341PsionicRitualExileSelf(P2B341PsionicRitualExileSelfSpec),
    P2B341PsionicRitualReplicate(P2B341PsionicRitualReplicateSpec),
    P2B341PsionicRitualResolve(P2B341PsionicRitualResolveSpec),
    P2B343CrypticPursuitDies(P2B343CrypticPursuitDiesSpec),
    P2B453OrderOfSuccessionDirection(P2B453OrderOfSuccessionDirectionSpec),
    P2B454SereneMaster(P2B454SereneMasterSpec),
    P2B460RuhanOfTheFomori(P2B460RuhanOfTheFomoriSpec),
    P2B501ScatteringStroke(P2B501ScatteringStrokeSpec),
    P2B505CantankerousCaptain(P2B505CantankerousCaptainSpec),
    P2B518WeSayTheeNay(P2B518WeSayTheeNaySpec),
    P2B531PowerfulBroker(P2B531PowerfulBrokerSpec),
    P2B535X23DeadlyWeapon(P2B535X23DeadlyWeaponSpec),
    P2B542HeartlessAct(P2B542HeartlessActSpec),
    P2B542HeartlessActDestroy(P2B542HeartlessActDestroySpec),
    P2B542HeartlessActRemove(P2B542HeartlessActRemoveSpec),
    P2B554FatalFissure(P2B554FatalFissureSpec),
    P2B558SahaginTrigger(P2B558SahaginTriggerSpec),
    P2B559JoragaInvocation(P2B559JoragaInvocationSpec),
    P2B621SteerClear(P2B621SteerClearSpec),
    P2B625BorosStrikeCaptain(P2B625BorosStrikeCaptainSpec),
    P2B627FearFireFoes(P2B627FearFireFoesSpec),
    P2B635ElrondScryCounters(P2B635ElrondScryCountersSpec),
    P2B635ElrondTargetDraw(P2B635ElrondTargetDrawSpec),
    P2B653SparkOfCreativity(P2B653SparkOfCreativitySpec),
    P2B655CryOfTheCarnarium(P2B655CryOfTheCarnariumSpec),
    P2B657BanishingSlash(P2B657BanishingSlashSpec),
    P2B703ConsumingTide(P2B703ConsumingTideSpec),
    P2B726SettleTheScore(P2B726SettleTheScoreSpec),
    P2B729LuckyClover(P2B729LuckyCloverSpec),
}

impl W8BulkP207Spec {
    pub fn op_name(&self) -> &'static str {
        match self {
            Self::P2B113TangletroveKelpAnimateClues(_) => "p2_b1_13_tangletrove_kelp_animate_clues",
            Self::P2B115PlasmaCasterCoinExileOrDamage(_) => "p2_b1_15_plasma_caster_coin_exile_or_damage",
            Self::P2B117T45UpkeepPayEnergy(_) => "p2_b1_17_t45_upkeep_pay_energy",
            Self::P2B119LockerGrantEscape(_) => "p2_b1_19_locker_grant_escape",
            Self::P2B206NextFaceDownCostReduction(_) => "p2_b2_06_next_face_down_cost_reduction",
            Self::P2B208ClavilenoAttackBless(_) => "p2_b2_08_clavileno_attack_bless",
            Self::P2B208ClavilenoDemonDies(_) => "p2_b2_08_clavileno_demon_dies",
            Self::P2B209NarfiChapter1Exile(_) => "p2_b2_09_narfi_chapter_1_exile",
            Self::P2B209NarfiChapter1Mill(_) => "p2_b2_09_narfi_chapter_1_mill",
            Self::P2B209NarfiChapter23GrantCast(_) => "p2_b2_09_narfi_chapter_23_grant_cast",
            Self::P2B210XolatoyacEndStepUntapWithCounters(_) => "p2_b2_10_xolatoyac_end_step_untap_with_counters",
            Self::P2B210XolatoyacFloodLand(_) => "p2_b2_10_xolatoyac_flood_land",
            Self::P2B211CultOfSkaroAttack(_) => "p2_b2_11_cult_of_skaro_attack",
            Self::P2B211CyberConversion(_) => "p2_b2_11_cyber_conversion",
            Self::P2B218GirlChapter1(_) => "p2_b2_18_girl_chapter_1",
            Self::P2B218GirlChapter2(_) => "p2_b2_18_girl_chapter_2",
            Self::P2B218GirlChapter3(_) => "p2_b2_18_girl_chapter_3",
            Self::P2B219MesmeristGrantSkulkAndGoad(_) => "p2_b2_19_mesmerist_grant_skulk_and_goad",
            Self::P2B219MesmeristSkulkDamageCounterDraw(_) => "p2_b2_19_mesmerist_skulk_damage_counter_draw",
            Self::P2B227OptionalPlaneswalk(_) => "p2_b2_27_optional_planeswalk",
            Self::P2B231RoseTylerBadWolf(_) => "p2_b2_31_rose_tyler_bad_wolf",
            Self::P2B232Vault87Ch2(_) => "p2_b2_32_vault_87_ch2",
            Self::P2B237MidnightCrusaderShuttleVillainous(_) => "p2_b2_37_midnight_crusader_shuttle_villainous",
            Self::P2B243AdiposeOffspringEtb(_) => "p2_b2_43_adipose_offspring_etb",
            Self::P2B248EverythingComesToDust(_) => "p2_b2_48_everything_comes_to_dust",
            Self::P2B315GilraenBlink(_) => "p2_b3_15_gilraen_blink",
            Self::P2B332AnrakyrTheTravellerAttack(_) => "p2_b3_32_anrakyr_the_traveller_attack",
            Self::P2B338TriarchStalkerRelay(_) => "p2_b3_38_triarch_stalker_relay",
            Self::P2B341PsionicRitualExileSelf(_) => "p2_b3_41_psionic_ritual_exile_self",
            Self::P2B341PsionicRitualReplicate(_) => "p2_b3_41_psionic_ritual_replicate",
            Self::P2B341PsionicRitualResolve(_) => "p2_b3_41_psionic_ritual_resolve",
            Self::P2B343CrypticPursuitDies(_) => "p2_b3_43_cryptic_pursuit_dies",
            Self::P2B453OrderOfSuccessionDirection(_) => "p2_b4_53_order_of_succession_direction",
            Self::P2B454SereneMaster(_) => "p2_b4_54_serene_master",
            Self::P2B460RuhanOfTheFomori(_) => "p2_b4_60_ruhan_of_the_fomori",
            Self::P2B501ScatteringStroke(_) => "p2_b5_01_scattering_stroke",
            Self::P2B505CantankerousCaptain(_) => "p2_b5_05_cantankerous_captain",
            Self::P2B518WeSayTheeNay(_) => "p2_b5_18_we_say_thee_nay",
            Self::P2B531PowerfulBroker(_) => "p2_b5_31_powerful_broker",
            Self::P2B535X23DeadlyWeapon(_) => "p2_b5_35_x23_deadly_weapon",
            Self::P2B542HeartlessAct(_) => "p2_b5_42_heartless_act",
            Self::P2B542HeartlessActDestroy(_) => "p2_b5_42_heartless_act_destroy",
            Self::P2B542HeartlessActRemove(_) => "p2_b5_42_heartless_act_remove",
            Self::P2B554FatalFissure(_) => "p2_b5_54_fatal_fissure",
            Self::P2B558SahaginTrigger(_) => "p2_b5_58_sahagin_trigger",
            Self::P2B559JoragaInvocation(_) => "p2_b5_59_joraga_invocation",
            Self::P2B621SteerClear(_) => "p2_b6_21_steer_clear",
            Self::P2B625BorosStrikeCaptain(_) => "p2_b6_25_boros_strike_captain",
            Self::P2B627FearFireFoes(_) => "p2_b6_27_fear_fire_foes",
            Self::P2B635ElrondScryCounters(_) => "p2_b6_35_elrond_scry_counters",
            Self::P2B635ElrondTargetDraw(_) => "p2_b6_35_elrond_target_draw",
            Self::P2B653SparkOfCreativity(_) => "p2_b6_53_spark_of_creativity",
            Self::P2B655CryOfTheCarnarium(_) => "p2_b6_55_cry_of_the_carnarium",
            Self::P2B657BanishingSlash(_) => "p2_b6_57_banishing_slash",
            Self::P2B703ConsumingTide(_) => "p2_b7_03_consuming_tide",
            Self::P2B726SettleTheScore(_) => "p2_b7_26_settle_the_score",
            Self::P2B729LuckyClover(_) => "p2_b7_29_lucky_clover",
        }
    }

    pub fn shared_mechanic_family(&self) -> SharedMechanicFamily {
        match self {
            Self::P2B113TangletroveKelpAnimateClues(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B115PlasmaCasterCoinExileOrDamage(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B117T45UpkeepPayEnergy(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B119LockerGrantEscape(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B206NextFaceDownCostReduction(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B208ClavilenoAttackBless(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B208ClavilenoDemonDies(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B209NarfiChapter1Exile(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B209NarfiChapter1Mill(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B209NarfiChapter23GrantCast(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B210XolatoyacEndStepUntapWithCounters(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B210XolatoyacFloodLand(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B211CultOfSkaroAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B211CyberConversion(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B218GirlChapter1(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B218GirlChapter2(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B218GirlChapter3(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B219MesmeristGrantSkulkAndGoad(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B219MesmeristSkulkDamageCounterDraw(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B227OptionalPlaneswalk(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B231RoseTylerBadWolf(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B232Vault87Ch2(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B237MidnightCrusaderShuttleVillainous(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B243AdiposeOffspringEtb(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B248EverythingComesToDust(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B315GilraenBlink(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B332AnrakyrTheTravellerAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B338TriarchStalkerRelay(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B341PsionicRitualExileSelf(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B341PsionicRitualReplicate(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B341PsionicRitualResolve(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B343CrypticPursuitDies(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B453OrderOfSuccessionDirection(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B454SereneMaster(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B460RuhanOfTheFomori(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B501ScatteringStroke(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B505CantankerousCaptain(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B518WeSayTheeNay(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B531PowerfulBroker(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B535X23DeadlyWeapon(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B542HeartlessAct(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B542HeartlessActDestroy(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B542HeartlessActRemove(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B554FatalFissure(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B558SahaginTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B559JoragaInvocation(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B621SteerClear(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B625BorosStrikeCaptain(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B627FearFireFoes(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B635ElrondScryCounters(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B635ElrondTargetDraw(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B653SparkOfCreativity(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B655CryOfTheCarnarium(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B657BanishingSlash(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B703ConsumingTide(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B726SettleTheScore(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B729LuckyClover(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
        }
    }
}

pub fn parse_w8_bulk_p2_07_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8BulkP207Spec> {
    let op = node
        .as_object()
        .and_then(|map| map.get("op"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("legacy op node missing string field `op`"))?;
    ensure_schema_v6(schema_version, op)?;
    match op {
        "p2_b1_13_tangletrove_kelp_animate_clues" => Ok(W8BulkP207Spec::P2B113TangletroveKelpAnimateClues(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(schema_version, node)?)),
        "p2_b1_15_plasma_caster_coin_exile_or_damage" => Ok(W8BulkP207Spec::P2B115PlasmaCasterCoinExileOrDamage(parse_p2_b1_15_plasma_caster_coin_exile_or_damage_spec(schema_version, node)?)),
        "p2_b1_17_t45_upkeep_pay_energy" => Ok(W8BulkP207Spec::P2B117T45UpkeepPayEnergy(parse_p2_b1_17_t45_upkeep_pay_energy_spec(schema_version, node)?)),
        "p2_b1_19_locker_grant_escape" => Ok(W8BulkP207Spec::P2B119LockerGrantEscape(parse_p2_b1_19_locker_grant_escape_spec(schema_version, node)?)),
        "p2_b2_06_next_face_down_cost_reduction" => Ok(W8BulkP207Spec::P2B206NextFaceDownCostReduction(parse_p2_b2_06_next_face_down_cost_reduction_spec(schema_version, node)?)),
        "p2_b2_08_clavileno_attack_bless" => Ok(W8BulkP207Spec::P2B208ClavilenoAttackBless(parse_p2_b2_08_clavileno_attack_bless_spec(schema_version, node)?)),
        "p2_b2_08_clavileno_demon_dies" => Ok(W8BulkP207Spec::P2B208ClavilenoDemonDies(parse_p2_b2_08_clavileno_demon_dies_spec(schema_version, node)?)),
        "p2_b2_09_narfi_chapter_1_exile" => Ok(W8BulkP207Spec::P2B209NarfiChapter1Exile(parse_p2_b2_09_narfi_chapter_1_exile_spec(schema_version, node)?)),
        "p2_b2_09_narfi_chapter_1_mill" => Ok(W8BulkP207Spec::P2B209NarfiChapter1Mill(parse_p2_b2_09_narfi_chapter_1_mill_spec(schema_version, node)?)),
        "p2_b2_09_narfi_chapter_23_grant_cast" => Ok(W8BulkP207Spec::P2B209NarfiChapter23GrantCast(parse_p2_b2_09_narfi_chapter_23_grant_cast_spec(schema_version, node)?)),
        "p2_b2_10_xolatoyac_end_step_untap_with_counters" => Ok(W8BulkP207Spec::P2B210XolatoyacEndStepUntapWithCounters(parse_p2_b2_10_xolatoyac_end_step_untap_with_counters_spec(schema_version, node)?)),
        "p2_b2_10_xolatoyac_flood_land" => Ok(W8BulkP207Spec::P2B210XolatoyacFloodLand(parse_p2_b2_10_xolatoyac_flood_land_spec(schema_version, node)?)),
        "p2_b2_11_cult_of_skaro_attack" => Ok(W8BulkP207Spec::P2B211CultOfSkaroAttack(parse_p2_b2_11_cult_of_skaro_attack_spec(schema_version, node)?)),
        "p2_b2_11_cyber_conversion" => Ok(W8BulkP207Spec::P2B211CyberConversion(parse_p2_b2_11_cyber_conversion_spec(schema_version, node)?)),
        "p2_b2_18_girl_chapter_1" => Ok(W8BulkP207Spec::P2B218GirlChapter1(parse_p2_b2_18_girl_chapter_1_spec(schema_version, node)?)),
        "p2_b2_18_girl_chapter_2" => Ok(W8BulkP207Spec::P2B218GirlChapter2(parse_p2_b2_18_girl_chapter_2_spec(schema_version, node)?)),
        "p2_b2_18_girl_chapter_3" => Ok(W8BulkP207Spec::P2B218GirlChapter3(parse_p2_b2_18_girl_chapter_3_spec(schema_version, node)?)),
        "p2_b2_19_mesmerist_grant_skulk_and_goad" => Ok(W8BulkP207Spec::P2B219MesmeristGrantSkulkAndGoad(parse_p2_b2_19_mesmerist_grant_skulk_and_goad_spec(schema_version, node)?)),
        "p2_b2_19_mesmerist_skulk_damage_counter_draw" => Ok(W8BulkP207Spec::P2B219MesmeristSkulkDamageCounterDraw(parse_p2_b2_19_mesmerist_skulk_damage_counter_draw_spec(schema_version, node)?)),
        "p2_b2_27_optional_planeswalk" => Ok(W8BulkP207Spec::P2B227OptionalPlaneswalk(parse_p2_b2_27_optional_planeswalk_spec(schema_version, node)?)),
        "p2_b2_31_rose_tyler_bad_wolf" => Ok(W8BulkP207Spec::P2B231RoseTylerBadWolf(parse_p2_b2_31_rose_tyler_bad_wolf_spec(schema_version, node)?)),
        "p2_b2_32_vault_87_ch2" => Ok(W8BulkP207Spec::P2B232Vault87Ch2(parse_p2_b2_32_vault_87_ch2_spec(schema_version, node)?)),
        "p2_b2_37_midnight_crusader_shuttle_villainous" => Ok(W8BulkP207Spec::P2B237MidnightCrusaderShuttleVillainous(parse_p2_b2_37_midnight_crusader_shuttle_villainous_spec(schema_version, node)?)),
        "p2_b2_43_adipose_offspring_etb" => Ok(W8BulkP207Spec::P2B243AdiposeOffspringEtb(parse_p2_b2_43_adipose_offspring_etb_spec(schema_version, node)?)),
        "p2_b2_48_everything_comes_to_dust" => Ok(W8BulkP207Spec::P2B248EverythingComesToDust(parse_p2_b2_48_everything_comes_to_dust_spec(schema_version, node)?)),
        "p2_b3_15_gilraen_blink" => Ok(W8BulkP207Spec::P2B315GilraenBlink(parse_p2_b3_15_gilraen_blink_spec(schema_version, node)?)),
        "p2_b3_32_anrakyr_the_traveller_attack" => Ok(W8BulkP207Spec::P2B332AnrakyrTheTravellerAttack(parse_p2_b3_32_anrakyr_the_traveller_attack_spec(schema_version, node)?)),
        "p2_b3_38_triarch_stalker_relay" => Ok(W8BulkP207Spec::P2B338TriarchStalkerRelay(parse_p2_b3_38_triarch_stalker_relay_spec(schema_version, node)?)),
        "p2_b3_41_psionic_ritual_exile_self" => Ok(W8BulkP207Spec::P2B341PsionicRitualExileSelf(parse_p2_b3_41_psionic_ritual_exile_self_spec(schema_version, node)?)),
        "p2_b3_41_psionic_ritual_replicate" => Ok(W8BulkP207Spec::P2B341PsionicRitualReplicate(parse_p2_b3_41_psionic_ritual_replicate_spec(schema_version, node)?)),
        "p2_b3_41_psionic_ritual_resolve" => Ok(W8BulkP207Spec::P2B341PsionicRitualResolve(parse_p2_b3_41_psionic_ritual_resolve_spec(schema_version, node)?)),
        "p2_b3_43_cryptic_pursuit_dies" => Ok(W8BulkP207Spec::P2B343CrypticPursuitDies(parse_p2_b3_43_cryptic_pursuit_dies_spec(schema_version, node)?)),
        "p2_b4_53_order_of_succession_direction" => Ok(W8BulkP207Spec::P2B453OrderOfSuccessionDirection(parse_p2_b4_53_order_of_succession_direction_spec(schema_version, node)?)),
        "p2_b4_54_serene_master" => Ok(W8BulkP207Spec::P2B454SereneMaster(parse_p2_b4_54_serene_master_spec(schema_version, node)?)),
        "p2_b4_60_ruhan_of_the_fomori" => Ok(W8BulkP207Spec::P2B460RuhanOfTheFomori(parse_p2_b4_60_ruhan_of_the_fomori_spec(schema_version, node)?)),
        "p2_b5_01_scattering_stroke" => Ok(W8BulkP207Spec::P2B501ScatteringStroke(parse_p2_b5_01_scattering_stroke_spec(schema_version, node)?)),
        "p2_b5_05_cantankerous_captain" => Ok(W8BulkP207Spec::P2B505CantankerousCaptain(parse_p2_b5_05_cantankerous_captain_spec(schema_version, node)?)),
        "p2_b5_18_we_say_thee_nay" => Ok(W8BulkP207Spec::P2B518WeSayTheeNay(parse_p2_b5_18_we_say_thee_nay_spec(schema_version, node)?)),
        "p2_b5_31_powerful_broker" => Ok(W8BulkP207Spec::P2B531PowerfulBroker(parse_p2_b5_31_powerful_broker_spec(schema_version, node)?)),
        "p2_b5_35_x23_deadly_weapon" => Ok(W8BulkP207Spec::P2B535X23DeadlyWeapon(parse_p2_b5_35_x23_deadly_weapon_spec(schema_version, node)?)),
        "p2_b5_42_heartless_act" => Ok(W8BulkP207Spec::P2B542HeartlessAct(parse_p2_b5_42_heartless_act_spec(schema_version, node)?)),
        "p2_b5_42_heartless_act_destroy" => Ok(W8BulkP207Spec::P2B542HeartlessActDestroy(parse_p2_b5_42_heartless_act_destroy_spec(schema_version, node)?)),
        "p2_b5_42_heartless_act_remove" => Ok(W8BulkP207Spec::P2B542HeartlessActRemove(parse_p2_b5_42_heartless_act_remove_spec(schema_version, node)?)),
        "p2_b5_54_fatal_fissure" => Ok(W8BulkP207Spec::P2B554FatalFissure(parse_p2_b5_54_fatal_fissure_spec(schema_version, node)?)),
        "p2_b5_58_sahagin_trigger" => Ok(W8BulkP207Spec::P2B558SahaginTrigger(parse_p2_b5_58_sahagin_trigger_spec(schema_version, node)?)),
        "p2_b5_59_joraga_invocation" => Ok(W8BulkP207Spec::P2B559JoragaInvocation(parse_p2_b5_59_joraga_invocation_spec(schema_version, node)?)),
        "p2_b6_21_steer_clear" => Ok(W8BulkP207Spec::P2B621SteerClear(parse_p2_b6_21_steer_clear_spec(schema_version, node)?)),
        "p2_b6_25_boros_strike_captain" => Ok(W8BulkP207Spec::P2B625BorosStrikeCaptain(parse_p2_b6_25_boros_strike_captain_spec(schema_version, node)?)),
        "p2_b6_27_fear_fire_foes" => Ok(W8BulkP207Spec::P2B627FearFireFoes(parse_p2_b6_27_fear_fire_foes_spec(schema_version, node)?)),
        "p2_b6_35_elrond_scry_counters" => Ok(W8BulkP207Spec::P2B635ElrondScryCounters(parse_p2_b6_35_elrond_scry_counters_spec(schema_version, node)?)),
        "p2_b6_35_elrond_target_draw" => Ok(W8BulkP207Spec::P2B635ElrondTargetDraw(parse_p2_b6_35_elrond_target_draw_spec(schema_version, node)?)),
        "p2_b6_53_spark_of_creativity" => Ok(W8BulkP207Spec::P2B653SparkOfCreativity(parse_p2_b6_53_spark_of_creativity_spec(schema_version, node)?)),
        "p2_b6_55_cry_of_the_carnarium" => Ok(W8BulkP207Spec::P2B655CryOfTheCarnarium(parse_p2_b6_55_cry_of_the_carnarium_spec(schema_version, node)?)),
        "p2_b6_57_banishing_slash" => Ok(W8BulkP207Spec::P2B657BanishingSlash(parse_p2_b6_57_banishing_slash_spec(schema_version, node)?)),
        "p2_b7_03_consuming_tide" => Ok(W8BulkP207Spec::P2B703ConsumingTide(parse_p2_b7_03_consuming_tide_spec(schema_version, node)?)),
        "p2_b7_26_settle_the_score" => Ok(W8BulkP207Spec::P2B726SettleTheScore(parse_p2_b7_26_settle_the_score_spec(schema_version, node)?)),
        "p2_b7_29_lucky_clover" => Ok(W8BulkP207Spec::P2B729LuckyClover(parse_p2_b7_29_lucky_clover_spec(schema_version, node)?)),
        other => Err(LoweringError::native(format!(
            "unsupported w8_bulk_p2_07 legacy op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6() {
        let node: Value = serde_json::from_str("{\"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"p2_b1_13_tangletrove_kelp_animate_clues\", \"p2_b1_13_version\": 1, \"power\": 6, \"toughness\": 6}").expect("valid json");
        assert!(parse_w8_bulk_p2_07_spec(5, &node).is_err());
        assert!(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(0, &node).is_err());
    }

    #[test]
    fn rejects_unknown_extra_key() {
        let node: Value = serde_json::from_str("{\"__unexpected_extra_key__\": true, \"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"p2_b1_13_tangletrove_kelp_animate_clues\", \"p2_b1_13_version\": 1, \"power\": 6, \"toughness\": 6}").expect("valid json");
        assert!(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_required_key() {
        let node: Value = serde_json::from_str("{\"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"p2_b1_13_tangletrove_kelp_animate_clues\", \"p2_b1_13_version\": 1, \"power\": 6}").expect("valid json");
        assert!(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_mismatched_op_tag() {
        let node: Value = serde_json::from_str("{\"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"wrong_opcode_name\", \"p2_b1_13_version\": 1, \"power\": 6, \"toughness\": 6}").expect("valid json");
        assert!(parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_w8_bulk_p2_07_spec(6, &json!(["not_an_object"])).is_err());
        assert!(parse_w8_bulk_p2_07_spec(6, &json!("string_payload")).is_err());
        assert!(parse_w8_bulk_p2_07_spec(6, &json!(42)).is_err());
    }

    #[test]
    fn parses_batch_1_specs() {
        {
            let node: Value = serde_json::from_str("{\"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"p2_b1_13_tangletrove_kelp_animate_clues\", \"p2_b1_13_version\": 1, \"power\": 6, \"toughness\": 6}").expect("valid json p2_b1_13_tangletrove_kelp_animate_clues");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b1_13_tangletrove_kelp_animate_clues");
            assert_eq!(parsed.op_name(), "p2_b1_13_tangletrove_kelp_animate_clues");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_15_plasma_caster_coin_exile_or_damage\", \"p2_b1_15_version\": 1}").expect("valid json p2_b1_15_plasma_caster_coin_exile_or_damage");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b1_15_plasma_caster_coin_exile_or_damage");
            assert_eq!(parsed.op_name(), "p2_b1_15_plasma_caster_coin_exile_or_damage");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"equipped\": {\"kind\": \"source_attachment\", \"relation\": \"equipped_object\", \"required_card_type\": \"creature\", \"schema_version\": 2}, \"op\": \"p2_b1_17_t45_upkeep_pay_energy\", \"p2_b1_17_version\": 1}").expect("valid json p2_b1_17_t45_upkeep_pay_energy");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b1_17_t45_upkeep_pay_energy");
            assert_eq!(parsed.op_name(), "p2_b1_17_t45_upkeep_pay_energy");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"exile_count\": 4, \"mana_cost\": \"{3}{B}\", \"op\": \"p2_b1_19_locker_grant_escape\", \"p2_b1_19_version\": 1}").expect("valid json p2_b1_19_locker_grant_escape");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b1_19_locker_grant_escape");
            assert_eq!(parsed.op_name(), "p2_b1_19_locker_grant_escape");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"amount\": 3, \"op\": \"p2_b2_06_next_face_down_cost_reduction\", \"p2_b2_06_version\": 1}").expect("valid json p2_b2_06_next_face_down_cost_reduction");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_06_next_face_down_cost_reduction");
            assert_eq!(parsed.op_name(), "p2_b2_06_next_face_down_cost_reduction");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_08_clavileno_attack_bless\", \"p2_b2_08_version\": 1}").expect("valid json p2_b2_08_clavileno_attack_bless");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_08_clavileno_attack_bless");
            assert_eq!(parsed.op_name(), "p2_b2_08_clavileno_attack_bless");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\", \"B\"], \"keywords\": [\"Flying\"], \"power\": \"4\", \"toughness\": \"3\", \"type_line\": \"Token Creature \\u2014 Vampire Demon\"}, \"draw\": 1, \"name\": \"Vampire Demon Token\", \"op\": \"p2_b2_08_clavileno_demon_dies\", \"p2_b2_08_version\": 1, \"quantity\": 1, \"tapped\": true}").expect("valid json p2_b2_08_clavileno_demon_dies");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_08_clavileno_demon_dies");
            assert_eq!(parsed.op_name(), "p2_b2_08_clavileno_demon_dies");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_09_narfi_chapter_1_exile\", \"p2_b2_09_version\": 1}").expect("valid json p2_b2_09_narfi_chapter_1_exile");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_09_narfi_chapter_1_exile");
            assert_eq!(parsed.op_name(), "p2_b2_09_narfi_chapter_1_exile");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"count\": 4, \"op\": \"p2_b2_09_narfi_chapter_1_mill\", \"p2_b2_09_version\": 1}").expect("valid json p2_b2_09_narfi_chapter_1_mill");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_09_narfi_chapter_1_mill");
            assert_eq!(parsed.op_name(), "p2_b2_09_narfi_chapter_1_mill");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_09_narfi_chapter_23_grant_cast\", \"p2_b2_09_version\": 1}").expect("valid json p2_b2_09_narfi_chapter_23_grant_cast");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_09_narfi_chapter_23_grant_cast");
            assert_eq!(parsed.op_name(), "p2_b2_09_narfi_chapter_23_grant_cast");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_10_xolatoyac_end_step_untap_with_counters\", \"p2_b2_10_version\": 1}").expect("valid json p2_b2_10_xolatoyac_end_step_untap_with_counters");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_10_xolatoyac_end_step_untap_with_counters");
            assert_eq!(parsed.op_name(), "p2_b2_10_xolatoyac_end_step_untap_with_counters");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"counter\": \"flood\", \"op\": \"p2_b2_10_xolatoyac_flood_land\", \"p2_b2_10_version\": 1}").expect("valid json p2_b2_10_xolatoyac_flood_land");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_10_xolatoyac_flood_land");
            assert_eq!(parsed.op_name(), "p2_b2_10_xolatoyac_flood_land");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_11_cult_of_skaro_attack\", \"p2_b2_11_version\": 1}").expect("valid json p2_b2_11_cult_of_skaro_attack");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_11_cult_of_skaro_attack");
            assert_eq!(parsed.op_name(), "p2_b2_11_cult_of_skaro_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_11_cyber_conversion\", \"p2_b2_11_version\": 1}").expect("valid json p2_b2_11_cyber_conversion");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_11_cyber_conversion");
            assert_eq!(parsed.op_name(), "p2_b2_11_cyber_conversion");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"name\": \"Human Noble Token\", \"op\": \"p2_b2_18_girl_chapter_1\", \"p2_b2_18_version\": 1, \"quantity\": 1, \"vanishing\": 3}").expect("valid json p2_b2_18_girl_chapter_1");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_18_girl_chapter_1");
            assert_eq!(parsed.op_name(), "p2_b2_18_girl_chapter_1");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"name\": \"Horse Token\", \"op\": \"p2_b2_18_girl_chapter_2\", \"p2_b2_18_version\": 1, \"quantity\": 1}").expect("valid json p2_b2_18_girl_chapter_2");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_18_girl_chapter_2");
            assert_eq!(parsed.op_name(), "p2_b2_18_girl_chapter_2");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_18_girl_chapter_3\", \"p2_b2_18_version\": 1}").expect("valid json p2_b2_18_girl_chapter_3");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_18_girl_chapter_3");
            assert_eq!(parsed.op_name(), "p2_b2_18_girl_chapter_3");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_19_mesmerist_grant_skulk_and_goad\", \"p2_b2_19_version\": 1}").expect("valid json p2_b2_19_mesmerist_grant_skulk_and_goad");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_19_mesmerist_grant_skulk_and_goad");
            assert_eq!(parsed.op_name(), "p2_b2_19_mesmerist_grant_skulk_and_goad");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"counters\": 1, \"draw\": 1, \"op\": \"p2_b2_19_mesmerist_skulk_damage_counter_draw\", \"p2_b2_19_version\": 1}").expect("valid json p2_b2_19_mesmerist_skulk_damage_counter_draw");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_19_mesmerist_skulk_damage_counter_draw");
            assert_eq!(parsed.op_name(), "p2_b2_19_mesmerist_skulk_damage_counter_draw");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
    }

    #[test]
    fn parses_batch_2_specs() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_27_optional_planeswalk\", \"p2_b2_27_version\": 1}").expect("valid json p2_b2_27_optional_planeswalk");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_27_optional_planeswalk");
            assert_eq!(parsed.op_name(), "p2_b2_27_optional_planeswalk");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_31_rose_tyler_bad_wolf\", \"p2_b2_31_version\": 1}").expect("valid json p2_b2_31_rose_tyler_bad_wolf");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_31_rose_tyler_bad_wolf");
            assert_eq!(parsed.op_name(), "p2_b2_31_rose_tyler_bad_wolf");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_32_vault_87_ch2\", \"p2_b2_32_version\": 1}").expect("valid json p2_b2_32_vault_87_ch2");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_32_vault_87_ch2");
            assert_eq!(parsed.op_name(), "p2_b2_32_vault_87_ch2");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_37_midnight_crusader_shuttle_villainous\", \"p2_b2_37_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b2_37_midnight_crusader_shuttle_villainous");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_37_midnight_crusader_shuttle_villainous");
            assert_eq!(parsed.op_name(), "p2_b2_37_midnight_crusader_shuttle_villainous");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_43_adipose_offspring_etb\", \"p2_b2_43_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b2_43_adipose_offspring_etb");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_43_adipose_offspring_etb");
            assert_eq!(parsed.op_name(), "p2_b2_43_adipose_offspring_etb");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_48_everything_comes_to_dust\", \"p2_b2_48_version\": 1}").expect("valid json p2_b2_48_everything_comes_to_dust");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b2_48_everything_comes_to_dust");
            assert_eq!(parsed.op_name(), "p2_b2_48_everything_comes_to_dust");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_15_gilraen_blink\", \"p2_b3_15_version\": 1, \"player\": \"$controller\", \"target\": \"$target.0\"}").expect("valid json p2_b3_15_gilraen_blink");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_15_gilraen_blink");
            assert_eq!(parsed.op_name(), "p2_b3_15_gilraen_blink");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_32_anrakyr_the_traveller_attack\", \"p2_b3_32_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_32_anrakyr_the_traveller_attack");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_32_anrakyr_the_traveller_attack");
            assert_eq!(parsed.op_name(), "p2_b3_32_anrakyr_the_traveller_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_38_triarch_stalker_relay\", \"p2_b3_38_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_38_triarch_stalker_relay");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_38_triarch_stalker_relay");
            assert_eq!(parsed.op_name(), "p2_b3_38_triarch_stalker_relay");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_41_psionic_ritual_exile_self\", \"p2_b3_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_41_psionic_ritual_exile_self");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_41_psionic_ritual_exile_self");
            assert_eq!(parsed.op_name(), "p2_b3_41_psionic_ritual_exile_self");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_41_psionic_ritual_replicate\", \"p2_b3_41_version\": 1, \"subtype\": \"horror\"}").expect("valid json p2_b3_41_psionic_ritual_replicate");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_41_psionic_ritual_replicate");
            assert_eq!(parsed.op_name(), "p2_b3_41_psionic_ritual_replicate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_41_psionic_ritual_resolve\", \"p2_b3_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_41_psionic_ritual_resolve");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_41_psionic_ritual_resolve");
            assert_eq!(parsed.op_name(), "p2_b3_41_psionic_ritual_resolve");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_43_cryptic_pursuit_dies\", \"p2_b3_43_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_43_cryptic_pursuit_dies");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b3_43_cryptic_pursuit_dies");
            assert_eq!(parsed.op_name(), "p2_b3_43_cryptic_pursuit_dies");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_53_order_of_succession_direction\", \"p2_b4_53_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_53_order_of_succession_direction");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b4_53_order_of_succession_direction");
            assert_eq!(parsed.op_name(), "p2_b4_53_order_of_succession_direction");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_54_serene_master\", \"p2_b4_54_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_54_serene_master");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b4_54_serene_master");
            assert_eq!(parsed.op_name(), "p2_b4_54_serene_master");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_60_ruhan_of_the_fomori\", \"p2_b4_60_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_60_ruhan_of_the_fomori");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b4_60_ruhan_of_the_fomori");
            assert_eq!(parsed.op_name(), "p2_b4_60_ruhan_of_the_fomori");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_01_scattering_stroke\", \"p2_b5_01_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_01_scattering_stroke");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_01_scattering_stroke");
            assert_eq!(parsed.op_name(), "p2_b5_01_scattering_stroke");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_05_cantankerous_captain\", \"p2_b5_05_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_05_cantankerous_captain");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_05_cantankerous_captain");
            assert_eq!(parsed.op_name(), "p2_b5_05_cantankerous_captain");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_18_we_say_thee_nay\", \"p2_b5_18_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_18_we_say_thee_nay");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_18_we_say_thee_nay");
            assert_eq!(parsed.op_name(), "p2_b5_18_we_say_thee_nay");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn parses_batch_3_specs() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_31_powerful_broker\", \"p2_b5_31_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_31_powerful_broker");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_31_powerful_broker");
            assert_eq!(parsed.op_name(), "p2_b5_31_powerful_broker");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_35_x23_deadly_weapon\", \"p2_b5_35_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_35_x23_deadly_weapon");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_35_x23_deadly_weapon");
            assert_eq!(parsed.op_name(), "p2_b5_35_x23_deadly_weapon");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_42_heartless_act\", \"p2_b5_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_42_heartless_act");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_42_heartless_act");
            assert_eq!(parsed.op_name(), "p2_b5_42_heartless_act");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_42_heartless_act_destroy\", \"p2_b5_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_42_heartless_act_destroy");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_42_heartless_act_destroy");
            assert_eq!(parsed.op_name(), "p2_b5_42_heartless_act_destroy");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_42_heartless_act_remove\", \"p2_b5_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_42_heartless_act_remove");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_42_heartless_act_remove");
            assert_eq!(parsed.op_name(), "p2_b5_42_heartless_act_remove");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"earthbend_amount\": 4, \"op\": \"p2_b5_54_fatal_fissure\", \"p2_b5_54_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_54_fatal_fissure");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_54_fatal_fissure");
            assert_eq!(parsed.op_name(), "p2_b5_54_fatal_fissure");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_58_sahagin_trigger\", \"p2_b5_58_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_58_sahagin_trigger");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_58_sahagin_trigger");
            assert_eq!(parsed.op_name(), "p2_b5_58_sahagin_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_59_joraga_invocation\", \"p2_b5_59_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_59_joraga_invocation");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b5_59_joraga_invocation");
            assert_eq!(parsed.op_name(), "p2_b5_59_joraga_invocation");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_21_steer_clear\", \"p2_b6_21_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_21_steer_clear");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_21_steer_clear");
            assert_eq!(parsed.op_name(), "p2_b6_21_steer_clear");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_25_boros_strike_captain\", \"p2_b6_25_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_25_boros_strike_captain");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_25_boros_strike_captain");
            assert_eq!(parsed.op_name(), "p2_b6_25_boros_strike_captain");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_27_fear_fire_foes\", \"p2_b6_27_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_27_fear_fire_foes");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_27_fear_fire_foes");
            assert_eq!(parsed.op_name(), "p2_b6_27_fear_fire_foes");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_35_elrond_scry_counters\", \"p2_b6_35_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_35_elrond_scry_counters");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_35_elrond_scry_counters");
            assert_eq!(parsed.op_name(), "p2_b6_35_elrond_scry_counters");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_35_elrond_target_draw\", \"p2_b6_35_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_35_elrond_target_draw");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_35_elrond_target_draw");
            assert_eq!(parsed.op_name(), "p2_b6_35_elrond_target_draw");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_53_spark_of_creativity\", \"p2_b6_53_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_53_spark_of_creativity");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_53_spark_of_creativity");
            assert_eq!(parsed.op_name(), "p2_b6_53_spark_of_creativity");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_55_cry_of_the_carnarium\", \"p2_b6_55_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_55_cry_of_the_carnarium");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_55_cry_of_the_carnarium");
            assert_eq!(parsed.op_name(), "p2_b6_55_cry_of_the_carnarium");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_57_banishing_slash\", \"p2_b6_57_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_57_banishing_slash");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b6_57_banishing_slash");
            assert_eq!(parsed.op_name(), "p2_b6_57_banishing_slash");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_03_consuming_tide\", \"p2_b7_03_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_03_consuming_tide");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b7_03_consuming_tide");
            assert_eq!(parsed.op_name(), "p2_b7_03_consuming_tide");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_26_settle_the_score\", \"p2_b7_26_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_26_settle_the_score");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b7_26_settle_the_score");
            assert_eq!(parsed.op_name(), "p2_b7_26_settle_the_score");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_29_lucky_clover\", \"p2_b7_29_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_29_lucky_clover");
            let parsed = parse_w8_bulk_p2_07_spec(6, &node).expect("parse p2_b7_29_lucky_clover");
            assert_eq!(parsed.op_name(), "p2_b7_29_lucky_clover");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn classifies_all_ops_into_neutral_families() {
        let all_ops = [
            "p2_b1_13_tangletrove_kelp_animate_clues",
            "p2_b1_15_plasma_caster_coin_exile_or_damage",
            "p2_b1_17_t45_upkeep_pay_energy",
            "p2_b1_19_locker_grant_escape",
            "p2_b2_06_next_face_down_cost_reduction",
            "p2_b2_08_clavileno_attack_bless",
            "p2_b2_08_clavileno_demon_dies",
            "p2_b2_09_narfi_chapter_1_exile",
            "p2_b2_09_narfi_chapter_1_mill",
            "p2_b2_09_narfi_chapter_23_grant_cast",
            "p2_b2_10_xolatoyac_end_step_untap_with_counters",
            "p2_b2_10_xolatoyac_flood_land",
            "p2_b2_11_cult_of_skaro_attack",
            "p2_b2_11_cyber_conversion",
            "p2_b2_18_girl_chapter_1",
            "p2_b2_18_girl_chapter_2",
            "p2_b2_18_girl_chapter_3",
            "p2_b2_19_mesmerist_grant_skulk_and_goad",
            "p2_b2_19_mesmerist_skulk_damage_counter_draw",
            "p2_b2_27_optional_planeswalk",
            "p2_b2_31_rose_tyler_bad_wolf",
            "p2_b2_32_vault_87_ch2",
            "p2_b2_37_midnight_crusader_shuttle_villainous",
            "p2_b2_43_adipose_offspring_etb",
            "p2_b2_48_everything_comes_to_dust",
            "p2_b3_15_gilraen_blink",
            "p2_b3_32_anrakyr_the_traveller_attack",
            "p2_b3_38_triarch_stalker_relay",
            "p2_b3_41_psionic_ritual_exile_self",
            "p2_b3_41_psionic_ritual_replicate",
            "p2_b3_41_psionic_ritual_resolve",
            "p2_b3_43_cryptic_pursuit_dies",
            "p2_b4_53_order_of_succession_direction",
            "p2_b4_54_serene_master",
            "p2_b4_60_ruhan_of_the_fomori",
            "p2_b5_01_scattering_stroke",
            "p2_b5_05_cantankerous_captain",
            "p2_b5_18_we_say_thee_nay",
            "p2_b5_31_powerful_broker",
            "p2_b5_35_x23_deadly_weapon",
            "p2_b5_42_heartless_act",
            "p2_b5_42_heartless_act_destroy",
            "p2_b5_42_heartless_act_remove",
            "p2_b5_54_fatal_fissure",
            "p2_b5_58_sahagin_trigger",
            "p2_b5_59_joraga_invocation",
            "p2_b6_21_steer_clear",
            "p2_b6_25_boros_strike_captain",
            "p2_b6_27_fear_fire_foes",
            "p2_b6_35_elrond_scry_counters",
            "p2_b6_35_elrond_target_draw",
            "p2_b6_53_spark_of_creativity",
            "p2_b6_55_cry_of_the_carnarium",
            "p2_b6_57_banishing_slash",
            "p2_b7_03_consuming_tide",
            "p2_b7_26_settle_the_score",
            "p2_b7_29_lucky_clover",
        ];
        assert_eq!(all_ops.len(), 57);
        for op in all_ops {
            assert!(classify_w8_bulk_p2_07_op(op).is_some(), "unclassified op: {op}");
        }
        assert!(classify_w8_bulk_p2_07_op("unknown_legacy_op").is_none());
    }

    #[test]
    fn roundtrips_sample_specs_via_serde_json() {
        {
            let node: Value = serde_json::from_str("{\"add_card_types\": [\"Creature\"], \"add_subtypes\": [\"Plant\"], \"op\": \"p2_b1_13_tangletrove_kelp_animate_clues\", \"p2_b1_13_version\": 1, \"power\": 6, \"toughness\": 6}").expect("valid json");
            let parsed = parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b1_13_tangletrove_kelp_animate_clues_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_41_psionic_ritual_exile_self\", \"p2_b3_41_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b3_41_psionic_ritual_exile_self_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b3_41_psionic_ritual_exile_self_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_29_lucky_clover\", \"p2_b7_29_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b7_29_lucky_clover_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b7_29_lucky_clover_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
    }
}
