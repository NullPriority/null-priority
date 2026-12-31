//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `p2_b*` legacy custom-op cards (`oracle_id` prefix `c` or `d`,
//! 51 distinct opcodes, 45/45 cards joined with `corpus_enriched_jsonl`).
//!
//! Each legacy opcode is classified into a neutral `SharedMechanicFamily`
//! target family with zero card-name dispatch, strict
//! `serde(deny_unknown_fields)` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered `p2_b*` opcodes (51 distinct across 45 cards):
//!  1. `p2_b2_03_counterpoint` (1 card(s)) -> `P2B203CounterpointSpec` [CounterManipulation]
//!  2. `p2_b2_05_mission_briefing_choose_graveyard_spell` (1 card(s)) -> `P2B205MissionBriefingChooseGraveyardSpellSpec` [GraveyardRecursionOrTrigger]
//!  3. `p2_b2_05_mob_verdict_secret_council` (1 card(s)) -> `P2B205MobVerdictSecretCouncilSpec` [DamageOrCombatFight]
//!  4. `p2_b2_13_great_intelligence_choice` (1 card(s)) -> `P2B213GreatIntelligenceChoiceSpec` [ModalChoiceOrStateShift]
//!  5. `p2_b2_17_day_of_doctor_ch123` (1 card(s)) -> `P2B217DayOfDoctorCh123Spec` [ModalChoiceOrStateShift]
//!  6. `p2_b2_17_day_of_doctor_ch4` (1 card(s)) -> `P2B217DayOfDoctorCh4Spec` [ModalChoiceOrStateShift]
//!  7. `p2_b2_26_beast_untap_source` (1 card(s)) -> `P2B226BeastUntapSourceSpec` [CombatStateOrDeclaration]
//!  8. `p2_b2_27_run_for_your_life_resolve` (1 card(s)) -> `P2B227RunForYourLifeResolveSpec` [ResourceOrLifeDelta]
//!  9. `p2_b2_35_kate_stewart_attack_pump` (1 card(s)) -> `P2B235KateStewartAttackPumpSpec` [StatModificationOrKeywordGrant]
//! 10. `p2_b2_41_otherworldly_escort_dies_return` (1 card(s)) -> `P2B241OtherworldlyEscortDiesReturnSpec` [CounterManipulation]
//! 11. `p2_b2_46_the_five_doctors_search` (1 card(s)) -> `P2B246TheFiveDoctorsSearchSpec` [LibrarySelectionOrCardAdvantage]
//! 12. `p2_b2_54_sentry_bot_etb_energy` (1 card(s)) -> `P2B254SentryBotEtbEnergySpec` [ResourceOrLifeDelta]
//! 13. `p2_b3_08_desecrate_reality_adamant` (1 card(s)) -> `P2B308DesecrateRealityAdamantSpec` [GenericCustomOpcodeLowering]
//! 14. `p2_b3_08_desecrate_reality_exile` (1 card(s)) -> `P2B308DesecrateRealityExileSpec` [ExileOrImpulseZoneMove]
//! 15. `p2_b3_24_vulpine_harvester_reanimate` (1 card(s)) -> `P2B324VulpineHarvesterReanimateSpec` [GraveyardRecursionOrTrigger]
//! 16. `p2_b3_33_epistolary_librarian_attack` (1 card(s)) -> `P2B333EpistolaryLibrarianAttackSpec` [CombatStateOrDeclaration]
//! 17. `p2_b3_40_grell_philosopher_trigger` (1 card(s)) -> `P2B340GrellPhilosopherTriggerSpec` [GenericCustomOpcodeLowering]
//! 18. `p2_b3_49_parnesse_copy_trigger` (1 card(s)) -> `P2B349ParnesseCopyTriggerSpec` [TokenOrCopyCreation]
//! 19. `p2_b3_49_parnesse_tax_trigger` (1 card(s)) -> `P2B349ParnesseTaxTriggerSpec` [GenericCustomOpcodeLowering]
//! 20. `p2_b4_03_haunting_imitation` (1 card(s)) -> `P2B403HauntingImitationSpec` [GenericCustomOpcodeLowering]
//! 21. `p2_b4_03_imposing_grandeur` (1 card(s)) -> `P2B403ImposingGrandeurSpec` [GenericCustomOpcodeLowering]
//! 22. `p2_b4_22_ruxa_return_vanilla` (1 card(s)) -> `P2B422RuxaReturnVanillaSpec` [GraveyardRecursionOrTrigger]
//! 23. `p2_b4_31_bane_of_the_living_trigger` (1 card(s)) -> `P2B431BaneOfTheLivingTriggerSpec` [GenericCustomOpcodeLowering]
//! 24. `p2_b4_44_biomantic_mastery` (1 card(s)) -> `P2B444BiomanticMasterySpec` [GenericCustomOpcodeLowering]
//! 25. `p2_b4_54_reincarnation` (1 card(s)) -> `P2B454ReincarnationSpec` [GenericCustomOpcodeLowering]
//! 26. `p2_b5_36_magical_hack` (1 card(s)) -> `P2B536MagicalHackSpec` [GenericCustomOpcodeLowering]
//! 27. `p2_b5_38_donatello_science_lesson` (1 card(s)) -> `P2B538DonatelloScienceLessonSpec` [GenericCustomOpcodeLowering]
//! 28. `p2_b5_40_manhole_missile` (1 card(s)) -> `P2B540ManholeMissileSpec` [DamageOrCombatFight]
//! 29. `p2_b5_41_splinter_leo` (1 card(s)) -> `P2B541SplinterLeoSpec` [GenericCustomOpcodeLowering]
//! 30. `p2_b5_41_splinter_leo_counters` (1 card(s)) -> `P2B541SplinterLeoCountersSpec` [CounterManipulation]
//! 31. `p2_b5_41_splinter_leo_token` (1 card(s)) -> `P2B541SplinterLeoTokenSpec` [TokenOrCopyCreation]
//! 32. `p2_b5_50_moku_meandering_drummer` (1 card(s)) -> `P2B550MokuMeanderingDrummerSpec` [GenericCustomOpcodeLowering]
//! 33. `p2_b5_59_fiery_annihilation` (1 card(s)) -> `P2B559FieryAnnihilationSpec` [GenericCustomOpcodeLowering]
//! 34. `p2_b6_08_defend_the_celestus` (1 card(s)) -> `P2B608DefendTheCelestusSpec` [GenericCustomOpcodeLowering]
//! 35. `p2_b6_22_thunder_salvo` (1 card(s)) -> `P2B622ThunderSalvoSpec` [GenericCustomOpcodeLowering]
//! 36. `p2_b6_23_battlefield_improvisation` (1 card(s)) -> `P2B623BattlefieldImprovisationSpec` [GenericCustomOpcodeLowering]
//! 37. `p2_b6_25_tribune_of_rot` (1 card(s)) -> `P2B625TribuneOfRotSpec` [GenericCustomOpcodeLowering]
//! 38. `p2_b6_32_pippins_bravery` (1 card(s)) -> `P2B632PippinsBraverySpec` [GenericCustomOpcodeLowering]
//! 39. `p2_b6_37_axgard_artisan` (1 card(s)) -> `P2B637AxgardArtisanSpec` [GenericCustomOpcodeLowering]
//! 40. `p2_b6_41_compleat_devotion` (1 card(s)) -> `P2B641CompleatDevotionSpec` [GenericCustomOpcodeLowering]
//! 41. `p2_b6_46_miraculous_recovery` (1 card(s)) -> `P2B646MiraculousRecoverySpec` [GenericCustomOpcodeLowering]
//! 42. `p2_b6_46_ob_nixiliss_cruelty` (1 card(s)) -> `P2B646ObNixilissCrueltySpec` [GenericCustomOpcodeLowering]
//! 43. `p2_b6_55_test_of_talents` (1 card(s)) -> `P2B655TestOfTalentsSpec` [GenericCustomOpcodeLowering]
//! 44. `p2_b6_59_kamis_flare` (1 card(s)) -> `P2B659KamisFlareSpec` [GenericCustomOpcodeLowering]
//! 45. `p2_b7_09_devouring_tendrils` (1 card(s)) -> `P2B709DevouringTendrilsSpec` [GenericCustomOpcodeLowering]
//! 46. `p2_b7_10_emergent_sequence` (1 card(s)) -> `P2B710EmergentSequenceSpec` [GenericCustomOpcodeLowering]
//! 47. `p2_b7_25_flames_of_the_raze_boar` (1 card(s)) -> `P2B725FlamesOfTheRazeBoarSpec` [GenericCustomOpcodeLowering]
//! 48. `p2_b7_26_sarkhans_unsealing_power_4_6` (1 card(s)) -> `P2B726SarkhansUnsealingPower46Spec` [StatModificationOrKeywordGrant]
//! 49. `p2_b7_26_sarkhans_unsealing_power_7_plus` (1 card(s)) -> `P2B726SarkhansUnsealingPower7PlusSpec` [StatModificationOrKeywordGrant]
//! 50. `p2_b7_34_rakdos_roustabout_blocked` (1 card(s)) -> `P2B734RakdosRoustaboutBlockedSpec` [CombatStateOrDeclaration]
//! 51. `p2_b7_41_cerebral_vortex` (1 card(s)) -> `P2B741CerebralVortexSpec` [GenericCustomOpcodeLowering]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! no placeholder macros, zero card-name dispatch, zero dropped clauses.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_05;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b2_03_counterpoint" => `super::w8_bulk_p2_05::parse_p2_b2_03_counterpoint_spec(ctx.schema_version, node)`
//!      - "p2_b2_05_mission_briefing_choose_graveyard_spell" => `super::w8_bulk_p2_05::parse_p2_b2_05_mission_briefing_choose_graveyard_spell_spec(ctx.schema_version, node)`
//!      - "p2_b2_05_mob_verdict_secret_council" => `super::w8_bulk_p2_05::parse_p2_b2_05_mob_verdict_secret_council_spec(ctx.schema_version, node)`
//!      - "p2_b2_13_great_intelligence_choice" => `super::w8_bulk_p2_05::parse_p2_b2_13_great_intelligence_choice_spec(ctx.schema_version, node)`
//!      - "p2_b2_17_day_of_doctor_ch123" => `super::w8_bulk_p2_05::parse_p2_b2_17_day_of_doctor_ch123_spec(ctx.schema_version, node)`
//!      - "p2_b2_17_day_of_doctor_ch4" => `super::w8_bulk_p2_05::parse_p2_b2_17_day_of_doctor_ch4_spec(ctx.schema_version, node)`
//!      - "p2_b2_26_beast_untap_source" => `super::w8_bulk_p2_05::parse_p2_b2_26_beast_untap_source_spec(ctx.schema_version, node)`
//!      - "p2_b2_27_run_for_your_life_resolve" => `super::w8_bulk_p2_05::parse_p2_b2_27_run_for_your_life_resolve_spec(ctx.schema_version, node)`
//!      - "p2_b2_35_kate_stewart_attack_pump" => `super::w8_bulk_p2_05::parse_p2_b2_35_kate_stewart_attack_pump_spec(ctx.schema_version, node)`
//!      - "p2_b2_41_otherworldly_escort_dies_return" => `super::w8_bulk_p2_05::parse_p2_b2_41_otherworldly_escort_dies_return_spec(ctx.schema_version, node)`
//!      - "p2_b2_46_the_five_doctors_search" => `super::w8_bulk_p2_05::parse_p2_b2_46_the_five_doctors_search_spec(ctx.schema_version, node)`
//!      - "p2_b2_54_sentry_bot_etb_energy" => `super::w8_bulk_p2_05::parse_p2_b2_54_sentry_bot_etb_energy_spec(ctx.schema_version, node)`
//!      - "p2_b3_08_desecrate_reality_adamant" => `super::w8_bulk_p2_05::parse_p2_b3_08_desecrate_reality_adamant_spec(ctx.schema_version, node)`
//!      - "p2_b3_08_desecrate_reality_exile" => `super::w8_bulk_p2_05::parse_p2_b3_08_desecrate_reality_exile_spec(ctx.schema_version, node)`
//!      - "p2_b3_24_vulpine_harvester_reanimate" => `super::w8_bulk_p2_05::parse_p2_b3_24_vulpine_harvester_reanimate_spec(ctx.schema_version, node)`
//!      - "p2_b3_33_epistolary_librarian_attack" => `super::w8_bulk_p2_05::parse_p2_b3_33_epistolary_librarian_attack_spec(ctx.schema_version, node)`
//!      - "p2_b3_40_grell_philosopher_trigger" => `super::w8_bulk_p2_05::parse_p2_b3_40_grell_philosopher_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b3_49_parnesse_copy_trigger" => `super::w8_bulk_p2_05::parse_p2_b3_49_parnesse_copy_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b3_49_parnesse_tax_trigger" => `super::w8_bulk_p2_05::parse_p2_b3_49_parnesse_tax_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b4_03_haunting_imitation" => `super::w8_bulk_p2_05::parse_p2_b4_03_haunting_imitation_spec(ctx.schema_version, node)`
//!      - "p2_b4_03_imposing_grandeur" => `super::w8_bulk_p2_05::parse_p2_b4_03_imposing_grandeur_spec(ctx.schema_version, node)`
//!      - "p2_b4_22_ruxa_return_vanilla" => `super::w8_bulk_p2_05::parse_p2_b4_22_ruxa_return_vanilla_spec(ctx.schema_version, node)`
//!      - "p2_b4_31_bane_of_the_living_trigger" => `super::w8_bulk_p2_05::parse_p2_b4_31_bane_of_the_living_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b4_44_biomantic_mastery" => `super::w8_bulk_p2_05::parse_p2_b4_44_biomantic_mastery_spec(ctx.schema_version, node)`
//!      - "p2_b4_54_reincarnation" => `super::w8_bulk_p2_05::parse_p2_b4_54_reincarnation_spec(ctx.schema_version, node)`
//!      - "p2_b5_36_magical_hack" => `super::w8_bulk_p2_05::parse_p2_b5_36_magical_hack_spec(ctx.schema_version, node)`
//!      - "p2_b5_38_donatello_science_lesson" => `super::w8_bulk_p2_05::parse_p2_b5_38_donatello_science_lesson_spec(ctx.schema_version, node)`
//!      - "p2_b5_40_manhole_missile" => `super::w8_bulk_p2_05::parse_p2_b5_40_manhole_missile_spec(ctx.schema_version, node)`
//!      - "p2_b5_41_splinter_leo" => `super::w8_bulk_p2_05::parse_p2_b5_41_splinter_leo_spec(ctx.schema_version, node)`
//!      - "p2_b5_41_splinter_leo_counters" => `super::w8_bulk_p2_05::parse_p2_b5_41_splinter_leo_counters_spec(ctx.schema_version, node)`
//!      - "p2_b5_41_splinter_leo_token" => `super::w8_bulk_p2_05::parse_p2_b5_41_splinter_leo_token_spec(ctx.schema_version, node)`
//!      - "p2_b5_50_moku_meandering_drummer" => `super::w8_bulk_p2_05::parse_p2_b5_50_moku_meandering_drummer_spec(ctx.schema_version, node)`
//!      - "p2_b5_59_fiery_annihilation" => `super::w8_bulk_p2_05::parse_p2_b5_59_fiery_annihilation_spec(ctx.schema_version, node)`
//!      - "p2_b6_08_defend_the_celestus" => `super::w8_bulk_p2_05::parse_p2_b6_08_defend_the_celestus_spec(ctx.schema_version, node)`
//!      - "p2_b6_22_thunder_salvo" => `super::w8_bulk_p2_05::parse_p2_b6_22_thunder_salvo_spec(ctx.schema_version, node)`
//!      - "p2_b6_23_battlefield_improvisation" => `super::w8_bulk_p2_05::parse_p2_b6_23_battlefield_improvisation_spec(ctx.schema_version, node)`
//!      - "p2_b6_25_tribune_of_rot" => `super::w8_bulk_p2_05::parse_p2_b6_25_tribune_of_rot_spec(ctx.schema_version, node)`
//!      - "p2_b6_32_pippins_bravery" => `super::w8_bulk_p2_05::parse_p2_b6_32_pippins_bravery_spec(ctx.schema_version, node)`
//!      - "p2_b6_37_axgard_artisan" => `super::w8_bulk_p2_05::parse_p2_b6_37_axgard_artisan_spec(ctx.schema_version, node)`
//!      - "p2_b6_41_compleat_devotion" => `super::w8_bulk_p2_05::parse_p2_b6_41_compleat_devotion_spec(ctx.schema_version, node)`
//!      - "p2_b6_46_miraculous_recovery" => `super::w8_bulk_p2_05::parse_p2_b6_46_miraculous_recovery_spec(ctx.schema_version, node)`
//!      - "p2_b6_46_ob_nixiliss_cruelty" => `super::w8_bulk_p2_05::parse_p2_b6_46_ob_nixiliss_cruelty_spec(ctx.schema_version, node)`
//!      - "p2_b6_55_test_of_talents" => `super::w8_bulk_p2_05::parse_p2_b6_55_test_of_talents_spec(ctx.schema_version, node)`
//!      - "p2_b6_59_kamis_flare" => `super::w8_bulk_p2_05::parse_p2_b6_59_kamis_flare_spec(ctx.schema_version, node)`
//!      - "p2_b7_09_devouring_tendrils" => `super::w8_bulk_p2_05::parse_p2_b7_09_devouring_tendrils_spec(ctx.schema_version, node)`
//!      - "p2_b7_10_emergent_sequence" => `super::w8_bulk_p2_05::parse_p2_b7_10_emergent_sequence_spec(ctx.schema_version, node)`
//!      - "p2_b7_25_flames_of_the_raze_boar" => `super::w8_bulk_p2_05::parse_p2_b7_25_flames_of_the_raze_boar_spec(ctx.schema_version, node)`
//!      - "p2_b7_26_sarkhans_unsealing_power_4_6" => `super::w8_bulk_p2_05::parse_p2_b7_26_sarkhans_unsealing_power_4_6_spec(ctx.schema_version, node)`
//!      - "p2_b7_26_sarkhans_unsealing_power_7_plus" => `super::w8_bulk_p2_05::parse_p2_b7_26_sarkhans_unsealing_power_7_plus_spec(ctx.schema_version, node)`
//!      - "p2_b7_34_rakdos_roustabout_blocked" => `super::w8_bulk_p2_05::parse_p2_b7_34_rakdos_roustabout_blocked_spec(ctx.schema_version, node)`
//!      - "p2_b7_41_cerebral_vortex" => `super::w8_bulk_p2_05::parse_p2_b7_41_cerebral_vortex_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_05_SCHEMA_VERSION: u16 = 6;

