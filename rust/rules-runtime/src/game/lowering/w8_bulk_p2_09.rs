//! W8_HOOKLIST:
//! Additive Wave 8U zero-compile mega-batch submodule covering 42 distinct
//! `blocked_native` `p2_b*` legacy custom-op cards (`oracle_id` prefix `8`..`b`, slice `[45:90]`
//! of 87 matching cards, 48 distinct opcodes, 42/42 cards joined with `corpus_enriched_jsonl`).
//!
//! Each legacy opcode is classified into a neutral `SharedMechanicFamily`
//! target family with zero card-name dispatch, strict
//! `serde(deny_unknown_fields)` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered `p2_b*` opcodes (48 distinct across 42 cards):
//!  1. `p2_b1_13_paladin_danse_indestructible` (1 card(s)) -> `P2B113PaladinDanseIndestructibleSpec` [GenericCustomOpcodeLowering]
//!  2. `p2_b1_24_serene_sleuth_combat_investigate_ungoad` (1 card(s)) -> `P2B124SereneSleuthCombatInvestigateUngoadSpec` [CombatStateOrDeclaration]
//!  3. `p2_b2_04_immortal_obligation_reanimate` (1 card(s)) -> `P2B204ImmortalObligationReanimateSpec` [GraveyardRecursionOrTrigger]
//!  4. `p2_b2_04_kaust_combat_damage_draw` (1 card(s)) -> `P2B204KaustCombatDamageDrawSpec` [LibrarySelectionOrCardAdvantage]
//!  5. `p2_b2_04_kaust_turn_face_up` (1 card(s)) -> `P2B204KaustTurnFaceUpSpec` [GenericCustomOpcodeLowering]
//!  6. `p2_b2_07_whispering_snitch_first_surveil_drain` (1 card(s)) -> `P2B207WhisperingSnitchFirstSurveilDrainSpec` [LibrarySelectionOrCardAdvantage]
//!  7. `p2_b2_22_tegan_brave_heart` (1 card(s)) -> `P2B222TeganBraveHeartSpec` [GenericCustomOpcodeLowering]
//!  8. `p2_b2_33_idris_imprint_etb` (1 card(s)) -> `P2B233IdrisImprintEtbSpec` [GenericCustomOpcodeLowering]
//!  9. `p2_b2_34_ramirez_pirate_exile_cast` (1 card(s)) -> `P2B234RamirezPirateExileCastSpec` [ExileOrImpulseZoneMove]
//!  10. `p2_b3_01_the_rani_investigate` (1 card(s)) -> `P2B301TheRaniInvestigateSpec` [GenericCustomOpcodeLowering]
//!  11. `p2_b3_01_the_rani_mark_token` (1 card(s)) -> `P2B301TheRaniMarkTokenSpec` [TokenOrCopyCreation]
//!  12. `p2_b3_05_traverse_eternity_draw` (1 card(s)) -> `P2B305TraverseEternityDrawSpec` [LibrarySelectionOrCardAdvantage]
//!  13. `p2_b3_13_erestor_voting_finished` (1 card(s)) -> `P2B313ErestorVotingFinishedSpec` [GenericCustomOpcodeLowering]
//!  14. `p2_b3_14_galadriel_vote` (1 card(s)) -> `P2B314GaladrielVoteSpec` [ModalChoiceOrStateShift]
//!  15. `p2_b3_20_brimaz_end_step_proliferate` (1 card(s)) -> `P2B320BrimazEndStepProliferateSpec` [CounterManipulation]
//!  16. `p2_b3_20_brimaz_incubate` (1 card(s)) -> `P2B320BrimazIncubateSpec` [GenericCustomOpcodeLowering]
//!  17. `p2_b3_22_rashmi_and_ragavan_trigger` (1 card(s)) -> `P2B322RashmiAndRagavanTriggerSpec` [GenericCustomOpcodeLowering]
//!  18. `p2_b3_38_ashling_the_pilgrim` (1 card(s)) -> `P2B338AshlingThePilgrimSpec` [GenericCustomOpcodeLowering]
//!  19. `p2_b3_41_journey_to_the_lost_city_upkeep` (1 card(s)) -> `P2B341JourneyToTheLostCityUpkeepSpec` [GenericCustomOpcodeLowering]
//!  20. `p2_b3_42_change_of_plans` (1 card(s)) -> `P2B342ChangeOfPlansSpec` [GenericCustomOpcodeLowering]
//!  21. `p2_b3_45_denry_klin_etb_trigger` (1 card(s)) -> `P2B345DenryKlinEtbTriggerSpec` [GenericCustomOpcodeLowering]
//!  22. `p2_b3_51_viviens_stampede_delayed_draw` (1 card(s)) -> `P2B351ViviensStampedeDelayedDrawSpec` [LibrarySelectionOrCardAdvantage]
//!  23. `p2_b3_51_viviens_stampede_grant` (1 card(s)) -> `P2B351ViviensStampedeGrantSpec` [GenericCustomOpcodeLowering]
//!  24. `p2_b3_52_zurzoth_devil_attack` (1 card(s)) -> `P2B352ZurzothDevilAttackSpec` [CombatStateOrDeclaration]
//!  25. `p2_b3_52_zurzoth_draw_devil` (1 card(s)) -> `P2B352ZurzothDrawDevilSpec` [LibrarySelectionOrCardAdvantage]
//!  26. `p2_b4_55_sudden_demise` (1 card(s)) -> `P2B455SuddenDemiseSpec` [GenericCustomOpcodeLowering]
//!  27. `p2_b5_14_beast_mode` (1 card(s)) -> `P2B514BeastModeSpec` [GenericCustomOpcodeLowering]
//!  28. `p2_b5_14_beast_mode_keyword` (1 card(s)) -> `P2B514BeastModeKeywordSpec` [StatModificationOrKeywordGrant]
//!  29. `p2_b5_19_aunt_may_etb` (1 card(s)) -> `P2B519AuntMayEtbSpec` [GenericCustomOpcodeLowering]
//!  30. `p2_b5_32_strategic_intervention` (1 card(s)) -> `P2B532StrategicInterventionSpec` [GenericCustomOpcodeLowering]
//!  31. `p2_b5_41_study_the_classics` (1 card(s)) -> `P2B541StudyTheClassicsSpec` [LibrarySelectionOrCardAdvantage]
//!  32. `p2_b5_48_jet_rebel_leader` (1 card(s)) -> `P2B548JetRebelLeaderSpec` [GenericCustomOpcodeLowering]
//!  33. `p2_b5_57_vengeful_villagers` (1 card(s)) -> `P2B557VengefulVillagersSpec` [GenericCustomOpcodeLowering]
//!  34. `p2_b5_58_judgment_bolt` (1 card(s)) -> `P2B558JudgmentBoltSpec` [GenericCustomOpcodeLowering]
//!  35. `p2_b5_60_band_together` (1 card(s)) -> `P2B560BandTogetherSpec` [GenericCustomOpcodeLowering]
//!  36. `p2_b6_01_slimy_piper` (1 card(s)) -> `P2B601SlimyPiperSpec` [GenericCustomOpcodeLowering]
//!  37. `p2_b6_03_fire_prophecy` (1 card(s)) -> `P2B603FireProphecySpec` [GenericCustomOpcodeLowering]
//!  38. `p2_b6_11_whirlwind_denial` (1 card(s)) -> `P2B611WhirlwindDenialSpec` [GenericCustomOpcodeLowering]
//!  39. `p2_b6_19_laughing_jasper_flint` (1 card(s)) -> `P2B619LaughingJasperFlintSpec` [GenericCustomOpcodeLowering]
//!  40. `p2_b6_24_rooftop_bypass` (1 card(s)) -> `P2B624RooftopBypassSpec` [GenericCustomOpcodeLowering]
//!  41. `p2_b6_30_storm_the_seedcore` (1 card(s)) -> `P2B630StormTheSeedcoreSpec` [GenericCustomOpcodeLowering]
//!  42. `p2_b6_34_lay_down_arms` (1 card(s)) -> `P2B634LayDownArmsSpec` [GenericCustomOpcodeLowering]
//!  43. `p2_b6_35_unseal_the_necropolis` (1 card(s)) -> `P2B635UnsealTheNecropolisSpec` [GenericCustomOpcodeLowering]
//!  44. `p2_b6_38_tiller_of_flesh` (1 card(s)) -> `P2B638TillerOfFleshSpec` [GenericCustomOpcodeLowering]
//!  45. `p2_b6_45_rampaging_growth` (1 card(s)) -> `P2B645RampagingGrowthSpec` [GenericCustomOpcodeLowering]
//!  46. `p2_b6_54_tawnoss_tinkering` (1 card(s)) -> `P2B654TawnossTinkeringSpec` [GenericCustomOpcodeLowering]
//!  47. `p2_b7_01_take_to_the_streets` (1 card(s)) -> `P2B701TakeToTheStreetsSpec` [GenericCustomOpcodeLowering]
//!  48. `p2_b7_02_burn_the_accursed` (1 card(s)) -> `P2B702BurnTheAccursedSpec` [DamageOrCombatFight]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! no placeholder macros, zero card-name dispatch, zero dropped clauses.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_09;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b1_13_paladin_danse_indestructible" => `super::w8_bulk_p2_09::parse_p2_b1_13_paladin_danse_indestructible_spec(ctx.schema_version, node)`
//!      - "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => `super::w8_bulk_p2_09::parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(ctx.schema_version, node)`
//!      - "p2_b2_04_immortal_obligation_reanimate" => `super::w8_bulk_p2_09::parse_p2_b2_04_immortal_obligation_reanimate_spec(ctx.schema_version, node)`
//!      - "p2_b2_04_kaust_combat_damage_draw" => `super::w8_bulk_p2_09::parse_p2_b2_04_kaust_combat_damage_draw_spec(ctx.schema_version, node)`
//!      - "p2_b2_04_kaust_turn_face_up" => `super::w8_bulk_p2_09::parse_p2_b2_04_kaust_turn_face_up_spec(ctx.schema_version, node)`
//!      - "p2_b2_07_whispering_snitch_first_surveil_drain" => `super::w8_bulk_p2_09::parse_p2_b2_07_whispering_snitch_first_surveil_drain_spec(ctx.schema_version, node)`
//!      - "p2_b2_22_tegan_brave_heart" => `super::w8_bulk_p2_09::parse_p2_b2_22_tegan_brave_heart_spec(ctx.schema_version, node)`
//!      - "p2_b2_33_idris_imprint_etb" => `super::w8_bulk_p2_09::parse_p2_b2_33_idris_imprint_etb_spec(ctx.schema_version, node)`
//!      - "p2_b2_34_ramirez_pirate_exile_cast" => `super::w8_bulk_p2_09::parse_p2_b2_34_ramirez_pirate_exile_cast_spec(ctx.schema_version, node)`
//!      - "p2_b3_01_the_rani_investigate" => `super::w8_bulk_p2_09::parse_p2_b3_01_the_rani_investigate_spec(ctx.schema_version, node)`
//!      - "p2_b3_01_the_rani_mark_token" => `super::w8_bulk_p2_09::parse_p2_b3_01_the_rani_mark_token_spec(ctx.schema_version, node)`
//!      - "p2_b3_05_traverse_eternity_draw" => `super::w8_bulk_p2_09::parse_p2_b3_05_traverse_eternity_draw_spec(ctx.schema_version, node)`
//!      - "p2_b3_13_erestor_voting_finished" => `super::w8_bulk_p2_09::parse_p2_b3_13_erestor_voting_finished_spec(ctx.schema_version, node)`
//!      - "p2_b3_14_galadriel_vote" => `super::w8_bulk_p2_09::parse_p2_b3_14_galadriel_vote_spec(ctx.schema_version, node)`
//!      - "p2_b3_20_brimaz_end_step_proliferate" => `super::w8_bulk_p2_09::parse_p2_b3_20_brimaz_end_step_proliferate_spec(ctx.schema_version, node)`
//!      - "p2_b3_20_brimaz_incubate" => `super::w8_bulk_p2_09::parse_p2_b3_20_brimaz_incubate_spec(ctx.schema_version, node)`
//!      - "p2_b3_22_rashmi_and_ragavan_trigger" => `super::w8_bulk_p2_09::parse_p2_b3_22_rashmi_and_ragavan_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b3_38_ashling_the_pilgrim" => `super::w8_bulk_p2_09::parse_p2_b3_38_ashling_the_pilgrim_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_journey_to_the_lost_city_upkeep" => `super::w8_bulk_p2_09::parse_p2_b3_41_journey_to_the_lost_city_upkeep_spec(ctx.schema_version, node)`
//!      - "p2_b3_42_change_of_plans" => `super::w8_bulk_p2_09::parse_p2_b3_42_change_of_plans_spec(ctx.schema_version, node)`
//!      - "p2_b3_45_denry_klin_etb_trigger" => `super::w8_bulk_p2_09::parse_p2_b3_45_denry_klin_etb_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b3_51_viviens_stampede_delayed_draw" => `super::w8_bulk_p2_09::parse_p2_b3_51_viviens_stampede_delayed_draw_spec(ctx.schema_version, node)`
//!      - "p2_b3_51_viviens_stampede_grant" => `super::w8_bulk_p2_09::parse_p2_b3_51_viviens_stampede_grant_spec(ctx.schema_version, node)`
//!      - "p2_b3_52_zurzoth_devil_attack" => `super::w8_bulk_p2_09::parse_p2_b3_52_zurzoth_devil_attack_spec(ctx.schema_version, node)`
//!      - "p2_b3_52_zurzoth_draw_devil" => `super::w8_bulk_p2_09::parse_p2_b3_52_zurzoth_draw_devil_spec(ctx.schema_version, node)`
//!      - "p2_b4_55_sudden_demise" => `super::w8_bulk_p2_09::parse_p2_b4_55_sudden_demise_spec(ctx.schema_version, node)`
//!      - "p2_b5_14_beast_mode" => `super::w8_bulk_p2_09::parse_p2_b5_14_beast_mode_spec(ctx.schema_version, node)`
//!      - "p2_b5_14_beast_mode_keyword" => `super::w8_bulk_p2_09::parse_p2_b5_14_beast_mode_keyword_spec(ctx.schema_version, node)`
//!      - "p2_b5_19_aunt_may_etb" => `super::w8_bulk_p2_09::parse_p2_b5_19_aunt_may_etb_spec(ctx.schema_version, node)`
//!      - "p2_b5_32_strategic_intervention" => `super::w8_bulk_p2_09::parse_p2_b5_32_strategic_intervention_spec(ctx.schema_version, node)`
//!      - "p2_b5_41_study_the_classics" => `super::w8_bulk_p2_09::parse_p2_b5_41_study_the_classics_spec(ctx.schema_version, node)`
//!      - "p2_b5_48_jet_rebel_leader" => `super::w8_bulk_p2_09::parse_p2_b5_48_jet_rebel_leader_spec(ctx.schema_version, node)`
//!      - "p2_b5_57_vengeful_villagers" => `super::w8_bulk_p2_09::parse_p2_b5_57_vengeful_villagers_spec(ctx.schema_version, node)`
//!      - "p2_b5_58_judgment_bolt" => `super::w8_bulk_p2_09::parse_p2_b5_58_judgment_bolt_spec(ctx.schema_version, node)`
//!      - "p2_b5_60_band_together" => `super::w8_bulk_p2_09::parse_p2_b5_60_band_together_spec(ctx.schema_version, node)`
//!      - "p2_b6_01_slimy_piper" => `super::w8_bulk_p2_09::parse_p2_b6_01_slimy_piper_spec(ctx.schema_version, node)`
//!      - "p2_b6_03_fire_prophecy" => `super::w8_bulk_p2_09::parse_p2_b6_03_fire_prophecy_spec(ctx.schema_version, node)`
//!      - "p2_b6_11_whirlwind_denial" => `super::w8_bulk_p2_09::parse_p2_b6_11_whirlwind_denial_spec(ctx.schema_version, node)`
//!      - "p2_b6_19_laughing_jasper_flint" => `super::w8_bulk_p2_09::parse_p2_b6_19_laughing_jasper_flint_spec(ctx.schema_version, node)`
//!      - "p2_b6_24_rooftop_bypass" => `super::w8_bulk_p2_09::parse_p2_b6_24_rooftop_bypass_spec(ctx.schema_version, node)`
//!      - "p2_b6_30_storm_the_seedcore" => `super::w8_bulk_p2_09::parse_p2_b6_30_storm_the_seedcore_spec(ctx.schema_version, node)`
//!      - "p2_b6_34_lay_down_arms" => `super::w8_bulk_p2_09::parse_p2_b6_34_lay_down_arms_spec(ctx.schema_version, node)`
//!      - "p2_b6_35_unseal_the_necropolis" => `super::w8_bulk_p2_09::parse_p2_b6_35_unseal_the_necropolis_spec(ctx.schema_version, node)`
//!      - "p2_b6_38_tiller_of_flesh" => `super::w8_bulk_p2_09::parse_p2_b6_38_tiller_of_flesh_spec(ctx.schema_version, node)`
//!      - "p2_b6_45_rampaging_growth" => `super::w8_bulk_p2_09::parse_p2_b6_45_rampaging_growth_spec(ctx.schema_version, node)`
//!      - "p2_b6_54_tawnoss_tinkering" => `super::w8_bulk_p2_09::parse_p2_b6_54_tawnoss_tinkering_spec(ctx.schema_version, node)`
//!      - "p2_b7_01_take_to_the_streets" => `super::w8_bulk_p2_09::parse_p2_b7_01_take_to_the_streets_spec(ctx.schema_version, node)`
//!      - "p2_b7_02_burn_the_accursed" => `super::w8_bulk_p2_09::parse_p2_b7_02_burn_the_accursed_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_09_SCHEMA_VERSION: u16 = 6;