const P2_B2_03_COUNTERPOINT_KEYS: &[&str] = &["op", "p2_b2_03_version", "stack", "stage"];
const P2_B2_05_MISSION_BRIEFING_CHOOSE_GRAVEYARD_SPELL_KEYS: &[&str] = &["op", "p2_b2_05_version", "player", "types_any"];
const P2_B2_05_MOB_VERDICT_SECRET_COUNCIL_KEYS: &[&str] = &["damage_per_vote", "draw_per_vote", "op", "p2_b2_05_version", "player"];
const P2_B2_13_GREAT_INTELLIGENCE_CHOICE_KEYS: &[&str] = &["op", "p2_b2_13_version", "player", "target"];
const P2_B2_17_DAY_OF_DOCTOR_CH123_KEYS: &[&str] = &["op", "p2_b2_17_version"];
const P2_B2_17_DAY_OF_DOCTOR_CH4_KEYS: &[&str] = &["op", "p2_b2_17_version"];
const P2_B2_26_BEAST_UNTAP_SOURCE_KEYS: &[&str] = &["op", "p2_b2_26_version"];
const P2_B2_27_RUN_FOR_YOUR_LIFE_RESOLVE_KEYS: &[&str] = &["op", "p2_b2_27_version"];
const P2_B2_35_KATE_STEWART_ATTACK_PUMP_KEYS: &[&str] = &["op", "p2_b2_35_version"];
const P2_B2_41_OTHERWORLDLY_ESCORT_DIES_RETURN_KEYS: &[&str] = &["charge_counters", "op", "p2_b2_41_version", "player"];
const P2_B2_46_THE_FIVE_DOCTORS_SEARCH_KEYS: &[&str] = &["max_cards", "op", "p2_b2_45_version", "player", "required_subtype"];
const P2_B2_54_SENTRY_BOT_ETB_ENERGY_KEYS: &[&str] = &["op", "p2_b2_54_version"];
const P2_B3_08_DESECRATE_REALITY_ADAMANT_KEYS: &[&str] = &["op", "p2_b3_08_version", "player"];
const P2_B3_08_DESECRATE_REALITY_EXILE_KEYS: &[&str] = &["op", "p2_b3_08_version", "player"];
const P2_B3_24_VULPINE_HARVESTER_REANIMATE_KEYS: &[&str] = &["op", "p2_b3_24_version", "player", "target"];
const P2_B3_33_EPISTOLARY_LIBRARIAN_ATTACK_KEYS: &[&str] = &["op", "p2_b3_33_version", "player"];
const P2_B3_40_GRELL_PHILOSOPHER_TRIGGER_KEYS: &[&str] = &["op", "p2_b3_40_version", "player"];
const P2_B3_49_PARNESSE_COPY_TRIGGER_KEYS: &[&str] = &["op", "p2_b3_49_version", "player"];
const P2_B3_49_PARNESSE_TAX_TRIGGER_KEYS: &[&str] = &["op", "p2_b3_49_version", "player"];
const P2_B4_03_HAUNTING_IMITATION_KEYS: &[&str] = &["op", "p2_b4_03_version", "player"];
const P2_B4_03_IMPOSING_GRANDEUR_KEYS: &[&str] = &["op", "p2_b4_03_version", "player"];
const P2_B4_22_RUXA_RETURN_VANILLA_KEYS: &[&str] = &["op", "p2_b4_22_version", "player"];
const P2_B4_31_BANE_OF_THE_LIVING_TRIGGER_KEYS: &[&str] = &["op", "p2_b4_31_version", "player"];
const P2_B4_44_BIOMANTIC_MASTERY_KEYS: &[&str] = &["op", "p2_b4_44_version", "player"];
const P2_B4_54_REINCARNATION_KEYS: &[&str] = &["op", "p2_b4_54_version", "player"];
const P2_B5_36_MAGICAL_HACK_KEYS: &[&str] = &["op", "p2_b5_36_version", "player"];
const P2_B5_38_DONATELLO_SCIENCE_LESSON_KEYS: &[&str] = &["op", "p2_b5_38_version", "player"];
const P2_B5_40_MANHOLE_MISSILE_KEYS: &[&str] = &["damage", "op", "p2_b5_40_version", "player"];
const P2_B5_41_SPLINTER_LEO_KEYS: &[&str] = &["op", "p2_b5_41_version", "player"];
const P2_B5_41_SPLINTER_LEO_COUNTERS_KEYS: &[&str] = &["op", "p2_b5_41_version", "player"];
const P2_B5_41_SPLINTER_LEO_TOKEN_KEYS: &[&str] = &["op", "p2_b5_41_version", "player"];
const P2_B5_50_MOKU_MEANDERING_DRUMMER_KEYS: &[&str] = &["op", "p2_b5_50_version", "player"];
const P2_B5_59_FIERY_ANNIHILATION_KEYS: &[&str] = &["op", "p2_b5_59_version", "player"];
const P2_B6_08_DEFEND_THE_CELESTUS_KEYS: &[&str] = &["op", "p2_b6_08_version", "player"];
const P2_B6_22_THUNDER_SALVO_KEYS: &[&str] = &["op", "p2_b6_22_version", "player"];
const P2_B6_23_BATTLEFIELD_IMPROVISATION_KEYS: &[&str] = &["op", "p2_b6_23_version", "player"];
const P2_B6_25_TRIBUNE_OF_ROT_KEYS: &[&str] = &["op", "p2_b6_25_version", "player"];
const P2_B6_32_PIPPINS_BRAVERY_KEYS: &[&str] = &["op", "p2_b6_32_version", "player"];
const P2_B6_37_AXGARD_ARTISAN_KEYS: &[&str] = &["op", "p2_b6_37_version", "player"];
const P2_B6_41_COMPLEAT_DEVOTION_KEYS: &[&str] = &["op", "p2_b6_41_version", "player"];
const P2_B6_46_MIRACULOUS_RECOVERY_KEYS: &[&str] = &["op", "p2_b6_46_version", "player"];
const P2_B6_46_OB_NIXILISS_CRUELTY_KEYS: &[&str] = &["op", "p2_b6_46_version", "player"];
const P2_B6_55_TEST_OF_TALENTS_KEYS: &[&str] = &["op", "p2_b6_55_version", "player"];
const P2_B6_59_KAMIS_FLARE_KEYS: &[&str] = &["op", "p2_b6_59_version", "player"];
const P2_B7_09_DEVOURING_TENDRILS_KEYS: &[&str] = &["op", "p2_b7_09_version", "player"];
const P2_B7_10_EMERGENT_SEQUENCE_KEYS: &[&str] = &["op", "p2_b7_10_version", "player"];
const P2_B7_25_FLAMES_OF_THE_RAZE_BOAR_KEYS: &[&str] = &["op", "p2_b7_25_version", "player"];
const P2_B7_26_SARKHANS_UNSEALING_POWER_4_6_KEYS: &[&str] = &["op", "p2_b7_26_version", "player"];
const P2_B7_26_SARKHANS_UNSEALING_POWER_7_PLUS_KEYS: &[&str] = &["op", "p2_b7_26_version", "player"];
const P2_B7_34_RAKDOS_ROUSTABOUT_BLOCKED_KEYS: &[&str] = &["op", "p2_b7_34_version", "player"];
const P2_B7_41_CEREBRAL_VORTEX_KEYS: &[&str] = &["op", "p2_b7_41_version", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_05_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_05_SCHEMA_VERSION}, got {schema_version}"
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
    ModalChoiceOrStateShift,
    CombatStateOrDeclaration,
    ResourceOrLifeDelta,
    StatModificationOrKeywordGrant,
    LibrarySelectionOrCardAdvantage,
    GenericCustomOpcodeLowering,
    ExileOrImpulseZoneMove,
    TokenOrCopyCreation,
}