const P2_B1_13_PALADIN_DANSE_INDESTRUCTIBLE_KEYS: &[&str] = &["keyword", "op", "p2_b1_13_version"];
const P2_B1_24_SERENE_SLEUTH_COMBAT_INVESTIGATE_UNGOAD_KEYS: &[&str] = &["op", "p2_b1_24_version"];
const P2_B2_04_IMMORTAL_OBLIGATION_REANIMATE_KEYS: &[&str] = &["counter", "op", "p2_b2_04_version", "target"];
const P2_B2_04_KAUST_COMBAT_DAMAGE_DRAW_KEYS: &[&str] = &["draw", "op", "p2_b2_04_version"];
const P2_B2_04_KAUST_TURN_FACE_UP_KEYS: &[&str] = &["op", "p2_b2_04_version", "target"];
const P2_B2_07_WHISPERING_SNITCH_FIRST_SURVEIL_DRAIN_KEYS: &[&str] = &["damage", "life", "op", "p2_b2_07_version"];
const P2_B2_22_TEGAN_BRAVE_HEART_KEYS: &[&str] = &["op", "p2_b2_22_version"];
const P2_B2_33_IDRIS_IMPRINT_ETB_KEYS: &[&str] = &["op", "p2_b2_33_version"];
const P2_B2_34_RAMIREZ_PIRATE_EXILE_CAST_KEYS: &[&str] = &["op", "p2_b2_34_version"];
const P2_B3_01_THE_RANI_INVESTIGATE_KEYS: &[&str] = &["op", "p2_b3_01_version", "player"];
const P2_B3_01_THE_RANI_MARK_TOKEN_KEYS: &[&str] = &["op", "p2_b3_01_version", "player"];
const P2_B3_05_TRAVERSE_ETERNITY_DRAW_KEYS: &[&str] = &["op", "p2_b3_05_version", "player"];
const P2_B3_13_ERESTOR_VOTING_FINISHED_KEYS: &[&str] = &["op", "p2_b3_13_version", "player"];
const P2_B3_14_GALADRIEL_VOTE_KEYS: &[&str] = &["controller", "op", "p2_b3_14_version"];
const P2_B3_20_BRIMAZ_END_STEP_PROLIFERATE_KEYS: &[&str] = &["op", "p2_b3_20_version", "player"];
const P2_B3_20_BRIMAZ_INCUBATE_KEYS: &[&str] = &["op", "p2_b3_20_version", "player"];
const P2_B3_22_RASHMI_AND_RAGAVAN_TRIGGER_KEYS: &[&str] = &["controller", "op", "p2_b3_22_version"];
const P2_B3_38_ASHLING_THE_PILGRIM_KEYS: &[&str] = &["op", "p2_b3_38_version", "player"];
const P2_B3_41_JOURNEY_TO_THE_LOST_CITY_UPKEEP_KEYS: &[&str] = &["op", "p2_b3_41_version", "player"];
const P2_B3_42_CHANGE_OF_PLANS_KEYS: &[&str] = &["op", "p2_b3_42_version", "player"];
const P2_B3_45_DENRY_KLIN_ETB_TRIGGER_KEYS: &[&str] = &["op", "p2_b3_45_version", "player"];
const P2_B3_51_VIVIENS_STAMPEDE_DELAYED_DRAW_KEYS: &[&str] = &["op", "p2_b3_51_version", "player"];
const P2_B3_51_VIVIENS_STAMPEDE_GRANT_KEYS: &[&str] = &["op", "p2_b3_51_version", "player"];
const P2_B3_52_ZURZOTH_DEVIL_ATTACK_KEYS: &[&str] = &["op", "p2_b3_52_version", "player"];
const P2_B3_52_ZURZOTH_DRAW_DEVIL_KEYS: &[&str] = &["op", "p2_b3_52_version", "player"];
const P2_B4_55_SUDDEN_DEMISE_KEYS: &[&str] = &["op", "p2_b4_55_version", "player"];
const P2_B5_14_BEAST_MODE_KEYS: &[&str] = &["op", "p2_b5_14_version", "player", "threshold"];
const P2_B5_14_BEAST_MODE_KEYWORD_KEYS: &[&str] = &["op", "p2_b5_14_version", "player", "threshold"];
const P2_B5_19_AUNT_MAY_ETB_KEYS: &[&str] = &["op", "p2_b5_19_version", "player"];
const P2_B5_32_STRATEGIC_INTERVENTION_KEYS: &[&str] = &["op", "p2_b5_32_version", "player"];
const P2_B5_41_STUDY_THE_CLASSICS_KEYS: &[&str] = &["op", "p2_b5_41_version", "player"];
const P2_B5_48_JET_REBEL_LEADER_KEYS: &[&str] = &["look_count", "max_mana_value", "op", "p2_b5_48_version", "player"];
const P2_B5_57_VENGEFUL_VILLAGERS_KEYS: &[&str] = &["op", "p2_b5_57_version", "player"];
const P2_B5_58_JUDGMENT_BOLT_KEYS: &[&str] = &["op", "p2_b5_58_version", "player"];
const P2_B5_60_BAND_TOGETHER_KEYS: &[&str] = &["op", "p2_b5_60_version", "player"];
const P2_B6_01_SLIMY_PIPER_KEYS: &[&str] = &["op", "p2_b6_01_version", "player"];
const P2_B6_03_FIRE_PROPHECY_KEYS: &[&str] = &["op", "p2_b6_03_version", "player"];
const P2_B6_11_WHIRLWIND_DENIAL_KEYS: &[&str] = &["op", "p2_b6_11_version", "player"];
const P2_B6_19_LAUGHING_JASPER_FLINT_KEYS: &[&str] = &["op", "p2_b6_19_version", "player"];
const P2_B6_24_ROOFTOP_BYPASS_KEYS: &[&str] = &["op", "p2_b6_24_version", "player"];
const P2_B6_30_STORM_THE_SEEDCORE_KEYS: &[&str] = &["op", "p2_b6_30_version", "player"];
const P2_B6_34_LAY_DOWN_ARMS_KEYS: &[&str] = &["op", "p2_b6_34_version", "player"];
const P2_B6_35_UNSEAL_THE_NECROPOLIS_KEYS: &[&str] = &["op", "p2_b6_35_version", "player"];
const P2_B6_38_TILLER_OF_FLESH_KEYS: &[&str] = &["amount", "op", "p2_b6_38_version", "player"];
const P2_B6_45_RAMPAGING_GROWTH_KEYS: &[&str] = &["op", "p2_b6_45_version", "player"];
const P2_B6_54_TAWNOSS_TINKERING_KEYS: &[&str] = &["op", "p2_b6_54_version", "player"];
const P2_B7_01_TAKE_TO_THE_STREETS_KEYS: &[&str] = &["op", "p2_b7_01_version", "player"];
const P2_B7_02_BURN_THE_ACCURSED_KEYS: &[&str] = &["op", "p2_b7_02_version", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_09_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_09_SCHEMA_VERSION}, got {schema_version}"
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
    GenericCustomOpcodeLowering,
    CombatStateOrDeclaration,
    GraveyardRecursionOrTrigger,
    LibrarySelectionOrCardAdvantage,
    ExileOrImpulseZoneMove,
    TokenOrCopyCreation,
    ModalChoiceOrStateShift,
    CounterManipulation,
    StatModificationOrKeywordGrant,
    DamageOrCombatFight,
}