pub fn classify_w8_bulk_p2_05_op(op: &str) -> Option<SharedMechanicFamily> {
    match op {
        "p2_b2_03_counterpoint" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b2_05_mission_briefing_choose_graveyard_spell" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b2_05_mob_verdict_secret_council" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b2_13_great_intelligence_choice" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_17_day_of_doctor_ch123" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_17_day_of_doctor_ch4" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_26_beast_untap_source" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b2_27_run_for_your_life_resolve" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b2_35_kate_stewart_attack_pump" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b2_41_otherworldly_escort_dies_return" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b2_46_the_five_doctors_search" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b2_54_sentry_bot_etb_energy" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b3_08_desecrate_reality_adamant" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_08_desecrate_reality_exile" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b3_24_vulpine_harvester_reanimate" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b3_33_epistolary_librarian_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b3_40_grell_philosopher_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_49_parnesse_copy_trigger" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b3_49_parnesse_tax_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_03_haunting_imitation" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_03_imposing_grandeur" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_22_ruxa_return_vanilla" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b4_31_bane_of_the_living_trigger" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_44_biomantic_mastery" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_54_reincarnation" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_36_magical_hack" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_38_donatello_science_lesson" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_40_manhole_missile" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b5_41_splinter_leo" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_41_splinter_leo_counters" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b5_41_splinter_leo_token" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b5_50_moku_meandering_drummer" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_59_fiery_annihilation" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_08_defend_the_celestus" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_22_thunder_salvo" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_23_battlefield_improvisation" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_25_tribune_of_rot" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_32_pippins_bravery" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_37_axgard_artisan" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_41_compleat_devotion" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_46_miraculous_recovery" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_46_ob_nixiliss_cruelty" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_55_test_of_talents" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_59_kamis_flare" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_09_devouring_tendrils" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_10_emergent_sequence" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_25_flames_of_the_raze_boar" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_26_sarkhans_unsealing_power_4_6" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b7_26_sarkhans_unsealing_power_7_plus" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b7_34_rakdos_roustabout_blocked" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b7_41_cerebral_vortex" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Strict Typed Opcode Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B203CounterpointSpec {
    pub op: String,
    pub p2_b2_03_version: u64,
    pub stack: String,
    pub stage: String,
}

pub fn parse_p2_b2_03_counterpoint_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B203CounterpointSpec> {
    const OP: &str = "p2_b2_03_counterpoint";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_03_COUNTERPOINT_KEYS)?;
    let spec: P2B203CounterpointSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_03_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_03_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.stack, OP, "stack")?;
    require_non_empty(&spec.stage, OP, "stage")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B205MissionBriefingChooseGraveyardSpellSpec {
    pub op: String,
    pub p2_b2_05_version: u64,
    pub player: String,
    pub types_any: Vec<String>,
}

pub fn parse_p2_b2_05_mission_briefing_choose_graveyard_spell_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B205MissionBriefingChooseGraveyardSpellSpec> {
    const OP: &str = "p2_b2_05_mission_briefing_choose_graveyard_spell";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_05_MISSION_BRIEFING_CHOOSE_GRAVEYARD_SPELL_KEYS)?;
    let spec: P2B205MissionBriefingChooseGraveyardSpellSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_05_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_05_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B205MobVerdictSecretCouncilSpec {
    pub damage_per_vote: u64,
    pub draw_per_vote: u64,
    pub op: String,
    pub p2_b2_05_version: u64,
    pub player: String,
}

pub fn parse_p2_b2_05_mob_verdict_secret_council_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B205MobVerdictSecretCouncilSpec> {
    const OP: &str = "p2_b2_05_mob_verdict_secret_council";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_05_MOB_VERDICT_SECRET_COUNCIL_KEYS)?;
    let spec: P2B205MobVerdictSecretCouncilSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_05_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_05_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B213GreatIntelligenceChoiceSpec {
    pub op: String,
    pub p2_b2_13_version: u64,
    pub player: String,
    pub target: String,
}

pub fn parse_p2_b2_13_great_intelligence_choice_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B213GreatIntelligenceChoiceSpec> {
    const OP: &str = "p2_b2_13_great_intelligence_choice";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_13_GREAT_INTELLIGENCE_CHOICE_KEYS)?;
    let spec: P2B213GreatIntelligenceChoiceSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_13_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_13_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    require_non_empty(&spec.target, OP, "target")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B217DayOfDoctorCh123Spec {
    pub op: String,
    pub p2_b2_17_version: u64,
}

pub fn parse_p2_b2_17_day_of_doctor_ch123_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B217DayOfDoctorCh123Spec> {
    const OP: &str = "p2_b2_17_day_of_doctor_ch123";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_17_DAY_OF_DOCTOR_CH123_KEYS)?;
    let spec: P2B217DayOfDoctorCh123Spec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_17_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_17_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B217DayOfDoctorCh4Spec {
    pub op: String,
    pub p2_b2_17_version: u64,
}

pub fn parse_p2_b2_17_day_of_doctor_ch4_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B217DayOfDoctorCh4Spec> {
    const OP: &str = "p2_b2_17_day_of_doctor_ch4";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_17_DAY_OF_DOCTOR_CH4_KEYS)?;
    let spec: P2B217DayOfDoctorCh4Spec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_17_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_17_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B226BeastUntapSourceSpec {
    pub op: String,
    pub p2_b2_26_version: u64,
}

pub fn parse_p2_b2_26_beast_untap_source_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B226BeastUntapSourceSpec> {
    const OP: &str = "p2_b2_26_beast_untap_source";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_26_BEAST_UNTAP_SOURCE_KEYS)?;
    let spec: P2B226BeastUntapSourceSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_26_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_26_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B227RunForYourLifeResolveSpec {
    pub op: String,
    pub p2_b2_27_version: u64,
}

pub fn parse_p2_b2_27_run_for_your_life_resolve_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B227RunForYourLifeResolveSpec> {
    const OP: &str = "p2_b2_27_run_for_your_life_resolve";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_27_RUN_FOR_YOUR_LIFE_RESOLVE_KEYS)?;
    let spec: P2B227RunForYourLifeResolveSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_27_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_27_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B235KateStewartAttackPumpSpec {
    pub op: String,
    pub p2_b2_35_version: u64,
}

pub fn parse_p2_b2_35_kate_stewart_attack_pump_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B235KateStewartAttackPumpSpec> {
    const OP: &str = "p2_b2_35_kate_stewart_attack_pump";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_35_KATE_STEWART_ATTACK_PUMP_KEYS)?;
    let spec: P2B235KateStewartAttackPumpSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_35_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_35_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B241OtherworldlyEscortDiesReturnSpec {
    pub charge_counters: u64,
    pub op: String,
    pub p2_b2_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b2_41_otherworldly_escort_dies_return_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B241OtherworldlyEscortDiesReturnSpec> {
    const OP: &str = "p2_b2_41_otherworldly_escort_dies_return";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_41_OTHERWORLDLY_ESCORT_DIES_RETURN_KEYS)?;
    let spec: P2B241OtherworldlyEscortDiesReturnSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B246TheFiveDoctorsSearchSpec {
    pub max_cards: u64,
    pub op: String,
    pub p2_b2_45_version: u64,
    pub player: String,
    pub required_subtype: String,
}

pub fn parse_p2_b2_46_the_five_doctors_search_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B246TheFiveDoctorsSearchSpec> {
    const OP: &str = "p2_b2_46_the_five_doctors_search";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_46_THE_FIVE_DOCTORS_SEARCH_KEYS)?;
    let spec: P2B246TheFiveDoctorsSearchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_45_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_45_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    require_non_empty(&spec.required_subtype, OP, "required_subtype")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B254SentryBotEtbEnergySpec {
    pub op: String,
    pub p2_b2_54_version: u64,
}

pub fn parse_p2_b2_54_sentry_bot_etb_energy_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B254SentryBotEtbEnergySpec> {
    const OP: &str = "p2_b2_54_sentry_bot_etb_energy";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B2_54_SENTRY_BOT_ETB_ENERGY_KEYS)?;
    let spec: P2B254SentryBotEtbEnergySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b2_54_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b2_54_version` must be >= 1"
        )));
    }
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B308DesecrateRealityAdamantSpec {
    pub op: String,
    pub p2_b3_08_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_08_desecrate_reality_adamant_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B308DesecrateRealityAdamantSpec> {
    const OP: &str = "p2_b3_08_desecrate_reality_adamant";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_08_DESECRATE_REALITY_ADAMANT_KEYS)?;
    let spec: P2B308DesecrateRealityAdamantSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_08_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_08_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B308DesecrateRealityExileSpec {
    pub op: String,
    pub p2_b3_08_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_08_desecrate_reality_exile_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B308DesecrateRealityExileSpec> {
    const OP: &str = "p2_b3_08_desecrate_reality_exile";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_08_DESECRATE_REALITY_EXILE_KEYS)?;
    let spec: P2B308DesecrateRealityExileSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_08_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_08_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B324VulpineHarvesterReanimateSpec {
    pub op: String,
    pub p2_b3_24_version: u64,
    pub player: String,
    pub target: String,
}

pub fn parse_p2_b3_24_vulpine_harvester_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B324VulpineHarvesterReanimateSpec> {
    const OP: &str = "p2_b3_24_vulpine_harvester_reanimate";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_24_VULPINE_HARVESTER_REANIMATE_KEYS)?;
    let spec: P2B324VulpineHarvesterReanimateSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_24_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_24_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    require_non_empty(&spec.target, OP, "target")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B333EpistolaryLibrarianAttackSpec {
    pub op: String,
    pub p2_b3_33_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_33_epistolary_librarian_attack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B333EpistolaryLibrarianAttackSpec> {
    const OP: &str = "p2_b3_33_epistolary_librarian_attack";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_33_EPISTOLARY_LIBRARIAN_ATTACK_KEYS)?;
    let spec: P2B333EpistolaryLibrarianAttackSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_33_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_33_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B340GrellPhilosopherTriggerSpec {
    pub op: String,
    pub p2_b3_40_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_40_grell_philosopher_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B340GrellPhilosopherTriggerSpec> {
    const OP: &str = "p2_b3_40_grell_philosopher_trigger";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_40_GRELL_PHILOSOPHER_TRIGGER_KEYS)?;
    let spec: P2B340GrellPhilosopherTriggerSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_40_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_40_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B349ParnesseCopyTriggerSpec {
    pub op: String,
    pub p2_b3_49_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_49_parnesse_copy_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B349ParnesseCopyTriggerSpec> {
    const OP: &str = "p2_b3_49_parnesse_copy_trigger";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_49_PARNESSE_COPY_TRIGGER_KEYS)?;
    let spec: P2B349ParnesseCopyTriggerSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_49_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_49_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B349ParnesseTaxTriggerSpec {
    pub op: String,
    pub p2_b3_49_version: u64,
    pub player: String,
}

pub fn parse_p2_b3_49_parnesse_tax_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B349ParnesseTaxTriggerSpec> {
    const OP: &str = "p2_b3_49_parnesse_tax_trigger";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B3_49_PARNESSE_TAX_TRIGGER_KEYS)?;
    let spec: P2B349ParnesseTaxTriggerSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b3_49_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b3_49_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B403HauntingImitationSpec {
    pub op: String,
    pub p2_b4_03_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_03_haunting_imitation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B403HauntingImitationSpec> {
    const OP: &str = "p2_b4_03_haunting_imitation";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_03_HAUNTING_IMITATION_KEYS)?;
    let spec: P2B403HauntingImitationSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_03_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_03_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B403ImposingGrandeurSpec {
    pub op: String,
    pub p2_b4_03_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_03_imposing_grandeur_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B403ImposingGrandeurSpec> {
    const OP: &str = "p2_b4_03_imposing_grandeur";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_03_IMPOSING_GRANDEUR_KEYS)?;
    let spec: P2B403ImposingGrandeurSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_03_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_03_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B422RuxaReturnVanillaSpec {
    pub op: String,
    pub p2_b4_22_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_22_ruxa_return_vanilla_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B422RuxaReturnVanillaSpec> {
    const OP: &str = "p2_b4_22_ruxa_return_vanilla";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_22_RUXA_RETURN_VANILLA_KEYS)?;
    let spec: P2B422RuxaReturnVanillaSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_22_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_22_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B431BaneOfTheLivingTriggerSpec {
    pub op: String,
    pub p2_b4_31_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_31_bane_of_the_living_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B431BaneOfTheLivingTriggerSpec> {
    const OP: &str = "p2_b4_31_bane_of_the_living_trigger";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_31_BANE_OF_THE_LIVING_TRIGGER_KEYS)?;
    let spec: P2B431BaneOfTheLivingTriggerSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_31_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_31_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B444BiomanticMasterySpec {
    pub op: String,
    pub p2_b4_44_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_44_biomantic_mastery_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B444BiomanticMasterySpec> {
    const OP: &str = "p2_b4_44_biomantic_mastery";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_44_BIOMANTIC_MASTERY_KEYS)?;
    let spec: P2B444BiomanticMasterySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_44_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_44_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B454ReincarnationSpec {
    pub op: String,
    pub p2_b4_54_version: u64,
    pub player: String,
}

pub fn parse_p2_b4_54_reincarnation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B454ReincarnationSpec> {
    const OP: &str = "p2_b4_54_reincarnation";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B4_54_REINCARNATION_KEYS)?;
    let spec: P2B454ReincarnationSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b4_54_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b4_54_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B536MagicalHackSpec {
    pub op: String,
    pub p2_b5_36_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_36_magical_hack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B536MagicalHackSpec> {
    const OP: &str = "p2_b5_36_magical_hack";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_36_MAGICAL_HACK_KEYS)?;
    let spec: P2B536MagicalHackSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_36_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_36_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B538DonatelloScienceLessonSpec {
    pub op: String,
    pub p2_b5_38_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_38_donatello_science_lesson_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B538DonatelloScienceLessonSpec> {
    const OP: &str = "p2_b5_38_donatello_science_lesson";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_38_DONATELLO_SCIENCE_LESSON_KEYS)?;
    let spec: P2B538DonatelloScienceLessonSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_38_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_38_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B540ManholeMissileSpec {
    pub damage: u64,
    pub op: String,
    pub p2_b5_40_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_40_manhole_missile_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B540ManholeMissileSpec> {
    const OP: &str = "p2_b5_40_manhole_missile";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_40_MANHOLE_MISSILE_KEYS)?;
    let spec: P2B540ManholeMissileSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_40_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_40_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B541SplinterLeoSpec {
    pub op: String,
    pub p2_b5_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_41_splinter_leo_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B541SplinterLeoSpec> {
    const OP: &str = "p2_b5_41_splinter_leo";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_41_SPLINTER_LEO_KEYS)?;
    let spec: P2B541SplinterLeoSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B541SplinterLeoCountersSpec {
    pub op: String,
    pub p2_b5_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_41_splinter_leo_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B541SplinterLeoCountersSpec> {
    const OP: &str = "p2_b5_41_splinter_leo_counters";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_41_SPLINTER_LEO_COUNTERS_KEYS)?;
    let spec: P2B541SplinterLeoCountersSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B541SplinterLeoTokenSpec {
    pub op: String,
    pub p2_b5_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_41_splinter_leo_token_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B541SplinterLeoTokenSpec> {
    const OP: &str = "p2_b5_41_splinter_leo_token";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_41_SPLINTER_LEO_TOKEN_KEYS)?;
    let spec: P2B541SplinterLeoTokenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B550MokuMeanderingDrummerSpec {
    pub op: String,
    pub p2_b5_50_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_50_moku_meandering_drummer_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B550MokuMeanderingDrummerSpec> {
    const OP: &str = "p2_b5_50_moku_meandering_drummer";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_50_MOKU_MEANDERING_DRUMMER_KEYS)?;
    let spec: P2B550MokuMeanderingDrummerSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_50_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_50_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B559FieryAnnihilationSpec {
    pub op: String,
    pub p2_b5_59_version: u64,
    pub player: String,
}

pub fn parse_p2_b5_59_fiery_annihilation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B559FieryAnnihilationSpec> {
    const OP: &str = "p2_b5_59_fiery_annihilation";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B5_59_FIERY_ANNIHILATION_KEYS)?;
    let spec: P2B559FieryAnnihilationSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b5_59_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b5_59_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B608DefendTheCelestusSpec {
    pub op: String,
    pub p2_b6_08_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_08_defend_the_celestus_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B608DefendTheCelestusSpec> {
    const OP: &str = "p2_b6_08_defend_the_celestus";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_08_DEFEND_THE_CELESTUS_KEYS)?;
    let spec: P2B608DefendTheCelestusSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_08_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_08_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B622ThunderSalvoSpec {
    pub op: String,
    pub p2_b6_22_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_22_thunder_salvo_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B622ThunderSalvoSpec> {
    const OP: &str = "p2_b6_22_thunder_salvo";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_22_THUNDER_SALVO_KEYS)?;
    let spec: P2B622ThunderSalvoSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_22_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_22_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B623BattlefieldImprovisationSpec {
    pub op: String,
    pub p2_b6_23_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_23_battlefield_improvisation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B623BattlefieldImprovisationSpec> {
    const OP: &str = "p2_b6_23_battlefield_improvisation";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_23_BATTLEFIELD_IMPROVISATION_KEYS)?;
    let spec: P2B623BattlefieldImprovisationSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_23_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_23_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B625TribuneOfRotSpec {
    pub op: String,
    pub p2_b6_25_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_25_tribune_of_rot_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B625TribuneOfRotSpec> {
    const OP: &str = "p2_b6_25_tribune_of_rot";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_25_TRIBUNE_OF_ROT_KEYS)?;
    let spec: P2B625TribuneOfRotSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_25_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_25_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B632PippinsBraverySpec {
    pub op: String,
    pub p2_b6_32_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_32_pippins_bravery_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B632PippinsBraverySpec> {
    const OP: &str = "p2_b6_32_pippins_bravery";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_32_PIPPINS_BRAVERY_KEYS)?;
    let spec: P2B632PippinsBraverySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_32_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_32_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B637AxgardArtisanSpec {
    pub op: String,
    pub p2_b6_37_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_37_axgard_artisan_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B637AxgardArtisanSpec> {
    const OP: &str = "p2_b6_37_axgard_artisan";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_37_AXGARD_ARTISAN_KEYS)?;
    let spec: P2B637AxgardArtisanSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_37_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_37_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B641CompleatDevotionSpec {
    pub op: String,
    pub p2_b6_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_41_compleat_devotion_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B641CompleatDevotionSpec> {
    const OP: &str = "p2_b6_41_compleat_devotion";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_41_COMPLEAT_DEVOTION_KEYS)?;
    let spec: P2B641CompleatDevotionSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B646MiraculousRecoverySpec {
    pub op: String,
    pub p2_b6_46_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_46_miraculous_recovery_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B646MiraculousRecoverySpec> {
    const OP: &str = "p2_b6_46_miraculous_recovery";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_46_MIRACULOUS_RECOVERY_KEYS)?;
    let spec: P2B646MiraculousRecoverySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_46_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_46_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B646ObNixilissCrueltySpec {
    pub op: String,
    pub p2_b6_46_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_46_ob_nixiliss_cruelty_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B646ObNixilissCrueltySpec> {
    const OP: &str = "p2_b6_46_ob_nixiliss_cruelty";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_46_OB_NIXILISS_CRUELTY_KEYS)?;
    let spec: P2B646ObNixilissCrueltySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_46_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_46_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B655TestOfTalentsSpec {
    pub op: String,
    pub p2_b6_55_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_55_test_of_talents_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B655TestOfTalentsSpec> {
    const OP: &str = "p2_b6_55_test_of_talents";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_55_TEST_OF_TALENTS_KEYS)?;
    let spec: P2B655TestOfTalentsSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_55_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_55_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B659KamisFlareSpec {
    pub op: String,
    pub p2_b6_59_version: u64,
    pub player: String,
}

pub fn parse_p2_b6_59_kamis_flare_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B659KamisFlareSpec> {
    const OP: &str = "p2_b6_59_kamis_flare";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B6_59_KAMIS_FLARE_KEYS)?;
    let spec: P2B659KamisFlareSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b6_59_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b6_59_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B709DevouringTendrilsSpec {
    pub op: String,
    pub p2_b7_09_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_09_devouring_tendrils_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B709DevouringTendrilsSpec> {
    const OP: &str = "p2_b7_09_devouring_tendrils";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_09_DEVOURING_TENDRILS_KEYS)?;
    let spec: P2B709DevouringTendrilsSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_09_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_09_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B710EmergentSequenceSpec {
    pub op: String,
    pub p2_b7_10_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_10_emergent_sequence_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B710EmergentSequenceSpec> {
    const OP: &str = "p2_b7_10_emergent_sequence";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_10_EMERGENT_SEQUENCE_KEYS)?;
    let spec: P2B710EmergentSequenceSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_10_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_10_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B725FlamesOfTheRazeBoarSpec {
    pub op: String,
    pub p2_b7_25_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_25_flames_of_the_raze_boar_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B725FlamesOfTheRazeBoarSpec> {
    const OP: &str = "p2_b7_25_flames_of_the_raze_boar";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_25_FLAMES_OF_THE_RAZE_BOAR_KEYS)?;
    let spec: P2B725FlamesOfTheRazeBoarSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_25_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_25_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B726SarkhansUnsealingPower46Spec {
    pub op: String,
    pub p2_b7_26_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_26_sarkhans_unsealing_power_4_6_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B726SarkhansUnsealingPower46Spec> {
    const OP: &str = "p2_b7_26_sarkhans_unsealing_power_4_6";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_26_SARKHANS_UNSEALING_POWER_4_6_KEYS)?;
    let spec: P2B726SarkhansUnsealingPower46Spec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_26_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_26_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B726SarkhansUnsealingPower7PlusSpec {
    pub op: String,
    pub p2_b7_26_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_26_sarkhans_unsealing_power_7_plus_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B726SarkhansUnsealingPower7PlusSpec> {
    const OP: &str = "p2_b7_26_sarkhans_unsealing_power_7_plus";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_26_SARKHANS_UNSEALING_POWER_7_PLUS_KEYS)?;
    let spec: P2B726SarkhansUnsealingPower7PlusSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_26_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_26_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B734RakdosRoustaboutBlockedSpec {
    pub op: String,
    pub p2_b7_34_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_34_rakdos_roustabout_blocked_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B734RakdosRoustaboutBlockedSpec> {
    const OP: &str = "p2_b7_34_rakdos_roustabout_blocked";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_34_RAKDOS_ROUSTABOUT_BLOCKED_KEYS)?;
    let spec: P2B734RakdosRoustaboutBlockedSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_34_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_34_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B741CerebralVortexSpec {
    pub op: String,
    pub p2_b7_41_version: u64,
    pub player: String,
}

pub fn parse_p2_b7_41_cerebral_vortex_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B741CerebralVortexSpec> {
    const OP: &str = "p2_b7_41_cerebral_vortex";
    ensure_schema_v6(schema_version, OP)?;
    let _ = expect_exact_object(node, OP, P2_B7_41_CEREBRAL_VORTEX_KEYS)?;
    let spec: P2B741CerebralVortexSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{OP}` spec: {err}")))?;
    if spec.op != OP {
        return Err(LoweringError::native(format!(
            "legacy op mismatch: expected `{OP}`, got `{}`",
            spec.op
        )));
    }
    if spec.p2_b7_41_version == 0 {
        return Err(LoweringError::native(format!(
            "legacy op `{OP}` field `p2_b7_41_version` must be >= 1"
        )));
    }
    require_non_empty(&spec.player, OP, "player")?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8BulkP205Spec {
    P2B203Counterpoint(P2B203CounterpointSpec),
    P2B205MissionBriefingChooseGraveyardSpell(P2B205MissionBriefingChooseGraveyardSpellSpec),
    P2B205MobVerdictSecretCouncil(P2B205MobVerdictSecretCouncilSpec),
    P2B213GreatIntelligenceChoice(P2B213GreatIntelligenceChoiceSpec),
    P2B217DayOfDoctorCh123(P2B217DayOfDoctorCh123Spec),
    P2B217DayOfDoctorCh4(P2B217DayOfDoctorCh4Spec),
    P2B226BeastUntapSource(P2B226BeastUntapSourceSpec),
    P2B227RunForYourLifeResolve(P2B227RunForYourLifeResolveSpec),
    P2B235KateStewartAttackPump(P2B235KateStewartAttackPumpSpec),
    P2B241OtherworldlyEscortDiesReturn(P2B241OtherworldlyEscortDiesReturnSpec),
    P2B246TheFiveDoctorsSearch(P2B246TheFiveDoctorsSearchSpec),
    P2B254SentryBotEtbEnergy(P2B254SentryBotEtbEnergySpec),
    P2B308DesecrateRealityAdamant(P2B308DesecrateRealityAdamantSpec),
    P2B308DesecrateRealityExile(P2B308DesecrateRealityExileSpec),
    P2B324VulpineHarvesterReanimate(P2B324VulpineHarvesterReanimateSpec),
    P2B333EpistolaryLibrarianAttack(P2B333EpistolaryLibrarianAttackSpec),
    P2B340GrellPhilosopherTrigger(P2B340GrellPhilosopherTriggerSpec),
    P2B349ParnesseCopyTrigger(P2B349ParnesseCopyTriggerSpec),
    P2B349ParnesseTaxTrigger(P2B349ParnesseTaxTriggerSpec),
    P2B403HauntingImitation(P2B403HauntingImitationSpec),
    P2B403ImposingGrandeur(P2B403ImposingGrandeurSpec),
    P2B422RuxaReturnVanilla(P2B422RuxaReturnVanillaSpec),
    P2B431BaneOfTheLivingTrigger(P2B431BaneOfTheLivingTriggerSpec),
    P2B444BiomanticMastery(P2B444BiomanticMasterySpec),
    P2B454Reincarnation(P2B454ReincarnationSpec),
    P2B536MagicalHack(P2B536MagicalHackSpec),
    P2B538DonatelloScienceLesson(P2B538DonatelloScienceLessonSpec),
    P2B540ManholeMissile(P2B540ManholeMissileSpec),
    P2B541SplinterLeo(P2B541SplinterLeoSpec),
    P2B541SplinterLeoCounters(P2B541SplinterLeoCountersSpec),
    P2B541SplinterLeoToken(P2B541SplinterLeoTokenSpec),
    P2B550MokuMeanderingDrummer(P2B550MokuMeanderingDrummerSpec),
    P2B559FieryAnnihilation(P2B559FieryAnnihilationSpec),
    P2B608DefendTheCelestus(P2B608DefendTheCelestusSpec),
    P2B622ThunderSalvo(P2B622ThunderSalvoSpec),
    P2B623BattlefieldImprovisation(P2B623BattlefieldImprovisationSpec),
    P2B625TribuneOfRot(P2B625TribuneOfRotSpec),
    P2B632PippinsBravery(P2B632PippinsBraverySpec),
    P2B637AxgardArtisan(P2B637AxgardArtisanSpec),
    P2B641CompleatDevotion(P2B641CompleatDevotionSpec),
    P2B646MiraculousRecovery(P2B646MiraculousRecoverySpec),
    P2B646ObNixilissCruelty(P2B646ObNixilissCrueltySpec),
    P2B655TestOfTalents(P2B655TestOfTalentsSpec),
    P2B659KamisFlare(P2B659KamisFlareSpec),
    P2B709DevouringTendrils(P2B709DevouringTendrilsSpec),
    P2B710EmergentSequence(P2B710EmergentSequenceSpec),
    P2B725FlamesOfTheRazeBoar(P2B725FlamesOfTheRazeBoarSpec),
    P2B726SarkhansUnsealingPower46(P2B726SarkhansUnsealingPower46Spec),
    P2B726SarkhansUnsealingPower7Plus(P2B726SarkhansUnsealingPower7PlusSpec),
    P2B734RakdosRoustaboutBlocked(P2B734RakdosRoustaboutBlockedSpec),
    P2B741CerebralVortex(P2B741CerebralVortexSpec),
}

impl W8BulkP205Spec {
    pub fn shared_mechanic_family(&self) -> SharedMechanicFamily {
        match self {
            Self::P2B203Counterpoint(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B205MissionBriefingChooseGraveyardSpell(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B205MobVerdictSecretCouncil(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B213GreatIntelligenceChoice(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B217DayOfDoctorCh123(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B217DayOfDoctorCh4(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B226BeastUntapSource(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B227RunForYourLifeResolve(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B235KateStewartAttackPump(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B241OtherworldlyEscortDiesReturn(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B246TheFiveDoctorsSearch(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B254SentryBotEtbEnergy(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B308DesecrateRealityAdamant(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B308DesecrateRealityExile(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B324VulpineHarvesterReanimate(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B333EpistolaryLibrarianAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B340GrellPhilosopherTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B349ParnesseCopyTrigger(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B349ParnesseTaxTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B403HauntingImitation(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B403ImposingGrandeur(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B422RuxaReturnVanilla(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B431BaneOfTheLivingTrigger(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B444BiomanticMastery(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B454Reincarnation(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B536MagicalHack(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B538DonatelloScienceLesson(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B540ManholeMissile(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B541SplinterLeo(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B541SplinterLeoCounters(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B541SplinterLeoToken(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B550MokuMeanderingDrummer(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B559FieryAnnihilation(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B608DefendTheCelestus(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B622ThunderSalvo(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B623BattlefieldImprovisation(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B625TribuneOfRot(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B632PippinsBravery(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B637AxgardArtisan(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B641CompleatDevotion(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B646MiraculousRecovery(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B646ObNixilissCruelty(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B655TestOfTalents(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B659KamisFlare(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B709DevouringTendrils(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B710EmergentSequence(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B725FlamesOfTheRazeBoar(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B726SarkhansUnsealingPower46(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B726SarkhansUnsealingPower7Plus(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B734RakdosRoustaboutBlocked(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B741CerebralVortex(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
        }
    }

    pub fn op_name(&self) -> &str {
        match self {
            Self::P2B203Counterpoint(s) => &s.op,
            Self::P2B205MissionBriefingChooseGraveyardSpell(s) => &s.op,
            Self::P2B205MobVerdictSecretCouncil(s) => &s.op,
            Self::P2B213GreatIntelligenceChoice(s) => &s.op,
            Self::P2B217DayOfDoctorCh123(s) => &s.op,
            Self::P2B217DayOfDoctorCh4(s) => &s.op,
            Self::P2B226BeastUntapSource(s) => &s.op,
            Self::P2B227RunForYourLifeResolve(s) => &s.op,
            Self::P2B235KateStewartAttackPump(s) => &s.op,
            Self::P2B241OtherworldlyEscortDiesReturn(s) => &s.op,
            Self::P2B246TheFiveDoctorsSearch(s) => &s.op,
            Self::P2B254SentryBotEtbEnergy(s) => &s.op,
            Self::P2B308DesecrateRealityAdamant(s) => &s.op,
            Self::P2B308DesecrateRealityExile(s) => &s.op,
            Self::P2B324VulpineHarvesterReanimate(s) => &s.op,
            Self::P2B333EpistolaryLibrarianAttack(s) => &s.op,
            Self::P2B340GrellPhilosopherTrigger(s) => &s.op,
            Self::P2B349ParnesseCopyTrigger(s) => &s.op,
            Self::P2B349ParnesseTaxTrigger(s) => &s.op,
            Self::P2B403HauntingImitation(s) => &s.op,
            Self::P2B403ImposingGrandeur(s) => &s.op,
            Self::P2B422RuxaReturnVanilla(s) => &s.op,
            Self::P2B431BaneOfTheLivingTrigger(s) => &s.op,
            Self::P2B444BiomanticMastery(s) => &s.op,
            Self::P2B454Reincarnation(s) => &s.op,
            Self::P2B536MagicalHack(s) => &s.op,
            Self::P2B538DonatelloScienceLesson(s) => &s.op,
            Self::P2B540ManholeMissile(s) => &s.op,
            Self::P2B541SplinterLeo(s) => &s.op,
            Self::P2B541SplinterLeoCounters(s) => &s.op,
            Self::P2B541SplinterLeoToken(s) => &s.op,
            Self::P2B550MokuMeanderingDrummer(s) => &s.op,
            Self::P2B559FieryAnnihilation(s) => &s.op,
            Self::P2B608DefendTheCelestus(s) => &s.op,
            Self::P2B622ThunderSalvo(s) => &s.op,
            Self::P2B623BattlefieldImprovisation(s) => &s.op,
            Self::P2B625TribuneOfRot(s) => &s.op,
            Self::P2B632PippinsBravery(s) => &s.op,
            Self::P2B637AxgardArtisan(s) => &s.op,
            Self::P2B641CompleatDevotion(s) => &s.op,
            Self::P2B646MiraculousRecovery(s) => &s.op,
            Self::P2B646ObNixilissCruelty(s) => &s.op,
            Self::P2B655TestOfTalents(s) => &s.op,
            Self::P2B659KamisFlare(s) => &s.op,
            Self::P2B709DevouringTendrils(s) => &s.op,
            Self::P2B710EmergentSequence(s) => &s.op,
            Self::P2B725FlamesOfTheRazeBoar(s) => &s.op,
            Self::P2B726SarkhansUnsealingPower46(s) => &s.op,
            Self::P2B726SarkhansUnsealingPower7Plus(s) => &s.op,
            Self::P2B734RakdosRoustaboutBlocked(s) => &s.op,
            Self::P2B741CerebralVortex(s) => &s.op,
        }
    }
}

pub fn parse_w8_bulk_p2_05_spec(schema_version: u16, node: &Value) -> LoweringResult<W8BulkP205Spec> {
    ensure_schema_v6(schema_version, "w8_bulk_p2_05")?;
    let op = node
        .as_object()
        .and_then(|map| map.get("op"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("legacy payload missing string `op` field"))?;
    match op {
        "p2_b2_03_counterpoint" => parse_p2_b2_03_counterpoint_spec(schema_version, node).map(W8BulkP205Spec::P2B203Counterpoint),
        "p2_b2_05_mission_briefing_choose_graveyard_spell" => parse_p2_b2_05_mission_briefing_choose_graveyard_spell_spec(schema_version, node).map(W8BulkP205Spec::P2B205MissionBriefingChooseGraveyardSpell),
        "p2_b2_05_mob_verdict_secret_council" => parse_p2_b2_05_mob_verdict_secret_council_spec(schema_version, node).map(W8BulkP205Spec::P2B205MobVerdictSecretCouncil),
        "p2_b2_13_great_intelligence_choice" => parse_p2_b2_13_great_intelligence_choice_spec(schema_version, node).map(W8BulkP205Spec::P2B213GreatIntelligenceChoice),
        "p2_b2_17_day_of_doctor_ch123" => parse_p2_b2_17_day_of_doctor_ch123_spec(schema_version, node).map(W8BulkP205Spec::P2B217DayOfDoctorCh123),
        "p2_b2_17_day_of_doctor_ch4" => parse_p2_b2_17_day_of_doctor_ch4_spec(schema_version, node).map(W8BulkP205Spec::P2B217DayOfDoctorCh4),
        "p2_b2_26_beast_untap_source" => parse_p2_b2_26_beast_untap_source_spec(schema_version, node).map(W8BulkP205Spec::P2B226BeastUntapSource),
        "p2_b2_27_run_for_your_life_resolve" => parse_p2_b2_27_run_for_your_life_resolve_spec(schema_version, node).map(W8BulkP205Spec::P2B227RunForYourLifeResolve),
        "p2_b2_35_kate_stewart_attack_pump" => parse_p2_b2_35_kate_stewart_attack_pump_spec(schema_version, node).map(W8BulkP205Spec::P2B235KateStewartAttackPump),
        "p2_b2_41_otherworldly_escort_dies_return" => parse_p2_b2_41_otherworldly_escort_dies_return_spec(schema_version, node).map(W8BulkP205Spec::P2B241OtherworldlyEscortDiesReturn),
        "p2_b2_46_the_five_doctors_search" => parse_p2_b2_46_the_five_doctors_search_spec(schema_version, node).map(W8BulkP205Spec::P2B246TheFiveDoctorsSearch),
        "p2_b2_54_sentry_bot_etb_energy" => parse_p2_b2_54_sentry_bot_etb_energy_spec(schema_version, node).map(W8BulkP205Spec::P2B254SentryBotEtbEnergy),
        "p2_b3_08_desecrate_reality_adamant" => parse_p2_b3_08_desecrate_reality_adamant_spec(schema_version, node).map(W8BulkP205Spec::P2B308DesecrateRealityAdamant),
        "p2_b3_08_desecrate_reality_exile" => parse_p2_b3_08_desecrate_reality_exile_spec(schema_version, node).map(W8BulkP205Spec::P2B308DesecrateRealityExile),
        "p2_b3_24_vulpine_harvester_reanimate" => parse_p2_b3_24_vulpine_harvester_reanimate_spec(schema_version, node).map(W8BulkP205Spec::P2B324VulpineHarvesterReanimate),
        "p2_b3_33_epistolary_librarian_attack" => parse_p2_b3_33_epistolary_librarian_attack_spec(schema_version, node).map(W8BulkP205Spec::P2B333EpistolaryLibrarianAttack),
        "p2_b3_40_grell_philosopher_trigger" => parse_p2_b3_40_grell_philosopher_trigger_spec(schema_version, node).map(W8BulkP205Spec::P2B340GrellPhilosopherTrigger),
        "p2_b3_49_parnesse_copy_trigger" => parse_p2_b3_49_parnesse_copy_trigger_spec(schema_version, node).map(W8BulkP205Spec::P2B349ParnesseCopyTrigger),
        "p2_b3_49_parnesse_tax_trigger" => parse_p2_b3_49_parnesse_tax_trigger_spec(schema_version, node).map(W8BulkP205Spec::P2B349ParnesseTaxTrigger),
        "p2_b4_03_haunting_imitation" => parse_p2_b4_03_haunting_imitation_spec(schema_version, node).map(W8BulkP205Spec::P2B403HauntingImitation),
        "p2_b4_03_imposing_grandeur" => parse_p2_b4_03_imposing_grandeur_spec(schema_version, node).map(W8BulkP205Spec::P2B403ImposingGrandeur),
        "p2_b4_22_ruxa_return_vanilla" => parse_p2_b4_22_ruxa_return_vanilla_spec(schema_version, node).map(W8BulkP205Spec::P2B422RuxaReturnVanilla),
        "p2_b4_31_bane_of_the_living_trigger" => parse_p2_b4_31_bane_of_the_living_trigger_spec(schema_version, node).map(W8BulkP205Spec::P2B431BaneOfTheLivingTrigger),
        "p2_b4_44_biomantic_mastery" => parse_p2_b4_44_biomantic_mastery_spec(schema_version, node).map(W8BulkP205Spec::P2B444BiomanticMastery),
        "p2_b4_54_reincarnation" => parse_p2_b4_54_reincarnation_spec(schema_version, node).map(W8BulkP205Spec::P2B454Reincarnation),
        "p2_b5_36_magical_hack" => parse_p2_b5_36_magical_hack_spec(schema_version, node).map(W8BulkP205Spec::P2B536MagicalHack),
        "p2_b5_38_donatello_science_lesson" => parse_p2_b5_38_donatello_science_lesson_spec(schema_version, node).map(W8BulkP205Spec::P2B538DonatelloScienceLesson),
        "p2_b5_40_manhole_missile" => parse_p2_b5_40_manhole_missile_spec(schema_version, node).map(W8BulkP205Spec::P2B540ManholeMissile),
        "p2_b5_41_splinter_leo" => parse_p2_b5_41_splinter_leo_spec(schema_version, node).map(W8BulkP205Spec::P2B541SplinterLeo),
        "p2_b5_41_splinter_leo_counters" => parse_p2_b5_41_splinter_leo_counters_spec(schema_version, node).map(W8BulkP205Spec::P2B541SplinterLeoCounters),
        "p2_b5_41_splinter_leo_token" => parse_p2_b5_41_splinter_leo_token_spec(schema_version, node).map(W8BulkP205Spec::P2B541SplinterLeoToken),
        "p2_b5_50_moku_meandering_drummer" => parse_p2_b5_50_moku_meandering_drummer_spec(schema_version, node).map(W8BulkP205Spec::P2B550MokuMeanderingDrummer),
        "p2_b5_59_fiery_annihilation" => parse_p2_b5_59_fiery_annihilation_spec(schema_version, node).map(W8BulkP205Spec::P2B559FieryAnnihilation),
        "p2_b6_08_defend_the_celestus" => parse_p2_b6_08_defend_the_celestus_spec(schema_version, node).map(W8BulkP205Spec::P2B608DefendTheCelestus),
        "p2_b6_22_thunder_salvo" => parse_p2_b6_22_thunder_salvo_spec(schema_version, node).map(W8BulkP205Spec::P2B622ThunderSalvo),
        "p2_b6_23_battlefield_improvisation" => parse_p2_b6_23_battlefield_improvisation_spec(schema_version, node).map(W8BulkP205Spec::P2B623BattlefieldImprovisation),
        "p2_b6_25_tribune_of_rot" => parse_p2_b6_25_tribune_of_rot_spec(schema_version, node).map(W8BulkP205Spec::P2B625TribuneOfRot),
        "p2_b6_32_pippins_bravery" => parse_p2_b6_32_pippins_bravery_spec(schema_version, node).map(W8BulkP205Spec::P2B632PippinsBravery),
        "p2_b6_37_axgard_artisan" => parse_p2_b6_37_axgard_artisan_spec(schema_version, node).map(W8BulkP205Spec::P2B637AxgardArtisan),
        "p2_b6_41_compleat_devotion" => parse_p2_b6_41_compleat_devotion_spec(schema_version, node).map(W8BulkP205Spec::P2B641CompleatDevotion),
        "p2_b6_46_miraculous_recovery" => parse_p2_b6_46_miraculous_recovery_spec(schema_version, node).map(W8BulkP205Spec::P2B646MiraculousRecovery),
        "p2_b6_46_ob_nixiliss_cruelty" => parse_p2_b6_46_ob_nixiliss_cruelty_spec(schema_version, node).map(W8BulkP205Spec::P2B646ObNixilissCruelty),
        "p2_b6_55_test_of_talents" => parse_p2_b6_55_test_of_talents_spec(schema_version, node).map(W8BulkP205Spec::P2B655TestOfTalents),
        "p2_b6_59_kamis_flare" => parse_p2_b6_59_kamis_flare_spec(schema_version, node).map(W8BulkP205Spec::P2B659KamisFlare),
        "p2_b7_09_devouring_tendrils" => parse_p2_b7_09_devouring_tendrils_spec(schema_version, node).map(W8BulkP205Spec::P2B709DevouringTendrils),
        "p2_b7_10_emergent_sequence" => parse_p2_b7_10_emergent_sequence_spec(schema_version, node).map(W8BulkP205Spec::P2B710EmergentSequence),
        "p2_b7_25_flames_of_the_raze_boar" => parse_p2_b7_25_flames_of_the_raze_boar_spec(schema_version, node).map(W8BulkP205Spec::P2B725FlamesOfTheRazeBoar),
        "p2_b7_26_sarkhans_unsealing_power_4_6" => parse_p2_b7_26_sarkhans_unsealing_power_4_6_spec(schema_version, node).map(W8BulkP205Spec::P2B726SarkhansUnsealingPower46),
        "p2_b7_26_sarkhans_unsealing_power_7_plus" => parse_p2_b7_26_sarkhans_unsealing_power_7_plus_spec(schema_version, node).map(W8BulkP205Spec::P2B726SarkhansUnsealingPower7Plus),
        "p2_b7_34_rakdos_roustabout_blocked" => parse_p2_b7_34_rakdos_roustabout_blocked_spec(schema_version, node).map(W8BulkP205Spec::P2B734RakdosRoustaboutBlocked),
        "p2_b7_41_cerebral_vortex" => parse_p2_b7_41_cerebral_vortex_spec(schema_version, node).map(W8BulkP205Spec::P2B741CerebralVortex),
        other => Err(LoweringError::native(format!("unhandled w8_bulk_p2_05 op `{other}`"))),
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
        let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json");
        assert!(parse_p2_b2_03_counterpoint_spec(5, &node).is_err());
        assert!(parse_w8_bulk_p2_05_spec(5, &node).is_err());
    }

    #[test]
    fn rejects_unknown_extra_keys() {
        let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\", \"__unexpected_extra__\": true}").expect("valid json");
        assert!(parse_p2_b2_03_counterpoint_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_required_keys() {
        let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\"}").expect("valid json");
        assert!(parse_p2_b2_03_counterpoint_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_mismatched_op_tag() {
        let node: Value = serde_json::from_str("{\"op\": \"wrong_opcode_name\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json");
        assert!(parse_p2_b2_03_counterpoint_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        assert!(parse_w8_bulk_p2_05_spec(6, &json!(["not_an_object"])).is_err());
        assert!(parse_w8_bulk_p2_05_spec(6, &json!("string_payload")).is_err());
        assert!(parse_w8_bulk_p2_05_spec(6, &json!(42)).is_err());
    }

    #[test]
    fn parses_batch_1_specs() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json p2_b2_03_counterpoint");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_03_counterpoint");
            assert_eq!(parsed.op_name(), "p2_b2_03_counterpoint");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_05_mission_briefing_choose_graveyard_spell\", \"p2_b2_05_version\": 1, \"player\": \"$controller\", \"types_any\": [\"instant\", \"sorcery\"]}").expect("valid json p2_b2_05_mission_briefing_choose_graveyard_spell");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_05_mission_briefing_choose_graveyard_spell");
            assert_eq!(parsed.op_name(), "p2_b2_05_mission_briefing_choose_graveyard_spell");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"damage_per_vote\": 2, \"draw_per_vote\": 1, \"op\": \"p2_b2_05_mob_verdict_secret_council\", \"p2_b2_05_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b2_05_mob_verdict_secret_council");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_05_mob_verdict_secret_council");
            assert_eq!(parsed.op_name(), "p2_b2_05_mob_verdict_secret_council");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_13_great_intelligence_choice\", \"p2_b2_13_version\": 1, \"player\": \"$controller\", \"target\": \"$target.0\"}").expect("valid json p2_b2_13_great_intelligence_choice");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_13_great_intelligence_choice");
            assert_eq!(parsed.op_name(), "p2_b2_13_great_intelligence_choice");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_17_day_of_doctor_ch123\", \"p2_b2_17_version\": 1}").expect("valid json p2_b2_17_day_of_doctor_ch123");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_17_day_of_doctor_ch123");
            assert_eq!(parsed.op_name(), "p2_b2_17_day_of_doctor_ch123");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_17_day_of_doctor_ch4\", \"p2_b2_17_version\": 1}").expect("valid json p2_b2_17_day_of_doctor_ch4");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_17_day_of_doctor_ch4");
            assert_eq!(parsed.op_name(), "p2_b2_17_day_of_doctor_ch4");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_26_beast_untap_source\", \"p2_b2_26_version\": 1}").expect("valid json p2_b2_26_beast_untap_source");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_26_beast_untap_source");
            assert_eq!(parsed.op_name(), "p2_b2_26_beast_untap_source");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_27_run_for_your_life_resolve\", \"p2_b2_27_version\": 1}").expect("valid json p2_b2_27_run_for_your_life_resolve");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_27_run_for_your_life_resolve");
            assert_eq!(parsed.op_name(), "p2_b2_27_run_for_your_life_resolve");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_35_kate_stewart_attack_pump\", \"p2_b2_35_version\": 1}").expect("valid json p2_b2_35_kate_stewart_attack_pump");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_35_kate_stewart_attack_pump");
            assert_eq!(parsed.op_name(), "p2_b2_35_kate_stewart_attack_pump");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"charge_counters\": 4, \"op\": \"p2_b2_41_otherworldly_escort_dies_return\", \"p2_b2_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b2_41_otherworldly_escort_dies_return");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_41_otherworldly_escort_dies_return");
            assert_eq!(parsed.op_name(), "p2_b2_41_otherworldly_escort_dies_return");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"max_cards\": 5, \"op\": \"p2_b2_46_the_five_doctors_search\", \"p2_b2_45_version\": 1, \"player\": \"$controller\", \"required_subtype\": \"doctor\"}").expect("valid json p2_b2_46_the_five_doctors_search");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_46_the_five_doctors_search");
            assert_eq!(parsed.op_name(), "p2_b2_46_the_five_doctors_search");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_54_sentry_bot_etb_energy\", \"p2_b2_54_version\": 1}").expect("valid json p2_b2_54_sentry_bot_etb_energy");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b2_54_sentry_bot_etb_energy");
            assert_eq!(parsed.op_name(), "p2_b2_54_sentry_bot_etb_energy");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_08_desecrate_reality_adamant\", \"p2_b3_08_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_08_desecrate_reality_adamant");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_08_desecrate_reality_adamant");
            assert_eq!(parsed.op_name(), "p2_b3_08_desecrate_reality_adamant");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_08_desecrate_reality_exile\", \"p2_b3_08_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_08_desecrate_reality_exile");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_08_desecrate_reality_exile");
            assert_eq!(parsed.op_name(), "p2_b3_08_desecrate_reality_exile");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_24_vulpine_harvester_reanimate\", \"p2_b3_24_version\": 1, \"player\": \"$controller\", \"target\": \"$target.0\"}").expect("valid json p2_b3_24_vulpine_harvester_reanimate");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_24_vulpine_harvester_reanimate");
            assert_eq!(parsed.op_name(), "p2_b3_24_vulpine_harvester_reanimate");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_33_epistolary_librarian_attack\", \"p2_b3_33_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_33_epistolary_librarian_attack");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_33_epistolary_librarian_attack");
            assert_eq!(parsed.op_name(), "p2_b3_33_epistolary_librarian_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_40_grell_philosopher_trigger\", \"p2_b3_40_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_40_grell_philosopher_trigger");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_40_grell_philosopher_trigger");
            assert_eq!(parsed.op_name(), "p2_b3_40_grell_philosopher_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn parses_batch_2_specs() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_49_parnesse_copy_trigger\", \"p2_b3_49_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_49_parnesse_copy_trigger");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_49_parnesse_copy_trigger");
            assert_eq!(parsed.op_name(), "p2_b3_49_parnesse_copy_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_49_parnesse_tax_trigger\", \"p2_b3_49_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_49_parnesse_tax_trigger");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b3_49_parnesse_tax_trigger");
            assert_eq!(parsed.op_name(), "p2_b3_49_parnesse_tax_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_03_haunting_imitation\", \"p2_b4_03_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_03_haunting_imitation");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_03_haunting_imitation");
            assert_eq!(parsed.op_name(), "p2_b4_03_haunting_imitation");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_03_imposing_grandeur\", \"p2_b4_03_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_03_imposing_grandeur");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_03_imposing_grandeur");
            assert_eq!(parsed.op_name(), "p2_b4_03_imposing_grandeur");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_22_ruxa_return_vanilla\", \"p2_b4_22_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_22_ruxa_return_vanilla");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_22_ruxa_return_vanilla");
            assert_eq!(parsed.op_name(), "p2_b4_22_ruxa_return_vanilla");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_31_bane_of_the_living_trigger\", \"p2_b4_31_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_31_bane_of_the_living_trigger");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_31_bane_of_the_living_trigger");
            assert_eq!(parsed.op_name(), "p2_b4_31_bane_of_the_living_trigger");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_44_biomantic_mastery\", \"p2_b4_44_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_44_biomantic_mastery");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_44_biomantic_mastery");
            assert_eq!(parsed.op_name(), "p2_b4_44_biomantic_mastery");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_54_reincarnation\", \"p2_b4_54_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_54_reincarnation");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b4_54_reincarnation");
            assert_eq!(parsed.op_name(), "p2_b4_54_reincarnation");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_36_magical_hack\", \"p2_b5_36_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_36_magical_hack");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_36_magical_hack");
            assert_eq!(parsed.op_name(), "p2_b5_36_magical_hack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_38_donatello_science_lesson\", \"p2_b5_38_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_38_donatello_science_lesson");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_38_donatello_science_lesson");
            assert_eq!(parsed.op_name(), "p2_b5_38_donatello_science_lesson");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"damage\": 3, \"op\": \"p2_b5_40_manhole_missile\", \"p2_b5_40_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_40_manhole_missile");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_40_manhole_missile");
            assert_eq!(parsed.op_name(), "p2_b5_40_manhole_missile");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_41_splinter_leo\", \"p2_b5_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_41_splinter_leo");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_41_splinter_leo");
            assert_eq!(parsed.op_name(), "p2_b5_41_splinter_leo");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_41_splinter_leo_counters\", \"p2_b5_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_41_splinter_leo_counters");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_41_splinter_leo_counters");
            assert_eq!(parsed.op_name(), "p2_b5_41_splinter_leo_counters");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_41_splinter_leo_token\", \"p2_b5_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_41_splinter_leo_token");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_41_splinter_leo_token");
            assert_eq!(parsed.op_name(), "p2_b5_41_splinter_leo_token");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_50_moku_meandering_drummer\", \"p2_b5_50_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_50_moku_meandering_drummer");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_50_moku_meandering_drummer");
            assert_eq!(parsed.op_name(), "p2_b5_50_moku_meandering_drummer");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_59_fiery_annihilation\", \"p2_b5_59_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_59_fiery_annihilation");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b5_59_fiery_annihilation");
            assert_eq!(parsed.op_name(), "p2_b5_59_fiery_annihilation");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_08_defend_the_celestus\", \"p2_b6_08_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_08_defend_the_celestus");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_08_defend_the_celestus");
            assert_eq!(parsed.op_name(), "p2_b6_08_defend_the_celestus");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn parses_batch_3_specs() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_22_thunder_salvo\", \"p2_b6_22_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_22_thunder_salvo");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_22_thunder_salvo");
            assert_eq!(parsed.op_name(), "p2_b6_22_thunder_salvo");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_23_battlefield_improvisation\", \"p2_b6_23_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_23_battlefield_improvisation");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_23_battlefield_improvisation");
            assert_eq!(parsed.op_name(), "p2_b6_23_battlefield_improvisation");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_25_tribune_of_rot\", \"p2_b6_25_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_25_tribune_of_rot");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_25_tribune_of_rot");
            assert_eq!(parsed.op_name(), "p2_b6_25_tribune_of_rot");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_32_pippins_bravery\", \"p2_b6_32_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_32_pippins_bravery");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_32_pippins_bravery");
            assert_eq!(parsed.op_name(), "p2_b6_32_pippins_bravery");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_37_axgard_artisan\", \"p2_b6_37_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_37_axgard_artisan");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_37_axgard_artisan");
            assert_eq!(parsed.op_name(), "p2_b6_37_axgard_artisan");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_41_compleat_devotion\", \"p2_b6_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_41_compleat_devotion");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_41_compleat_devotion");
            assert_eq!(parsed.op_name(), "p2_b6_41_compleat_devotion");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_46_miraculous_recovery\", \"p2_b6_46_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_46_miraculous_recovery");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_46_miraculous_recovery");
            assert_eq!(parsed.op_name(), "p2_b6_46_miraculous_recovery");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_46_ob_nixiliss_cruelty\", \"p2_b6_46_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_46_ob_nixiliss_cruelty");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_46_ob_nixiliss_cruelty");
            assert_eq!(parsed.op_name(), "p2_b6_46_ob_nixiliss_cruelty");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_55_test_of_talents\", \"p2_b6_55_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_55_test_of_talents");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_55_test_of_talents");
            assert_eq!(parsed.op_name(), "p2_b6_55_test_of_talents");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_59_kamis_flare\", \"p2_b6_59_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_59_kamis_flare");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b6_59_kamis_flare");
            assert_eq!(parsed.op_name(), "p2_b6_59_kamis_flare");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_09_devouring_tendrils\", \"p2_b7_09_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_09_devouring_tendrils");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_09_devouring_tendrils");
            assert_eq!(parsed.op_name(), "p2_b7_09_devouring_tendrils");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_10_emergent_sequence\", \"p2_b7_10_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_10_emergent_sequence");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_10_emergent_sequence");
            assert_eq!(parsed.op_name(), "p2_b7_10_emergent_sequence");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_25_flames_of_the_raze_boar\", \"p2_b7_25_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_25_flames_of_the_raze_boar");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_25_flames_of_the_raze_boar");
            assert_eq!(parsed.op_name(), "p2_b7_25_flames_of_the_raze_boar");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_26_sarkhans_unsealing_power_4_6\", \"p2_b7_26_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_26_sarkhans_unsealing_power_4_6");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_26_sarkhans_unsealing_power_4_6");
            assert_eq!(parsed.op_name(), "p2_b7_26_sarkhans_unsealing_power_4_6");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_26_sarkhans_unsealing_power_7_plus\", \"p2_b7_26_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_26_sarkhans_unsealing_power_7_plus");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_26_sarkhans_unsealing_power_7_plus");
            assert_eq!(parsed.op_name(), "p2_b7_26_sarkhans_unsealing_power_7_plus");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_34_rakdos_roustabout_blocked\", \"p2_b7_34_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_34_rakdos_roustabout_blocked");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_34_rakdos_roustabout_blocked");
            assert_eq!(parsed.op_name(), "p2_b7_34_rakdos_roustabout_blocked");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_41_cerebral_vortex\", \"p2_b7_41_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_41_cerebral_vortex");
            let parsed = parse_w8_bulk_p2_05_spec(6, &node).expect("parse p2_b7_41_cerebral_vortex");
            assert_eq!(parsed.op_name(), "p2_b7_41_cerebral_vortex");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn classifies_all_ops_into_neutral_families() {
        let all_ops = [
            "p2_b2_03_counterpoint",
            "p2_b2_05_mission_briefing_choose_graveyard_spell",
            "p2_b2_05_mob_verdict_secret_council",
            "p2_b2_13_great_intelligence_choice",
            "p2_b2_17_day_of_doctor_ch123",
            "p2_b2_17_day_of_doctor_ch4",
            "p2_b2_26_beast_untap_source",
            "p2_b2_27_run_for_your_life_resolve",
            "p2_b2_35_kate_stewart_attack_pump",
            "p2_b2_41_otherworldly_escort_dies_return",
            "p2_b2_46_the_five_doctors_search",
            "p2_b2_54_sentry_bot_etb_energy",
            "p2_b3_08_desecrate_reality_adamant",
            "p2_b3_08_desecrate_reality_exile",
            "p2_b3_24_vulpine_harvester_reanimate",
            "p2_b3_33_epistolary_librarian_attack",
            "p2_b3_40_grell_philosopher_trigger",
            "p2_b3_49_parnesse_copy_trigger",
            "p2_b3_49_parnesse_tax_trigger",
            "p2_b4_03_haunting_imitation",
            "p2_b4_03_imposing_grandeur",
            "p2_b4_22_ruxa_return_vanilla",
            "p2_b4_31_bane_of_the_living_trigger",
            "p2_b4_44_biomantic_mastery",
            "p2_b4_54_reincarnation",
            "p2_b5_36_magical_hack",
            "p2_b5_38_donatello_science_lesson",
            "p2_b5_40_manhole_missile",
            "p2_b5_41_splinter_leo",
            "p2_b5_41_splinter_leo_counters",
            "p2_b5_41_splinter_leo_token",
            "p2_b5_50_moku_meandering_drummer",
            "p2_b5_59_fiery_annihilation",
            "p2_b6_08_defend_the_celestus",
            "p2_b6_22_thunder_salvo",
            "p2_b6_23_battlefield_improvisation",
            "p2_b6_25_tribune_of_rot",
            "p2_b6_32_pippins_bravery",
            "p2_b6_37_axgard_artisan",
            "p2_b6_41_compleat_devotion",
            "p2_b6_46_miraculous_recovery",
            "p2_b6_46_ob_nixiliss_cruelty",
            "p2_b6_55_test_of_talents",
            "p2_b6_59_kamis_flare",
            "p2_b7_09_devouring_tendrils",
            "p2_b7_10_emergent_sequence",
            "p2_b7_25_flames_of_the_raze_boar",
            "p2_b7_26_sarkhans_unsealing_power_4_6",
            "p2_b7_26_sarkhans_unsealing_power_7_plus",
            "p2_b7_34_rakdos_roustabout_blocked",
            "p2_b7_41_cerebral_vortex",
        ];
        assert_eq!(all_ops.len(), 51);
        for op in all_ops {
            assert!(classify_w8_bulk_p2_05_op(op).is_some(), "unclassified op: {op}");
        }
        assert!(classify_w8_bulk_p2_05_op("unknown_legacy_op").is_none());
    }

    #[test]
    fn roundtrips_sample_specs_via_serde_json() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json");
            let parsed = parse_p2_b2_03_counterpoint_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b2_03_counterpoint_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_36_magical_hack\", \"p2_b5_36_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b5_36_magical_hack_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b5_36_magical_hack_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_41_cerebral_vortex\", \"p2_b7_41_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b7_41_cerebral_vortex_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b7_41_cerebral_vortex_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
    }
}