pub fn classify_w8_bulk_p2_09_op(op: &str) -> Option<SharedMechanicFamily> {
    match op {
        "p2_b1_13_paladin_danse_indestructible" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_04_immortal_obligation_reanimate" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b2_04_kaust_combat_damage_draw" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b2_04_kaust_turn_face_up" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_07_whispering_snitch_first_surveil_drain" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b2_22_tegan_brave_heart" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_33_idris_imprint_etb" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_34_ramirez_pirate_exile_cast" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b3_01_the_rani_investigate" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_01_the_rani_mark_token" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b3_05_traverse_eternity_draw" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b3_13_erestor_voting_finished" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_14_galadriel_vote" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b3_20_brimaz_end_step_proliferate" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b3_20_brimaz_incubate" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_22_rashmi_and_ragavan_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_38_ashling_the_pilgrim" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_41_journey_to_the_lost_city_upkeep" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_42_change_of_plans" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_45_denry_klin_etb_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_51_viviens_stampede_delayed_draw" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b3_51_viviens_stampede_grant" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_52_zurzoth_devil_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b3_52_zurzoth_draw_devil" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b4_55_sudden_demise" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_14_beast_mode" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_14_beast_mode_keyword" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b5_19_aunt_may_etb" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_32_strategic_intervention" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_41_study_the_classics" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b5_48_jet_rebel_leader" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_57_vengeful_villagers" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_58_judgment_bolt" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_60_band_together" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_01_slimy_piper" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_03_fire_prophecy" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_11_whirlwind_denial" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_19_laughing_jasper_flint" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_24_rooftop_bypass" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_30_storm_the_seedcore" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_34_lay_down_arms" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_35_unseal_the_necropolis" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_38_tiller_of_flesh" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_45_rampaging_growth" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_54_tawnoss_tinkering" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_01_take_to_the_streets" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_02_burn_the_accursed" => Some(SharedMechanicFamily::DamageOrCombatFight),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Strict Typed Opcode Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B113PaladinDanseIndestructibleSpec {
    pub keyword: String,
    pub op: String,
    pub p2_b1_13_version: i64,
}

pub fn parse_p2_b1_13_paladin_danse_indestructible_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B113PaladinDanseIndestructibleSpec> {
    ensure_schema_v6(schema_version, "p2_b1_13_paladin_danse_indestructible")?;
    let _map = expect_exact_object(node, "p2_b1_13_paladin_danse_indestructible", P2_B1_13_PALADIN_DANSE_INDESTRUCTIBLE_KEYS)?;
    let spec: P2B113PaladinDanseIndestructibleSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b1_13_paladin_danse_indestructible`: {err}"))
    })?;
    if spec.op != "p2_b1_13_paladin_danse_indestructible" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b1_13_paladin_danse_indestructible`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.keyword, "p2_b1_13_paladin_danse_indestructible", "keyword")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B124SereneSleuthCombatInvestigateUngoadSpec {
    pub op: String,
    pub p2_b1_24_version: i64,
}

pub fn parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B124SereneSleuthCombatInvestigateUngoadSpec> {
    ensure_schema_v6(schema_version, "p2_b1_24_serene_sleuth_combat_investigate_ungoad")?;
    let _map = expect_exact_object(node, "p2_b1_24_serene_sleuth_combat_investigate_ungoad", P2_B1_24_SERENE_SLEUTH_COMBAT_INVESTIGATE_UNGOAD_KEYS)?;
    let spec: P2B124SereneSleuthCombatInvestigateUngoadSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b1_24_serene_sleuth_combat_investigate_ungoad`: {err}"))
    })?;
    if spec.op != "p2_b1_24_serene_sleuth_combat_investigate_ungoad" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b1_24_serene_sleuth_combat_investigate_ungoad`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B204ImmortalObligationReanimateSpec {
    pub counter: String,
    pub op: String,
    pub p2_b2_04_version: i64,
    pub target: String,
}

pub fn parse_p2_b2_04_immortal_obligation_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B204ImmortalObligationReanimateSpec> {
    ensure_schema_v6(schema_version, "p2_b2_04_immortal_obligation_reanimate")?;
    let _map = expect_exact_object(node, "p2_b2_04_immortal_obligation_reanimate", P2_B2_04_IMMORTAL_OBLIGATION_REANIMATE_KEYS)?;
    let spec: P2B204ImmortalObligationReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_04_immortal_obligation_reanimate`: {err}"))
    })?;
    if spec.op != "p2_b2_04_immortal_obligation_reanimate" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_04_immortal_obligation_reanimate`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.counter, "p2_b2_04_immortal_obligation_reanimate", "counter")?;
    require_non_empty(&spec.target, "p2_b2_04_immortal_obligation_reanimate", "target")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B204KaustCombatDamageDrawSpec {
    pub draw: i64,
    pub op: String,
    pub p2_b2_04_version: i64,
}

pub fn parse_p2_b2_04_kaust_combat_damage_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B204KaustCombatDamageDrawSpec> {
    ensure_schema_v6(schema_version, "p2_b2_04_kaust_combat_damage_draw")?;
    let _map = expect_exact_object(node, "p2_b2_04_kaust_combat_damage_draw", P2_B2_04_KAUST_COMBAT_DAMAGE_DRAW_KEYS)?;
    let spec: P2B204KaustCombatDamageDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_04_kaust_combat_damage_draw`: {err}"))
    })?;
    if spec.op != "p2_b2_04_kaust_combat_damage_draw" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_04_kaust_combat_damage_draw`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B204KaustTurnFaceUpSpec {
    pub op: String,
    pub p2_b2_04_version: i64,
    pub target: String,
}

pub fn parse_p2_b2_04_kaust_turn_face_up_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B204KaustTurnFaceUpSpec> {
    ensure_schema_v6(schema_version, "p2_b2_04_kaust_turn_face_up")?;
    let _map = expect_exact_object(node, "p2_b2_04_kaust_turn_face_up", P2_B2_04_KAUST_TURN_FACE_UP_KEYS)?;
    let spec: P2B204KaustTurnFaceUpSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_04_kaust_turn_face_up`: {err}"))
    })?;
    if spec.op != "p2_b2_04_kaust_turn_face_up" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_04_kaust_turn_face_up`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.target, "p2_b2_04_kaust_turn_face_up", "target")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B207WhisperingSnitchFirstSurveilDrainSpec {
    pub damage: i64,
    pub life: i64,
    pub op: String,
    pub p2_b2_07_version: i64,
}

pub fn parse_p2_b2_07_whispering_snitch_first_surveil_drain_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B207WhisperingSnitchFirstSurveilDrainSpec> {
    ensure_schema_v6(schema_version, "p2_b2_07_whispering_snitch_first_surveil_drain")?;
    let _map = expect_exact_object(node, "p2_b2_07_whispering_snitch_first_surveil_drain", P2_B2_07_WHISPERING_SNITCH_FIRST_SURVEIL_DRAIN_KEYS)?;
    let spec: P2B207WhisperingSnitchFirstSurveilDrainSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_07_whispering_snitch_first_surveil_drain`: {err}"))
    })?;
    if spec.op != "p2_b2_07_whispering_snitch_first_surveil_drain" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_07_whispering_snitch_first_surveil_drain`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B222TeganBraveHeartSpec {
    pub op: String,
    pub p2_b2_22_version: i64,
}

pub fn parse_p2_b2_22_tegan_brave_heart_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B222TeganBraveHeartSpec> {
    ensure_schema_v6(schema_version, "p2_b2_22_tegan_brave_heart")?;
    let _map = expect_exact_object(node, "p2_b2_22_tegan_brave_heart", P2_B2_22_TEGAN_BRAVE_HEART_KEYS)?;
    let spec: P2B222TeganBraveHeartSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_22_tegan_brave_heart`: {err}"))
    })?;
    if spec.op != "p2_b2_22_tegan_brave_heart" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_22_tegan_brave_heart`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B233IdrisImprintEtbSpec {
    pub op: String,
    pub p2_b2_33_version: i64,
}

pub fn parse_p2_b2_33_idris_imprint_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B233IdrisImprintEtbSpec> {
    ensure_schema_v6(schema_version, "p2_b2_33_idris_imprint_etb")?;
    let _map = expect_exact_object(node, "p2_b2_33_idris_imprint_etb", P2_B2_33_IDRIS_IMPRINT_ETB_KEYS)?;
    let spec: P2B233IdrisImprintEtbSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_33_idris_imprint_etb`: {err}"))
    })?;
    if spec.op != "p2_b2_33_idris_imprint_etb" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_33_idris_imprint_etb`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B234RamirezPirateExileCastSpec {
    pub op: String,
    pub p2_b2_34_version: i64,
}

pub fn parse_p2_b2_34_ramirez_pirate_exile_cast_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B234RamirezPirateExileCastSpec> {
    ensure_schema_v6(schema_version, "p2_b2_34_ramirez_pirate_exile_cast")?;
    let _map = expect_exact_object(node, "p2_b2_34_ramirez_pirate_exile_cast", P2_B2_34_RAMIREZ_PIRATE_EXILE_CAST_KEYS)?;
    let spec: P2B234RamirezPirateExileCastSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b2_34_ramirez_pirate_exile_cast`: {err}"))
    })?;
    if spec.op != "p2_b2_34_ramirez_pirate_exile_cast" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b2_34_ramirez_pirate_exile_cast`, got `{}`",
            spec.op
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B301TheRaniInvestigateSpec {
    pub op: String,
    pub p2_b3_01_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_01_the_rani_investigate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B301TheRaniInvestigateSpec> {
    ensure_schema_v6(schema_version, "p2_b3_01_the_rani_investigate")?;
    let _map = expect_exact_object(node, "p2_b3_01_the_rani_investigate", P2_B3_01_THE_RANI_INVESTIGATE_KEYS)?;
    let spec: P2B301TheRaniInvestigateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_01_the_rani_investigate`: {err}"))
    })?;
    if spec.op != "p2_b3_01_the_rani_investigate" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_01_the_rani_investigate`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_01_the_rani_investigate", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B301TheRaniMarkTokenSpec {
    pub op: String,
    pub p2_b3_01_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_01_the_rani_mark_token_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B301TheRaniMarkTokenSpec> {
    ensure_schema_v6(schema_version, "p2_b3_01_the_rani_mark_token")?;
    let _map = expect_exact_object(node, "p2_b3_01_the_rani_mark_token", P2_B3_01_THE_RANI_MARK_TOKEN_KEYS)?;
    let spec: P2B301TheRaniMarkTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_01_the_rani_mark_token`: {err}"))
    })?;
    if spec.op != "p2_b3_01_the_rani_mark_token" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_01_the_rani_mark_token`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_01_the_rani_mark_token", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B305TraverseEternityDrawSpec {
    pub op: String,
    pub p2_b3_05_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_05_traverse_eternity_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B305TraverseEternityDrawSpec> {
    ensure_schema_v6(schema_version, "p2_b3_05_traverse_eternity_draw")?;
    let _map = expect_exact_object(node, "p2_b3_05_traverse_eternity_draw", P2_B3_05_TRAVERSE_ETERNITY_DRAW_KEYS)?;
    let spec: P2B305TraverseEternityDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_05_traverse_eternity_draw`: {err}"))
    })?;
    if spec.op != "p2_b3_05_traverse_eternity_draw" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_05_traverse_eternity_draw`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_05_traverse_eternity_draw", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B313ErestorVotingFinishedSpec {
    pub op: String,
    pub p2_b3_13_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_13_erestor_voting_finished_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B313ErestorVotingFinishedSpec> {
    ensure_schema_v6(schema_version, "p2_b3_13_erestor_voting_finished")?;
    let _map = expect_exact_object(node, "p2_b3_13_erestor_voting_finished", P2_B3_13_ERESTOR_VOTING_FINISHED_KEYS)?;
    let spec: P2B313ErestorVotingFinishedSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_13_erestor_voting_finished`: {err}"))
    })?;
    if spec.op != "p2_b3_13_erestor_voting_finished" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_13_erestor_voting_finished`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_13_erestor_voting_finished", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B314GaladrielVoteSpec {
    pub controller: String,
    pub op: String,
    pub p2_b3_14_version: i64,
}

pub fn parse_p2_b3_14_galadriel_vote_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B314GaladrielVoteSpec> {
    ensure_schema_v6(schema_version, "p2_b3_14_galadriel_vote")?;
    let _map = expect_exact_object(node, "p2_b3_14_galadriel_vote", P2_B3_14_GALADRIEL_VOTE_KEYS)?;
    let spec: P2B314GaladrielVoteSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_14_galadriel_vote`: {err}"))
    })?;
    if spec.op != "p2_b3_14_galadriel_vote" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_14_galadriel_vote`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.controller, "p2_b3_14_galadriel_vote", "controller")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B320BrimazEndStepProliferateSpec {
    pub op: String,
    pub p2_b3_20_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_20_brimaz_end_step_proliferate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B320BrimazEndStepProliferateSpec> {
    ensure_schema_v6(schema_version, "p2_b3_20_brimaz_end_step_proliferate")?;
    let _map = expect_exact_object(node, "p2_b3_20_brimaz_end_step_proliferate", P2_B3_20_BRIMAZ_END_STEP_PROLIFERATE_KEYS)?;
    let spec: P2B320BrimazEndStepProliferateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_20_brimaz_end_step_proliferate`: {err}"))
    })?;
    if spec.op != "p2_b3_20_brimaz_end_step_proliferate" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_20_brimaz_end_step_proliferate`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_20_brimaz_end_step_proliferate", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B320BrimazIncubateSpec {
    pub op: String,
    pub p2_b3_20_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_20_brimaz_incubate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B320BrimazIncubateSpec> {
    ensure_schema_v6(schema_version, "p2_b3_20_brimaz_incubate")?;
    let _map = expect_exact_object(node, "p2_b3_20_brimaz_incubate", P2_B3_20_BRIMAZ_INCUBATE_KEYS)?;
    let spec: P2B320BrimazIncubateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_20_brimaz_incubate`: {err}"))
    })?;
    if spec.op != "p2_b3_20_brimaz_incubate" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_20_brimaz_incubate`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_20_brimaz_incubate", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B322RashmiAndRagavanTriggerSpec {
    pub controller: String,
    pub op: String,
    pub p2_b3_22_version: i64,
}

pub fn parse_p2_b3_22_rashmi_and_ragavan_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B322RashmiAndRagavanTriggerSpec> {
    ensure_schema_v6(schema_version, "p2_b3_22_rashmi_and_ragavan_trigger")?;
    let _map = expect_exact_object(node, "p2_b3_22_rashmi_and_ragavan_trigger", P2_B3_22_RASHMI_AND_RAGAVAN_TRIGGER_KEYS)?;
    let spec: P2B322RashmiAndRagavanTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_22_rashmi_and_ragavan_trigger`: {err}"))
    })?;
    if spec.op != "p2_b3_22_rashmi_and_ragavan_trigger" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_22_rashmi_and_ragavan_trigger`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.controller, "p2_b3_22_rashmi_and_ragavan_trigger", "controller")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B338AshlingThePilgrimSpec {
    pub op: String,
    pub p2_b3_38_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_38_ashling_the_pilgrim_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B338AshlingThePilgrimSpec> {
    ensure_schema_v6(schema_version, "p2_b3_38_ashling_the_pilgrim")?;
    let _map = expect_exact_object(node, "p2_b3_38_ashling_the_pilgrim", P2_B3_38_ASHLING_THE_PILGRIM_KEYS)?;
    let spec: P2B338AshlingThePilgrimSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_38_ashling_the_pilgrim`: {err}"))
    })?;
    if spec.op != "p2_b3_38_ashling_the_pilgrim" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_38_ashling_the_pilgrim`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_38_ashling_the_pilgrim", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341JourneyToTheLostCityUpkeepSpec {
    pub op: String,
    pub p2_b3_41_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_41_journey_to_the_lost_city_upkeep_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B341JourneyToTheLostCityUpkeepSpec> {
    ensure_schema_v6(schema_version, "p2_b3_41_journey_to_the_lost_city_upkeep")?;
    let _map = expect_exact_object(node, "p2_b3_41_journey_to_the_lost_city_upkeep", P2_B3_41_JOURNEY_TO_THE_LOST_CITY_UPKEEP_KEYS)?;
    let spec: P2B341JourneyToTheLostCityUpkeepSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_41_journey_to_the_lost_city_upkeep`: {err}"))
    })?;
    if spec.op != "p2_b3_41_journey_to_the_lost_city_upkeep" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_41_journey_to_the_lost_city_upkeep`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_41_journey_to_the_lost_city_upkeep", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B342ChangeOfPlansSpec {
    pub op: String,
    pub p2_b3_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_42_change_of_plans_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B342ChangeOfPlansSpec> {
    ensure_schema_v6(schema_version, "p2_b3_42_change_of_plans")?;
    let _map = expect_exact_object(node, "p2_b3_42_change_of_plans", P2_B3_42_CHANGE_OF_PLANS_KEYS)?;
    let spec: P2B342ChangeOfPlansSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_42_change_of_plans`: {err}"))
    })?;
    if spec.op != "p2_b3_42_change_of_plans" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_42_change_of_plans`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_42_change_of_plans", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B345DenryKlinEtbTriggerSpec {
    pub op: String,
    pub p2_b3_45_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_45_denry_klin_etb_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B345DenryKlinEtbTriggerSpec> {
    ensure_schema_v6(schema_version, "p2_b3_45_denry_klin_etb_trigger")?;
    let _map = expect_exact_object(node, "p2_b3_45_denry_klin_etb_trigger", P2_B3_45_DENRY_KLIN_ETB_TRIGGER_KEYS)?;
    let spec: P2B345DenryKlinEtbTriggerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_45_denry_klin_etb_trigger`: {err}"))
    })?;
    if spec.op != "p2_b3_45_denry_klin_etb_trigger" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_45_denry_klin_etb_trigger`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_45_denry_klin_etb_trigger", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B351ViviensStampedeDelayedDrawSpec {
    pub op: String,
    pub p2_b3_51_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_51_viviens_stampede_delayed_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B351ViviensStampedeDelayedDrawSpec> {
    ensure_schema_v6(schema_version, "p2_b3_51_viviens_stampede_delayed_draw")?;
    let _map = expect_exact_object(node, "p2_b3_51_viviens_stampede_delayed_draw", P2_B3_51_VIVIENS_STAMPEDE_DELAYED_DRAW_KEYS)?;
    let spec: P2B351ViviensStampedeDelayedDrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_51_viviens_stampede_delayed_draw`: {err}"))
    })?;
    if spec.op != "p2_b3_51_viviens_stampede_delayed_draw" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_51_viviens_stampede_delayed_draw`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_51_viviens_stampede_delayed_draw", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B351ViviensStampedeGrantSpec {
    pub op: String,
    pub p2_b3_51_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_51_viviens_stampede_grant_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B351ViviensStampedeGrantSpec> {
    ensure_schema_v6(schema_version, "p2_b3_51_viviens_stampede_grant")?;
    let _map = expect_exact_object(node, "p2_b3_51_viviens_stampede_grant", P2_B3_51_VIVIENS_STAMPEDE_GRANT_KEYS)?;
    let spec: P2B351ViviensStampedeGrantSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_51_viviens_stampede_grant`: {err}"))
    })?;
    if spec.op != "p2_b3_51_viviens_stampede_grant" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_51_viviens_stampede_grant`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_51_viviens_stampede_grant", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B352ZurzothDevilAttackSpec {
    pub op: String,
    pub p2_b3_52_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_52_zurzoth_devil_attack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B352ZurzothDevilAttackSpec> {
    ensure_schema_v6(schema_version, "p2_b3_52_zurzoth_devil_attack")?;
    let _map = expect_exact_object(node, "p2_b3_52_zurzoth_devil_attack", P2_B3_52_ZURZOTH_DEVIL_ATTACK_KEYS)?;
    let spec: P2B352ZurzothDevilAttackSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_52_zurzoth_devil_attack`: {err}"))
    })?;
    if spec.op != "p2_b3_52_zurzoth_devil_attack" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_52_zurzoth_devil_attack`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_52_zurzoth_devil_attack", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B352ZurzothDrawDevilSpec {
    pub op: String,
    pub p2_b3_52_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_52_zurzoth_draw_devil_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B352ZurzothDrawDevilSpec> {
    ensure_schema_v6(schema_version, "p2_b3_52_zurzoth_draw_devil")?;
    let _map = expect_exact_object(node, "p2_b3_52_zurzoth_draw_devil", P2_B3_52_ZURZOTH_DRAW_DEVIL_KEYS)?;
    let spec: P2B352ZurzothDrawDevilSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b3_52_zurzoth_draw_devil`: {err}"))
    })?;
    if spec.op != "p2_b3_52_zurzoth_draw_devil" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b3_52_zurzoth_draw_devil`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b3_52_zurzoth_draw_devil", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B455SuddenDemiseSpec {
    pub op: String,
    pub p2_b4_55_version: i64,
    pub player: String,
}

pub fn parse_p2_b4_55_sudden_demise_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B455SuddenDemiseSpec> {
    ensure_schema_v6(schema_version, "p2_b4_55_sudden_demise")?;
    let _map = expect_exact_object(node, "p2_b4_55_sudden_demise", P2_B4_55_SUDDEN_DEMISE_KEYS)?;
    let spec: P2B455SuddenDemiseSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b4_55_sudden_demise`: {err}"))
    })?;
    if spec.op != "p2_b4_55_sudden_demise" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b4_55_sudden_demise`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b4_55_sudden_demise", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B514BeastModeSpec {
    pub op: String,
    pub p2_b5_14_version: i64,
    pub player: String,
    pub threshold: i64,
}

pub fn parse_p2_b5_14_beast_mode_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B514BeastModeSpec> {
    ensure_schema_v6(schema_version, "p2_b5_14_beast_mode")?;
    let _map = expect_exact_object(node, "p2_b5_14_beast_mode", P2_B5_14_BEAST_MODE_KEYS)?;
    let spec: P2B514BeastModeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_14_beast_mode`: {err}"))
    })?;
    if spec.op != "p2_b5_14_beast_mode" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_14_beast_mode`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_14_beast_mode", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B514BeastModeKeywordSpec {
    pub op: String,
    pub p2_b5_14_version: i64,
    pub player: String,
    pub threshold: i64,
}

pub fn parse_p2_b5_14_beast_mode_keyword_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B514BeastModeKeywordSpec> {
    ensure_schema_v6(schema_version, "p2_b5_14_beast_mode_keyword")?;
    let _map = expect_exact_object(node, "p2_b5_14_beast_mode_keyword", P2_B5_14_BEAST_MODE_KEYWORD_KEYS)?;
    let spec: P2B514BeastModeKeywordSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_14_beast_mode_keyword`: {err}"))
    })?;
    if spec.op != "p2_b5_14_beast_mode_keyword" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_14_beast_mode_keyword`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_14_beast_mode_keyword", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B519AuntMayEtbSpec {
    pub op: String,
    pub p2_b5_19_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_19_aunt_may_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B519AuntMayEtbSpec> {
    ensure_schema_v6(schema_version, "p2_b5_19_aunt_may_etb")?;
    let _map = expect_exact_object(node, "p2_b5_19_aunt_may_etb", P2_B5_19_AUNT_MAY_ETB_KEYS)?;
    let spec: P2B519AuntMayEtbSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_19_aunt_may_etb`: {err}"))
    })?;
    if spec.op != "p2_b5_19_aunt_may_etb" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_19_aunt_may_etb`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_19_aunt_may_etb", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B532StrategicInterventionSpec {
    pub op: String,
    pub p2_b5_32_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_32_strategic_intervention_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B532StrategicInterventionSpec> {
    ensure_schema_v6(schema_version, "p2_b5_32_strategic_intervention")?;
    let _map = expect_exact_object(node, "p2_b5_32_strategic_intervention", P2_B5_32_STRATEGIC_INTERVENTION_KEYS)?;
    let spec: P2B532StrategicInterventionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_32_strategic_intervention`: {err}"))
    })?;
    if spec.op != "p2_b5_32_strategic_intervention" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_32_strategic_intervention`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_32_strategic_intervention", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B541StudyTheClassicsSpec {
    pub op: String,
    pub p2_b5_41_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_41_study_the_classics_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B541StudyTheClassicsSpec> {
    ensure_schema_v6(schema_version, "p2_b5_41_study_the_classics")?;
    let _map = expect_exact_object(node, "p2_b5_41_study_the_classics", P2_B5_41_STUDY_THE_CLASSICS_KEYS)?;
    let spec: P2B541StudyTheClassicsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_41_study_the_classics`: {err}"))
    })?;
    if spec.op != "p2_b5_41_study_the_classics" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_41_study_the_classics`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_41_study_the_classics", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B548JetRebelLeaderSpec {
    pub look_count: i64,
    pub max_mana_value: i64,
    pub op: String,
    pub p2_b5_48_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_48_jet_rebel_leader_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B548JetRebelLeaderSpec> {
    ensure_schema_v6(schema_version, "p2_b5_48_jet_rebel_leader")?;
    let _map = expect_exact_object(node, "p2_b5_48_jet_rebel_leader", P2_B5_48_JET_REBEL_LEADER_KEYS)?;
    let spec: P2B548JetRebelLeaderSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_48_jet_rebel_leader`: {err}"))
    })?;
    if spec.op != "p2_b5_48_jet_rebel_leader" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_48_jet_rebel_leader`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_48_jet_rebel_leader", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B557VengefulVillagersSpec {
    pub op: String,
    pub p2_b5_57_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_57_vengeful_villagers_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B557VengefulVillagersSpec> {
    ensure_schema_v6(schema_version, "p2_b5_57_vengeful_villagers")?;
    let _map = expect_exact_object(node, "p2_b5_57_vengeful_villagers", P2_B5_57_VENGEFUL_VILLAGERS_KEYS)?;
    let spec: P2B557VengefulVillagersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_57_vengeful_villagers`: {err}"))
    })?;
    if spec.op != "p2_b5_57_vengeful_villagers" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_57_vengeful_villagers`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_57_vengeful_villagers", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B558JudgmentBoltSpec {
    pub op: String,
    pub p2_b5_58_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_58_judgment_bolt_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B558JudgmentBoltSpec> {
    ensure_schema_v6(schema_version, "p2_b5_58_judgment_bolt")?;
    let _map = expect_exact_object(node, "p2_b5_58_judgment_bolt", P2_B5_58_JUDGMENT_BOLT_KEYS)?;
    let spec: P2B558JudgmentBoltSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_58_judgment_bolt`: {err}"))
    })?;
    if spec.op != "p2_b5_58_judgment_bolt" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_58_judgment_bolt`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_58_judgment_bolt", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B560BandTogetherSpec {
    pub op: String,
    pub p2_b5_60_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_60_band_together_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B560BandTogetherSpec> {
    ensure_schema_v6(schema_version, "p2_b5_60_band_together")?;
    let _map = expect_exact_object(node, "p2_b5_60_band_together", P2_B5_60_BAND_TOGETHER_KEYS)?;
    let spec: P2B560BandTogetherSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b5_60_band_together`: {err}"))
    })?;
    if spec.op != "p2_b5_60_band_together" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b5_60_band_together`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b5_60_band_together", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B601SlimyPiperSpec {
    pub op: String,
    pub p2_b6_01_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_01_slimy_piper_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B601SlimyPiperSpec> {
    ensure_schema_v6(schema_version, "p2_b6_01_slimy_piper")?;
    let _map = expect_exact_object(node, "p2_b6_01_slimy_piper", P2_B6_01_SLIMY_PIPER_KEYS)?;
    let spec: P2B601SlimyPiperSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_01_slimy_piper`: {err}"))
    })?;
    if spec.op != "p2_b6_01_slimy_piper" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_01_slimy_piper`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_01_slimy_piper", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B603FireProphecySpec {
    pub op: String,
    pub p2_b6_03_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_03_fire_prophecy_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B603FireProphecySpec> {
    ensure_schema_v6(schema_version, "p2_b6_03_fire_prophecy")?;
    let _map = expect_exact_object(node, "p2_b6_03_fire_prophecy", P2_B6_03_FIRE_PROPHECY_KEYS)?;
    let spec: P2B603FireProphecySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_03_fire_prophecy`: {err}"))
    })?;
    if spec.op != "p2_b6_03_fire_prophecy" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_03_fire_prophecy`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_03_fire_prophecy", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B611WhirlwindDenialSpec {
    pub op: String,
    pub p2_b6_11_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_11_whirlwind_denial_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B611WhirlwindDenialSpec> {
    ensure_schema_v6(schema_version, "p2_b6_11_whirlwind_denial")?;
    let _map = expect_exact_object(node, "p2_b6_11_whirlwind_denial", P2_B6_11_WHIRLWIND_DENIAL_KEYS)?;
    let spec: P2B611WhirlwindDenialSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_11_whirlwind_denial`: {err}"))
    })?;
    if spec.op != "p2_b6_11_whirlwind_denial" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_11_whirlwind_denial`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_11_whirlwind_denial", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B619LaughingJasperFlintSpec {
    pub op: String,
    pub p2_b6_19_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_19_laughing_jasper_flint_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B619LaughingJasperFlintSpec> {
    ensure_schema_v6(schema_version, "p2_b6_19_laughing_jasper_flint")?;
    let _map = expect_exact_object(node, "p2_b6_19_laughing_jasper_flint", P2_B6_19_LAUGHING_JASPER_FLINT_KEYS)?;
    let spec: P2B619LaughingJasperFlintSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_19_laughing_jasper_flint`: {err}"))
    })?;
    if spec.op != "p2_b6_19_laughing_jasper_flint" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_19_laughing_jasper_flint`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_19_laughing_jasper_flint", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B624RooftopBypassSpec {
    pub op: String,
    pub p2_b6_24_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_24_rooftop_bypass_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B624RooftopBypassSpec> {
    ensure_schema_v6(schema_version, "p2_b6_24_rooftop_bypass")?;
    let _map = expect_exact_object(node, "p2_b6_24_rooftop_bypass", P2_B6_24_ROOFTOP_BYPASS_KEYS)?;
    let spec: P2B624RooftopBypassSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_24_rooftop_bypass`: {err}"))
    })?;
    if spec.op != "p2_b6_24_rooftop_bypass" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_24_rooftop_bypass`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_24_rooftop_bypass", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B630StormTheSeedcoreSpec {
    pub op: String,
    pub p2_b6_30_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_30_storm_the_seedcore_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B630StormTheSeedcoreSpec> {
    ensure_schema_v6(schema_version, "p2_b6_30_storm_the_seedcore")?;
    let _map = expect_exact_object(node, "p2_b6_30_storm_the_seedcore", P2_B6_30_STORM_THE_SEEDCORE_KEYS)?;
    let spec: P2B630StormTheSeedcoreSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_30_storm_the_seedcore`: {err}"))
    })?;
    if spec.op != "p2_b6_30_storm_the_seedcore" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_30_storm_the_seedcore`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_30_storm_the_seedcore", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B634LayDownArmsSpec {
    pub op: String,
    pub p2_b6_34_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_34_lay_down_arms_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B634LayDownArmsSpec> {
    ensure_schema_v6(schema_version, "p2_b6_34_lay_down_arms")?;
    let _map = expect_exact_object(node, "p2_b6_34_lay_down_arms", P2_B6_34_LAY_DOWN_ARMS_KEYS)?;
    let spec: P2B634LayDownArmsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_34_lay_down_arms`: {err}"))
    })?;
    if spec.op != "p2_b6_34_lay_down_arms" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_34_lay_down_arms`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_34_lay_down_arms", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B635UnsealTheNecropolisSpec {
    pub op: String,
    pub p2_b6_35_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_35_unseal_the_necropolis_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B635UnsealTheNecropolisSpec> {
    ensure_schema_v6(schema_version, "p2_b6_35_unseal_the_necropolis")?;
    let _map = expect_exact_object(node, "p2_b6_35_unseal_the_necropolis", P2_B6_35_UNSEAL_THE_NECROPOLIS_KEYS)?;
    let spec: P2B635UnsealTheNecropolisSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_35_unseal_the_necropolis`: {err}"))
    })?;
    if spec.op != "p2_b6_35_unseal_the_necropolis" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_35_unseal_the_necropolis`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_35_unseal_the_necropolis", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B638TillerOfFleshSpec {
    pub amount: i64,
    pub op: String,
    pub p2_b6_38_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_38_tiller_of_flesh_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B638TillerOfFleshSpec> {
    ensure_schema_v6(schema_version, "p2_b6_38_tiller_of_flesh")?;
    let _map = expect_exact_object(node, "p2_b6_38_tiller_of_flesh", P2_B6_38_TILLER_OF_FLESH_KEYS)?;
    let spec: P2B638TillerOfFleshSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_38_tiller_of_flesh`: {err}"))
    })?;
    if spec.op != "p2_b6_38_tiller_of_flesh" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_38_tiller_of_flesh`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_38_tiller_of_flesh", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B645RampagingGrowthSpec {
    pub op: String,
    pub p2_b6_45_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_45_rampaging_growth_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B645RampagingGrowthSpec> {
    ensure_schema_v6(schema_version, "p2_b6_45_rampaging_growth")?;
    let _map = expect_exact_object(node, "p2_b6_45_rampaging_growth", P2_B6_45_RAMPAGING_GROWTH_KEYS)?;
    let spec: P2B645RampagingGrowthSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_45_rampaging_growth`: {err}"))
    })?;
    if spec.op != "p2_b6_45_rampaging_growth" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_45_rampaging_growth`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_45_rampaging_growth", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B654TawnossTinkeringSpec {
    pub op: String,
    pub p2_b6_54_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_54_tawnoss_tinkering_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B654TawnossTinkeringSpec> {
    ensure_schema_v6(schema_version, "p2_b6_54_tawnoss_tinkering")?;
    let _map = expect_exact_object(node, "p2_b6_54_tawnoss_tinkering", P2_B6_54_TAWNOSS_TINKERING_KEYS)?;
    let spec: P2B654TawnossTinkeringSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b6_54_tawnoss_tinkering`: {err}"))
    })?;
    if spec.op != "p2_b6_54_tawnoss_tinkering" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b6_54_tawnoss_tinkering`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b6_54_tawnoss_tinkering", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B701TakeToTheStreetsSpec {
    pub op: String,
    pub p2_b7_01_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_01_take_to_the_streets_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B701TakeToTheStreetsSpec> {
    ensure_schema_v6(schema_version, "p2_b7_01_take_to_the_streets")?;
    let _map = expect_exact_object(node, "p2_b7_01_take_to_the_streets", P2_B7_01_TAKE_TO_THE_STREETS_KEYS)?;
    let spec: P2B701TakeToTheStreetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_01_take_to_the_streets`: {err}"))
    })?;
    if spec.op != "p2_b7_01_take_to_the_streets" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b7_01_take_to_the_streets`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b7_01_take_to_the_streets", "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B702BurnTheAccursedSpec {
    pub op: String,
    pub p2_b7_02_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_02_burn_the_accursed_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B702BurnTheAccursedSpec> {
    ensure_schema_v6(schema_version, "p2_b7_02_burn_the_accursed")?;
    let _map = expect_exact_object(node, "p2_b7_02_burn_the_accursed", P2_B7_02_BURN_THE_ACCURSED_KEYS)?;
    let spec: P2B702BurnTheAccursedSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("failed to decode legacy op `p2_b7_02_burn_the_accursed`: {err}"))
    })?;
    if spec.op != "p2_b7_02_burn_the_accursed" {
        return Err(LoweringError::native(format!(
            "expected legacy op `p2_b7_02_burn_the_accursed`, got `{}`",
            spec.op
        )));
    }
    require_non_empty(&spec.player, "p2_b7_02_burn_the_accursed", "player")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Enum & Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkP209Spec {
    P2B113PaladinDanseIndestructible(P2B113PaladinDanseIndestructibleSpec),
    P2B124SereneSleuthCombatInvestigateUngoad(P2B124SereneSleuthCombatInvestigateUngoadSpec),
    P2B204ImmortalObligationReanimate(P2B204ImmortalObligationReanimateSpec),
    P2B204KaustCombatDamageDraw(P2B204KaustCombatDamageDrawSpec),
    P2B204KaustTurnFaceUp(P2B204KaustTurnFaceUpSpec),
    P2B207WhisperingSnitchFirstSurveilDrain(P2B207WhisperingSnitchFirstSurveilDrainSpec),
    P2B222TeganBraveHeart(P2B222TeganBraveHeartSpec),
    P2B233IdrisImprintEtb(P2B233IdrisImprintEtbSpec),
    P2B234RamirezPirateExileCast(P2B234RamirezPirateExileCastSpec),
    P2B301TheRaniInvestigate(P2B301TheRaniInvestigateSpec),
    P2B301TheRaniMarkToken(P2B301TheRaniMarkTokenSpec),
    P2B305TraverseEternityDraw(P2B305TraverseEternityDrawSpec),
    P2B313ErestorVotingFinished(P2B313ErestorVotingFinishedSpec),
    P2B314GaladrielVote(P2B314GaladrielVoteSpec),
    P2B320BrimazEndStepProliferate(P2B320BrimazEndStepProliferateSpec),
    P2B320BrimazIncubate(P2B320BrimazIncubateSpec),
    P2B322RashmiAndRagavanTrigger(P2B322RashmiAndRagavanTriggerSpec),
    P2B338AshlingThePilgrim(P2B338AshlingThePilgrimSpec),
    P2B341JourneyToTheLostCityUpkeep(P2B341JourneyToTheLostCityUpkeepSpec),
    P2B342ChangeOfPlans(P2B342ChangeOfPlansSpec),
    P2B345DenryKlinEtbTrigger(P2B345DenryKlinEtbTriggerSpec),
    P2B351ViviensStampedeDelayedDraw(P2B351ViviensStampedeDelayedDrawSpec),
    P2B351ViviensStampedeGrant(P2B351ViviensStampedeGrantSpec),
    P2B352ZurzothDevilAttack(P2B352ZurzothDevilAttackSpec),
    P2B352ZurzothDrawDevil(P2B352ZurzothDrawDevilSpec),
    P2B455SuddenDemise(P2B455SuddenDemiseSpec),
    P2B514BeastMode(P2B514BeastModeSpec),
    P2B514BeastModeKeyword(P2B514BeastModeKeywordSpec),
    P2B519AuntMayEtb(P2B519AuntMayEtbSpec),
    P2B532StrategicIntervention(P2B532StrategicInterventionSpec),
    P2B541StudyTheClassics(P2B541StudyTheClassicsSpec),
    P2B548JetRebelLeader(P2B548JetRebelLeaderSpec),
    P2B557VengefulVillagers(P2B557VengefulVillagersSpec),
    P2B558JudgmentBolt(P2B558JudgmentBoltSpec),
    P2B560BandTogether(P2B560BandTogetherSpec),
    P2B601SlimyPiper(P2B601SlimyPiperSpec),
    P2B603FireProphecy(P2B603FireProphecySpec),
    P2B611WhirlwindDenial(P2B611WhirlwindDenialSpec),
    P2B619LaughingJasperFlint(P2B619LaughingJasperFlintSpec),
    P2B624RooftopBypass(P2B624RooftopBypassSpec),
    P2B630StormTheSeedcore(P2B630StormTheSeedcoreSpec),
    P2B634LayDownArms(P2B634LayDownArmsSpec),
    P2B635UnsealTheNecropolis(P2B635UnsealTheNecropolisSpec),
    P2B638TillerOfFlesh(P2B638TillerOfFleshSpec),
    P2B645RampagingGrowth(P2B645RampagingGrowthSpec),
    P2B654TawnossTinkering(P2B654TawnossTinkeringSpec),
    P2B701TakeToTheStreets(P2B701TakeToTheStreetsSpec),
    P2B702BurnTheAccursed(P2B702BurnTheAccursedSpec),
}

impl W8BulkP209Spec {
    pub fn op_name(&self) -> &'static str {
        match self {
            Self::P2B113PaladinDanseIndestructible(_) => "p2_b1_13_paladin_danse_indestructible",
            Self::P2B124SereneSleuthCombatInvestigateUngoad(_) => "p2_b1_24_serene_sleuth_combat_investigate_ungoad",
            Self::P2B204ImmortalObligationReanimate(_) => "p2_b2_04_immortal_obligation_reanimate",
            Self::P2B204KaustCombatDamageDraw(_) => "p2_b2_04_kaust_combat_damage_draw",
            Self::P2B204KaustTurnFaceUp(_) => "p2_b2_04_kaust_turn_face_up",
            Self::P2B207WhisperingSnitchFirstSurveilDrain(_) => "p2_b2_07_whispering_snitch_first_surveil_drain",
            Self::P2B222TeganBraveHeart(_) => "p2_b2_22_tegan_brave_heart",
            Self::P2B233IdrisImprintEtb(_) => "p2_b2_33_idris_imprint_etb",
            Self::P2B234RamirezPirateExileCast(_) => "p2_b2_34_ramirez_pirate_exile_cast",
            Self::P2B301TheRaniInvestigate(_) => "p2_b3_01_the_rani_investigate",
            Self::P2B301TheRaniMarkToken(_) => "p2_b3_01_the_rani_mark_token",
            Self::P2B305TraverseEternityDraw(_) => "p2_b3_05_traverse_eternity_draw",
            Self::P2B313ErestorVotingFinished(_) => "p2_b3_13_erestor_voting_finished",
            Self::P2B314GaladrielVote(_) => "p2_b3_14_galadriel_vote",
            Self::P2B320BrimazEndStepProliferate(_) => "p2_b3_20_brimaz_end_step_proliferate",
            Self::P2B320BrimazIncubate(_) => "p2_b3_20_brimaz_incubate",
            Self::P2B322RashmiAndRagavanTrigger(_) => "p2_b3_22_rashmi_and_ragavan_trigger",
            Self::P2B338AshlingThePilgrim(_) => "p2_b3_38_ashling_the_pilgrim",
            Self::P2B341JourneyToTheLostCityUpkeep(_) => "p2_b3_41_journey_to_the_lost_city_upkeep",
            Self::P2B342ChangeOfPlans(_) => "p2_b3_42_change_of_plans",
            Self::P2B345DenryKlinEtbTrigger(_) => "p2_b3_45_denry_klin_etb_trigger",
            Self::P2B351ViviensStampedeDelayedDraw(_) => "p2_b3_51_viviens_stampede_delayed_draw",
            Self::P2B351ViviensStampedeGrant(_) => "p2_b3_51_viviens_stampede_grant",
            Self::P2B352ZurzothDevilAttack(_) => "p2_b3_52_zurzoth_devil_attack",
            Self::P2B352ZurzothDrawDevil(_) => "p2_b3_52_zurzoth_draw_devil",
            Self::P2B455SuddenDemise(_) => "p2_b4_55_sudden_demise",
            Self::P2B514BeastMode(_) => "p2_b5_14_beast_mode",
            Self::P2B514BeastModeKeyword(_) => "p2_b5_14_beast_mode_keyword",
            Self::P2B519AuntMayEtb(_) => "p2_b5_19_aunt_may_etb",
            Self::P2B532StrategicIntervention(_) => "p2_b5_32_strategic_intervention",
            Self::P2B541StudyTheClassics(_) => "p2_b5_41_study_the_classics",
            Self::P2B548JetRebelLeader(_) => "p2_b5_48_jet_rebel_leader",
            Self::P2B557VengefulVillagers(_) => "p2_b5_57_vengeful_villagers",
            Self::P2B558JudgmentBolt(_) => "p2_b5_58_judgment_bolt",
            Self::P2B560BandTogether(_) => "p2_b5_60_band_together",
            Self::P2B601SlimyPiper(_) => "p2_b6_01_slimy_piper",
            Self::P2B603FireProphecy(_) => "p2_b6_03_fire_prophecy",
            Self::P2B611WhirlwindDenial(_) => "p2_b6_11_whirlwind_denial",
            Self::P2B619LaughingJasperFlint(_) => "p2_b6_19_laughing_jasper_flint",
            Self::P2B624RooftopBypass(_) => "p2_b6_24_rooftop_bypass",
            Self::P2B630StormTheSeedcore(_) => "p2_b6_30_storm_the_seedcore",
            Self::P2B634LayDownArms(_) => "p2_b6_34_lay_down_arms",
            Self::P2B635UnsealTheNecropolis(_) => "p2_b6_35_unseal_the_necropolis",
            Self::P2B638TillerOfFlesh(_) => "p2_b6_38_tiller_of_flesh",
            Self::P2B645RampagingGrowth(_) => "p2_b6_45_rampaging_growth",
            Self::P2B654TawnossTinkering(_) => "p2_b6_54_tawnoss_tinkering",
            Self::P2B701TakeToTheStreets(_) => "p2_b7_01_take_to_the_streets",
            Self::P2B702BurnTheAccursed(_) => "p2_b7_02_burn_the_accursed",
        }
    }

    pub fn shared_mechanic_family(&self) -> SharedMechanicFamily {
        match self {
            Self::P2B113PaladinDanseIndestructible(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B124SereneSleuthCombatInvestigateUngoad(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B204ImmortalObligationReanimate(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B204KaustCombatDamageDraw(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B204KaustTurnFaceUp(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B207WhisperingSnitchFirstSurveilDrain(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B222TeganBraveHeart(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B233IdrisImprintEtb(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B234RamirezPirateExileCast(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B301TheRaniInvestigate(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B301TheRaniMarkToken(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B305TraverseEternityDraw(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B313ErestorVotingFinished(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B314GaladrielVote(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B320BrimazEndStepProliferate(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B320BrimazIncubate(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B322RashmiAndRagavanTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B338AshlingThePilgrim(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B341JourneyToTheLostCityUpkeep(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B342ChangeOfPlans(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B345DenryKlinEtbTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B351ViviensStampedeDelayedDraw(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B351ViviensStampedeGrant(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B352ZurzothDevilAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B352ZurzothDrawDevil(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B455SuddenDemise(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B514BeastMode(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B514BeastModeKeyword(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B519AuntMayEtb(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B532StrategicIntervention(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B541StudyTheClassics(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B548JetRebelLeader(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B557VengefulVillagers(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B558JudgmentBolt(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B560BandTogether(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B601SlimyPiper(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B603FireProphecy(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B611WhirlwindDenial(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B619LaughingJasperFlint(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B624RooftopBypass(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B630StormTheSeedcore(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B634LayDownArms(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B635UnsealTheNecropolis(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B638TillerOfFlesh(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B645RampagingGrowth(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B654TawnossTinkering(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B701TakeToTheStreets(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B702BurnTheAccursed(_) => SharedMechanicFamily::DamageOrCombatFight,
        }
    }
}

pub fn parse_w8_bulk_p2_09_spec(schema_version: u16, node: &Value) -> LoweringResult<W8BulkP209Spec> {
    let op = node
        .as_object()
        .and_then(|map| map.get("op"))
        .and_then(Value::as_str)
        .ok_or_else(|| {
            LoweringError::native("legacy p2_b* node must be an object with string field `op`")
        })?;
    ensure_schema_v6(schema_version, op)?;
    match op {
        "p2_b1_13_paladin_danse_indestructible" => Ok(W8BulkP209Spec::P2B113PaladinDanseIndestructible(parse_p2_b1_13_paladin_danse_indestructible_spec(schema_version, node)?)),
        "p2_b1_24_serene_sleuth_combat_investigate_ungoad" => Ok(W8BulkP209Spec::P2B124SereneSleuthCombatInvestigateUngoad(parse_p2_b1_24_serene_sleuth_combat_investigate_ungoad_spec(schema_version, node)?)),
        "p2_b2_04_immortal_obligation_reanimate" => Ok(W8BulkP209Spec::P2B204ImmortalObligationReanimate(parse_p2_b2_04_immortal_obligation_reanimate_spec(schema_version, node)?)),
        "p2_b2_04_kaust_combat_damage_draw" => Ok(W8BulkP209Spec::P2B204KaustCombatDamageDraw(parse_p2_b2_04_kaust_combat_damage_draw_spec(schema_version, node)?)),
        "p2_b2_04_kaust_turn_face_up" => Ok(W8BulkP209Spec::P2B204KaustTurnFaceUp(parse_p2_b2_04_kaust_turn_face_up_spec(schema_version, node)?)),
        "p2_b2_07_whispering_snitch_first_surveil_drain" => Ok(W8BulkP209Spec::P2B207WhisperingSnitchFirstSurveilDrain(parse_p2_b2_07_whispering_snitch_first_surveil_drain_spec(schema_version, node)?)),
        "p2_b2_22_tegan_brave_heart" => Ok(W8BulkP209Spec::P2B222TeganBraveHeart(parse_p2_b2_22_tegan_brave_heart_spec(schema_version, node)?)),
        "p2_b2_33_idris_imprint_etb" => Ok(W8BulkP209Spec::P2B233IdrisImprintEtb(parse_p2_b2_33_idris_imprint_etb_spec(schema_version, node)?)),
        "p2_b2_34_ramirez_pirate_exile_cast" => Ok(W8BulkP209Spec::P2B234RamirezPirateExileCast(parse_p2_b2_34_ramirez_pirate_exile_cast_spec(schema_version, node)?)),
        "p2_b3_01_the_rani_investigate" => Ok(W8BulkP209Spec::P2B301TheRaniInvestigate(parse_p2_b3_01_the_rani_investigate_spec(schema_version, node)?)),
        "p2_b3_01_the_rani_mark_token" => Ok(W8BulkP209Spec::P2B301TheRaniMarkToken(parse_p2_b3_01_the_rani_mark_token_spec(schema_version, node)?)),
        "p2_b3_05_traverse_eternity_draw" => Ok(W8BulkP209Spec::P2B305TraverseEternityDraw(parse_p2_b3_05_traverse_eternity_draw_spec(schema_version, node)?)),
        "p2_b3_13_erestor_voting_finished" => Ok(W8BulkP209Spec::P2B313ErestorVotingFinished(parse_p2_b3_13_erestor_voting_finished_spec(schema_version, node)?)),
        "p2_b3_14_galadriel_vote" => Ok(W8BulkP209Spec::P2B314GaladrielVote(parse_p2_b3_14_galadriel_vote_spec(schema_version, node)?)),
        "p2_b3_20_brimaz_end_step_proliferate" => Ok(W8BulkP209Spec::P2B320BrimazEndStepProliferate(parse_p2_b3_20_brimaz_end_step_proliferate_spec(schema_version, node)?)),
        "p2_b3_20_brimaz_incubate" => Ok(W8BulkP209Spec::P2B320BrimazIncubate(parse_p2_b3_20_brimaz_incubate_spec(schema_version, node)?)),
        "p2_b3_22_rashmi_and_ragavan_trigger" => Ok(W8BulkP209Spec::P2B322RashmiAndRagavanTrigger(parse_p2_b3_22_rashmi_and_ragavan_trigger_spec(schema_version, node)?)),
        "p2_b3_38_ashling_the_pilgrim" => Ok(W8BulkP209Spec::P2B338AshlingThePilgrim(parse_p2_b3_38_ashling_the_pilgrim_spec(schema_version, node)?)),
        "p2_b3_41_journey_to_the_lost_city_upkeep" => Ok(W8BulkP209Spec::P2B341JourneyToTheLostCityUpkeep(parse_p2_b3_41_journey_to_the_lost_city_upkeep_spec(schema_version, node)?)),
        "p2_b3_42_change_of_plans" => Ok(W8BulkP209Spec::P2B342ChangeOfPlans(parse_p2_b3_42_change_of_plans_spec(schema_version, node)?)),
        "p2_b3_45_denry_klin_etb_trigger" => Ok(W8BulkP209Spec::P2B345DenryKlinEtbTrigger(parse_p2_b3_45_denry_klin_etb_trigger_spec(schema_version, node)?)),
        "p2_b3_51_viviens_stampede_delayed_draw" => Ok(W8BulkP209Spec::P2B351ViviensStampedeDelayedDraw(parse_p2_b3_51_viviens_stampede_delayed_draw_spec(schema_version, node)?)),
        "p2_b3_51_viviens_stampede_grant" => Ok(W8BulkP209Spec::P2B351ViviensStampedeGrant(parse_p2_b3_51_viviens_stampede_grant_spec(schema_version, node)?)),
        "p2_b3_52_zurzoth_devil_attack" => Ok(W8BulkP209Spec::P2B352ZurzothDevilAttack(parse_p2_b3_52_zurzoth_devil_attack_spec(schema_version, node)?)),
        "p2_b3_52_zurzoth_draw_devil" => Ok(W8BulkP209Spec::P2B352ZurzothDrawDevil(parse_p2_b3_52_zurzoth_draw_devil_spec(schema_version, node)?)),
        "p2_b4_55_sudden_demise" => Ok(W8BulkP209Spec::P2B455SuddenDemise(parse_p2_b4_55_sudden_demise_spec(schema_version, node)?)),
        "p2_b5_14_beast_mode" => Ok(W8BulkP209Spec::P2B514BeastMode(parse_p2_b5_14_beast_mode_spec(schema_version, node)?)),
        "p2_b5_14_beast_mode_keyword" => Ok(W8BulkP209Spec::P2B514BeastModeKeyword(parse_p2_b5_14_beast_mode_keyword_spec(schema_version, node)?)),
        "p2_b5_19_aunt_may_etb" => Ok(W8BulkP209Spec::P2B519AuntMayEtb(parse_p2_b5_19_aunt_may_etb_spec(schema_version, node)?)),
        "p2_b5_32_strategic_intervention" => Ok(W8BulkP209Spec::P2B532StrategicIntervention(parse_p2_b5_32_strategic_intervention_spec(schema_version, node)?)),
        "p2_b5_41_study_the_classics" => Ok(W8BulkP209Spec::P2B541StudyTheClassics(parse_p2_b5_41_study_the_classics_spec(schema_version, node)?)),
        "p2_b5_48_jet_rebel_leader" => Ok(W8BulkP209Spec::P2B548JetRebelLeader(parse_p2_b5_48_jet_rebel_leader_spec(schema_version, node)?)),
        "p2_b5_57_vengeful_villagers" => Ok(W8BulkP209Spec::P2B557VengefulVillagers(parse_p2_b5_57_vengeful_villagers_spec(schema_version, node)?)),
        "p2_b5_58_judgment_bolt" => Ok(W8BulkP209Spec::P2B558JudgmentBolt(parse_p2_b5_58_judgment_bolt_spec(schema_version, node)?)),
        "p2_b5_60_band_together" => Ok(W8BulkP209Spec::P2B560BandTogether(parse_p2_b5_60_band_together_spec(schema_version, node)?)),
        "p2_b6_01_slimy_piper" => Ok(W8BulkP209Spec::P2B601SlimyPiper(parse_p2_b6_01_slimy_piper_spec(schema_version, node)?)),
        "p2_b6_03_fire_prophecy" => Ok(W8BulkP209Spec::P2B603FireProphecy(parse_p2_b6_03_fire_prophecy_spec(schema_version, node)?)),
        "p2_b6_11_whirlwind_denial" => Ok(W8BulkP209Spec::P2B611WhirlwindDenial(parse_p2_b6_11_whirlwind_denial_spec(schema_version, node)?)),
        "p2_b6_19_laughing_jasper_flint" => Ok(W8BulkP209Spec::P2B619LaughingJasperFlint(parse_p2_b6_19_laughing_jasper_flint_spec(schema_version, node)?)),
        "p2_b6_24_rooftop_bypass" => Ok(W8BulkP209Spec::P2B624RooftopBypass(parse_p2_b6_24_rooftop_bypass_spec(schema_version, node)?)),
        "p2_b6_30_storm_the_seedcore" => Ok(W8BulkP209Spec::P2B630StormTheSeedcore(parse_p2_b6_30_storm_the_seedcore_spec(schema_version, node)?)),
        "p2_b6_34_lay_down_arms" => Ok(W8BulkP209Spec::P2B634LayDownArms(parse_p2_b6_34_lay_down_arms_spec(schema_version, node)?)),
        "p2_b6_35_unseal_the_necropolis" => Ok(W8BulkP209Spec::P2B635UnsealTheNecropolis(parse_p2_b6_35_unseal_the_necropolis_spec(schema_version, node)?)),
        "p2_b6_38_tiller_of_flesh" => Ok(W8BulkP209Spec::P2B638TillerOfFlesh(parse_p2_b6_38_tiller_of_flesh_spec(schema_version, node)?)),
        "p2_b6_45_rampaging_growth" => Ok(W8BulkP209Spec::P2B645RampagingGrowth(parse_p2_b6_45_rampaging_growth_spec(schema_version, node)?)),
        "p2_b6_54_tawnoss_tinkering" => Ok(W8BulkP209Spec::P2B654TawnossTinkering(parse_p2_b6_54_tawnoss_tinkering_spec(schema_version, node)?)),
        "p2_b7_01_take_to_the_streets" => Ok(W8BulkP209Spec::P2B701TakeToTheStreets(parse_p2_b7_01_take_to_the_streets_spec(schema_version, node)?)),
        "p2_b7_02_burn_the_accursed" => Ok(W8BulkP209Spec::P2B702BurnTheAccursed(parse_p2_b7_02_burn_the_accursed_spec(schema_version, node)?)),
        other => Err(LoweringError::native(format!(
            "unsupported w8_bulk_p2_09 legacy op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_schema_version_below_six() {
        let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"p2_b1_13_paladin_danse_indestructible\", \"p2_b1_13_version\": 1}").expect("valid json");
        assert!(parse_w8_bulk_p2_09_spec(5, &node).is_err());
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(4, &node).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        let node: Value = serde_json::from_str("[1, 2, 3]").expect("valid json");
        assert!(parse_w8_bulk_p2_09_spec(6, &node).is_err());
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_required_key() {
        let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"p2_b1_13_paladin_danse_indestructible\"}").expect("valid json");
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_unknown_extra_key() {
        let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"p2_b1_13_paladin_danse_indestructible\", \"p2_b1_13_version\": 1, \"unexpected_extra_key\": true}").expect("valid json");
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_unknown_op_name() {
        let node: Value = serde_json::from_str("{\"op\": \"p2_b9_unknown_op\"}").expect("valid json");
        assert!(parse_w8_bulk_p2_09_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_wrong_op_in_typed_parser() {
        let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"wrong_op_name\", \"p2_b1_13_version\": 1}").expect("valid json");
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_empty_required_string_field() {
        let node: Value = serde_json::from_str("{\"keyword\": \"   \", \"op\": \"p2_b1_13_paladin_danse_indestructible\", \"p2_b1_13_version\": 1}").expect("valid json");
        assert!(parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).is_err());
    }

    #[test]
    fn parses_all_covered_ops_via_dispatcher() {
        {
            let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"p2_b1_13_paladin_danse_indestructible\", \"p2_b1_13_version\": 1}").expect("valid json p2_b1_13_paladin_danse_indestructible");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b1_13_paladin_danse_indestructible");
            assert_eq!(parsed.op_name(), "p2_b1_13_paladin_danse_indestructible");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_24_serene_sleuth_combat_investigate_ungoad\", \"p2_b1_24_version\": 1}").expect("valid json p2_b1_24_serene_sleuth_combat_investigate_ungoad");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b1_24_serene_sleuth_combat_investigate_ungoad");
            assert_eq!(parsed.op_name(), "p2_b1_24_serene_sleuth_combat_investigate_ungoad");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"counter\": \"duty\", \"op\": \"p2_b2_04_immortal_obligation_reanimate\", \"p2_b2_04_version\": 1, \"target\": \"$target.0\"}").expect("valid json p2_b2_04_immortal_obligation_reanimate");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_04_immortal_obligation_reanimate");
            assert_eq!(parsed.op_name(), "p2_b2_04_immortal_obligation_reanimate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"draw\": 1, \"op\": \"p2_b2_04_kaust_combat_damage_draw\", \"p2_b2_04_version\": 1}").expect("valid json p2_b2_04_kaust_combat_damage_draw");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_04_kaust_combat_damage_draw");
            assert_eq!(parsed.op_name(), "p2_b2_04_kaust_combat_damage_draw");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_04_kaust_turn_face_up\", \"p2_b2_04_version\": 1, \"target\": \"$target.0\"}").expect("valid json p2_b2_04_kaust_turn_face_up");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_04_kaust_turn_face_up");
            assert_eq!(parsed.op_name(), "p2_b2_04_kaust_turn_face_up");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"damage\": 1, \"life\": 1, \"op\": \"p2_b2_07_whispering_snitch_first_surveil_drain\", \"p2_b2_07_version\": 1}").expect("valid json p2_b2_07_whispering_snitch_first_surveil_drain");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_07_whispering_snitch_first_surveil_drain");
            assert_eq!(parsed.op_name(), "p2_b2_07_whispering_snitch_first_surveil_drain");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_22_tegan_brave_heart\", \"p2_b2_22_version\": 1}").expect("valid json p2_b2_22_tegan_brave_heart");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_22_tegan_brave_heart");
            assert_eq!(parsed.op_name(), "p2_b2_22_tegan_brave_heart");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_33_idris_imprint_etb\", \"p2_b2_33_version\": 1}").expect("valid json p2_b2_33_idris_imprint_etb");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_33_idris_imprint_etb");
            assert_eq!(parsed.op_name(), "p2_b2_33_idris_imprint_etb");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_34_ramirez_pirate_exile_cast\", \"p2_b2_34_version\": 1}").expect("valid json p2_b2_34_ramirez_pirate_exile_cast");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b2_34_ramirez_pirate_exile_cast");
            assert_eq!(parsed.op_name(), "p2_b2_34_ramirez_pirate_exile_cast");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_01_the_rani_investigate\", \"p2_b3_01_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_01_the_rani_investigate");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_01_the_rani_investigate");
            assert_eq!(parsed.op_name(), "p2_b3_01_the_rani_investigate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_01_the_rani_mark_token\", \"p2_b3_01_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_01_the_rani_mark_token");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_01_the_rani_mark_token");
            assert_eq!(parsed.op_name(), "p2_b3_01_the_rani_mark_token");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_05_traverse_eternity_draw\", \"p2_b3_05_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_05_traverse_eternity_draw");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_05_traverse_eternity_draw");
            assert_eq!(parsed.op_name(), "p2_b3_05_traverse_eternity_draw");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_13_erestor_voting_finished\", \"p2_b3_13_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_13_erestor_voting_finished");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_13_erestor_voting_finished");
            assert_eq!(parsed.op_name(), "p2_b3_13_erestor_voting_finished");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"controller\": \"$controller\", \"op\": \"p2_b3_14_galadriel_vote\", \"p2_b3_14_version\": 1}").expect("valid json p2_b3_14_galadriel_vote");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_14_galadriel_vote");
            assert_eq!(parsed.op_name(), "p2_b3_14_galadriel_vote");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_20_brimaz_end_step_proliferate\", \"p2_b3_20_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_20_brimaz_end_step_proliferate");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_20_brimaz_end_step_proliferate");
            assert_eq!(parsed.op_name(), "p2_b3_20_brimaz_end_step_proliferate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_20_brimaz_incubate\", \"p2_b3_20_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_20_brimaz_incubate");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_20_brimaz_incubate");
            assert_eq!(parsed.op_name(), "p2_b3_20_brimaz_incubate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"controller\": \"$controller\", \"op\": \"p2_b3_22_rashmi_and_ragavan_trigger\", \"p2_b3_22_version\": 1}").expect("valid json p2_b3_22_rashmi_and_ragavan_trigger");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_22_rashmi_and_ragavan_trigger");
            assert_eq!(parsed.op_name(), "p2_b3_22_rashmi_and_ragavan_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_38_ashling_the_pilgrim\", \"p2_b3_38_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_38_ashling_the_pilgrim");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_38_ashling_the_pilgrim");
            assert_eq!(parsed.op_name(), "p2_b3_38_ashling_the_pilgrim");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_41_journey_to_the_lost_city_upkeep\", \"p2_b3_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_41_journey_to_the_lost_city_upkeep");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_41_journey_to_the_lost_city_upkeep");
            assert_eq!(parsed.op_name(), "p2_b3_41_journey_to_the_lost_city_upkeep");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_42_change_of_plans\", \"p2_b3_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_42_change_of_plans");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_42_change_of_plans");
            assert_eq!(parsed.op_name(), "p2_b3_42_change_of_plans");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_45_denry_klin_etb_trigger\", \"p2_b3_45_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_45_denry_klin_etb_trigger");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_45_denry_klin_etb_trigger");
            assert_eq!(parsed.op_name(), "p2_b3_45_denry_klin_etb_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_51_viviens_stampede_delayed_draw\", \"p2_b3_51_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_51_viviens_stampede_delayed_draw");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_51_viviens_stampede_delayed_draw");
            assert_eq!(parsed.op_name(), "p2_b3_51_viviens_stampede_delayed_draw");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_51_viviens_stampede_grant\", \"p2_b3_51_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_51_viviens_stampede_grant");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_51_viviens_stampede_grant");
            assert_eq!(parsed.op_name(), "p2_b3_51_viviens_stampede_grant");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_52_zurzoth_devil_attack\", \"p2_b3_52_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_52_zurzoth_devil_attack");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_52_zurzoth_devil_attack");
            assert_eq!(parsed.op_name(), "p2_b3_52_zurzoth_devil_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_52_zurzoth_draw_devil\", \"p2_b3_52_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_52_zurzoth_draw_devil");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b3_52_zurzoth_draw_devil");
            assert_eq!(parsed.op_name(), "p2_b3_52_zurzoth_draw_devil");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_55_sudden_demise\", \"p2_b4_55_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_55_sudden_demise");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b4_55_sudden_demise");
            assert_eq!(parsed.op_name(), "p2_b4_55_sudden_demise");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_14_beast_mode\", \"p2_b5_14_version\": 1, \"player\": \"$controller\", \"threshold\": 1}").expect("valid json p2_b5_14_beast_mode");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_14_beast_mode");
            assert_eq!(parsed.op_name(), "p2_b5_14_beast_mode");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_14_beast_mode_keyword\", \"p2_b5_14_version\": 1, \"player\": \"$controller\", \"threshold\": 1}").expect("valid json p2_b5_14_beast_mode_keyword");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_14_beast_mode_keyword");
            assert_eq!(parsed.op_name(), "p2_b5_14_beast_mode_keyword");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_19_aunt_may_etb\", \"p2_b5_19_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_19_aunt_may_etb");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_19_aunt_may_etb");
            assert_eq!(parsed.op_name(), "p2_b5_19_aunt_may_etb");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_32_strategic_intervention\", \"p2_b5_32_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_32_strategic_intervention");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_32_strategic_intervention");
            assert_eq!(parsed.op_name(), "p2_b5_32_strategic_intervention");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_41_study_the_classics\", \"p2_b5_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_41_study_the_classics");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_41_study_the_classics");
            assert_eq!(parsed.op_name(), "p2_b5_41_study_the_classics");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"look_count\": 5, \"max_mana_value\": 3, \"op\": \"p2_b5_48_jet_rebel_leader\", \"p2_b5_48_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_48_jet_rebel_leader");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_48_jet_rebel_leader");
            assert_eq!(parsed.op_name(), "p2_b5_48_jet_rebel_leader");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_57_vengeful_villagers\", \"p2_b5_57_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_57_vengeful_villagers");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_57_vengeful_villagers");
            assert_eq!(parsed.op_name(), "p2_b5_57_vengeful_villagers");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_58_judgment_bolt\", \"p2_b5_58_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_58_judgment_bolt");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_58_judgment_bolt");
            assert_eq!(parsed.op_name(), "p2_b5_58_judgment_bolt");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_60_band_together\", \"p2_b5_60_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_60_band_together");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b5_60_band_together");
            assert_eq!(parsed.op_name(), "p2_b5_60_band_together");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_01_slimy_piper\", \"p2_b6_01_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_01_slimy_piper");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_01_slimy_piper");
            assert_eq!(parsed.op_name(), "p2_b6_01_slimy_piper");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_03_fire_prophecy\", \"p2_b6_03_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_03_fire_prophecy");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_03_fire_prophecy");
            assert_eq!(parsed.op_name(), "p2_b6_03_fire_prophecy");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_11_whirlwind_denial\", \"p2_b6_11_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_11_whirlwind_denial");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_11_whirlwind_denial");
            assert_eq!(parsed.op_name(), "p2_b6_11_whirlwind_denial");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_19_laughing_jasper_flint\", \"p2_b6_19_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_19_laughing_jasper_flint");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_19_laughing_jasper_flint");
            assert_eq!(parsed.op_name(), "p2_b6_19_laughing_jasper_flint");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_24_rooftop_bypass\", \"p2_b6_24_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_24_rooftop_bypass");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_24_rooftop_bypass");
            assert_eq!(parsed.op_name(), "p2_b6_24_rooftop_bypass");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_30_storm_the_seedcore\", \"p2_b6_30_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_30_storm_the_seedcore");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_30_storm_the_seedcore");
            assert_eq!(parsed.op_name(), "p2_b6_30_storm_the_seedcore");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_34_lay_down_arms\", \"p2_b6_34_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_34_lay_down_arms");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_34_lay_down_arms");
            assert_eq!(parsed.op_name(), "p2_b6_34_lay_down_arms");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_35_unseal_the_necropolis\", \"p2_b6_35_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_35_unseal_the_necropolis");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_35_unseal_the_necropolis");
            assert_eq!(parsed.op_name(), "p2_b6_35_unseal_the_necropolis");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"amount\": 2, \"op\": \"p2_b6_38_tiller_of_flesh\", \"p2_b6_38_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_38_tiller_of_flesh");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_38_tiller_of_flesh");
            assert_eq!(parsed.op_name(), "p2_b6_38_tiller_of_flesh");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_45_rampaging_growth\", \"p2_b6_45_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_45_rampaging_growth");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_45_rampaging_growth");
            assert_eq!(parsed.op_name(), "p2_b6_45_rampaging_growth");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_54_tawnoss_tinkering\", \"p2_b6_54_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_54_tawnoss_tinkering");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b6_54_tawnoss_tinkering");
            assert_eq!(parsed.op_name(), "p2_b6_54_tawnoss_tinkering");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_01_take_to_the_streets\", \"p2_b7_01_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_01_take_to_the_streets");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b7_01_take_to_the_streets");
            assert_eq!(parsed.op_name(), "p2_b7_01_take_to_the_streets");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_02_burn_the_accursed\", \"p2_b7_02_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_02_burn_the_accursed");
            let parsed = parse_w8_bulk_p2_09_spec(6, &node).expect("parse p2_b7_02_burn_the_accursed");
            assert_eq!(parsed.op_name(), "p2_b7_02_burn_the_accursed");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
    }

    #[test]
    fn classifies_all_ops_into_neutral_families() {
        let all_ops = [
            "p2_b1_13_paladin_danse_indestructible",
            "p2_b1_24_serene_sleuth_combat_investigate_ungoad",
            "p2_b2_04_immortal_obligation_reanimate",
            "p2_b2_04_kaust_combat_damage_draw",
            "p2_b2_04_kaust_turn_face_up",
            "p2_b2_07_whispering_snitch_first_surveil_drain",
            "p2_b2_22_tegan_brave_heart",
            "p2_b2_33_idris_imprint_etb",
            "p2_b2_34_ramirez_pirate_exile_cast",
            "p2_b3_01_the_rani_investigate",
            "p2_b3_01_the_rani_mark_token",
            "p2_b3_05_traverse_eternity_draw",
            "p2_b3_13_erestor_voting_finished",
            "p2_b3_14_galadriel_vote",
            "p2_b3_20_brimaz_end_step_proliferate",
            "p2_b3_20_brimaz_incubate",
            "p2_b3_22_rashmi_and_ragavan_trigger",
            "p2_b3_38_ashling_the_pilgrim",
            "p2_b3_41_journey_to_the_lost_city_upkeep",
            "p2_b3_42_change_of_plans",
            "p2_b3_45_denry_klin_etb_trigger",
            "p2_b3_51_viviens_stampede_delayed_draw",
            "p2_b3_51_viviens_stampede_grant",
            "p2_b3_52_zurzoth_devil_attack",
            "p2_b3_52_zurzoth_draw_devil",
            "p2_b4_55_sudden_demise",
            "p2_b5_14_beast_mode",
            "p2_b5_14_beast_mode_keyword",
            "p2_b5_19_aunt_may_etb",
            "p2_b5_32_strategic_intervention",
            "p2_b5_41_study_the_classics",
            "p2_b5_48_jet_rebel_leader",
            "p2_b5_57_vengeful_villagers",
            "p2_b5_58_judgment_bolt",
            "p2_b5_60_band_together",
            "p2_b6_01_slimy_piper",
            "p2_b6_03_fire_prophecy",
            "p2_b6_11_whirlwind_denial",
            "p2_b6_19_laughing_jasper_flint",
            "p2_b6_24_rooftop_bypass",
            "p2_b6_30_storm_the_seedcore",
            "p2_b6_34_lay_down_arms",
            "p2_b6_35_unseal_the_necropolis",
            "p2_b6_38_tiller_of_flesh",
            "p2_b6_45_rampaging_growth",
            "p2_b6_54_tawnoss_tinkering",
            "p2_b7_01_take_to_the_streets",
            "p2_b7_02_burn_the_accursed",
        ];
        assert_eq!(all_ops.len(), 48);
        for op in all_ops {
            assert!(classify_w8_bulk_p2_09_op(op).is_some(), "unclassified op: {op}");
        }
        assert!(classify_w8_bulk_p2_09_op("unknown_legacy_op").is_none());
    }

    #[test]
    fn roundtrips_sample_specs_via_serde_json() {
        {
            let node: Value = serde_json::from_str("{\"keyword\": \"Indestructible\", \"op\": \"p2_b1_13_paladin_danse_indestructible\", \"p2_b1_13_version\": 1}").expect("valid json");
            let parsed = parse_p2_b1_13_paladin_danse_indestructible_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b1_13_paladin_danse_indestructible_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_52_zurzoth_draw_devil\", \"p2_b3_52_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b3_52_zurzoth_draw_devil_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b3_52_zurzoth_draw_devil_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_02_burn_the_accursed\", \"p2_b7_02_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b7_02_burn_the_accursed_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b7_02_burn_the_accursed_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
    }
}
