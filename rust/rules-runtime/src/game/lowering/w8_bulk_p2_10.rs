//! W8_HOOKLIST:
//! Additive Wave 8U zero-compile mega-batch submodule covering 45 distinct
//! `blocked_native` `p2_b*` legacy custom-op cards (`oracle_id` prefix `c`..`f`,
//! slice `[45:90]`, 52 distinct opcodes, 45/45 cards joined with `corpus_enriched_jsonl`).
//!
//! Each legacy opcode is classified into a neutral `SharedMechanicFamily`
//! target family with zero card-name dispatch, strict
//! `serde(deny_unknown_fields)` typed specs, local 2-arg `has_exact_keys`,
//! and explicit `schema_version >= 6` validation on every public parser.
//!
//! Covered `p2_b*` opcodes (52 distinct across 45 cards):
//! 1. `p2_b1_14_steamboat_attack_process_exiled` (1 card(s)) -> `P2B114SteamboatAttackProcessExiledSpec` [ExileOrImpulseZoneMove]
//! 2. `p2_b1_14_steamboat_etb_exile` (1 card(s)) -> `P2B114SteamboatEtbExileSpec` [ExileOrImpulseZoneMove]
//! 3. `p2_b1_25_luck_bobblehead_roll` (1 card(s)) -> `P2B125LuckBobbleheadRollSpec` [GenericCustomOpcodeLowering]
//! 4. `p2_b1_w02_breeches_pirate_impulse` (1 card(s)) -> `P2B1W02BreechesPirateImpulseSpec` [ExileOrImpulseZoneMove]
//! 5. `p2_b2_03_counterpoint` (1 card(s)) -> `P2B203CounterpointSpec` [StackInteractionOrCounterspell]
//! 6. `p2_b2_03_vault_11_chapter_1` (1 card(s)) -> `P2B203Vault11Chapter1Spec` [GenericCustomOpcodeLowering]
//! 7. `p2_b2_03_vault_11_secret_vote` (1 card(s)) -> `P2B203Vault11SecretVoteSpec` [ModalChoiceOrStateShift]
//! 8. `p2_b2_06_showstopping_surprise` (1 card(s)) -> `P2B206ShowstoppingSurpriseSpec` [DamageOrCombatFight]
//! 9. `p2_b2_15_rassilon_upkeep` (1 card(s)) -> `P2B215RassilonUpkeepSpec` [ResourceOrLifeDelta]
//! 10. `p2_b2_18_master_formed_anew_body_thief` (1 card(s)) -> `P2B218MasterFormedAnewBodyThiefSpec` [CounterManipulation]
//! 11. `p2_b2_18_master_gallifrey_make_them_pay` (1 card(s)) -> `P2B218MasterGallifreyMakeThemPaySpec` [ResourceOrLifeDelta]
//! 12. `p2_b2_23_dinosaurs_token` (1 card(s)) -> `P2B223DinosaursTokenSpec` [TokenOrCopyCreation]
//! 13. `p2_b2_25_wayta_fight` (1 card(s)) -> `P2B225WaytaFightSpec` [DamageOrCombatFight]
//! 14. `p2_b2_46_the_five_doctors_search` (1 card(s)) -> `P2B246TheFiveDoctorsSearchSpec` [LibrarySelectionOrCardAdvantage]
//! 15. `p2_b2_53_sierra_combat_damage` (1 card(s)) -> `P2B253SierraCombatDamageSpec` [DamageOrCombatFight]
//! 16. `p2_b3_07_gylwain_etb_role` (1 card(s)) -> `P2B307GylwainEtbRoleSpec` [GenericCustomOpcodeLowering]
//! 17. `p2_b3_09_harsh_mercy_resolve` (1 card(s)) -> `P2B309HarshMercyResolveSpec` [GenericCustomOpcodeLowering]
//! 18. `p2_b3_42_bess_attack` (1 card(s)) -> `P2B342BessAttackSpec` [CombatStateOrDeclaration]
//! 19. `p2_b3_42_bess_etb` (1 card(s)) -> `P2B342BessEtbSpec` [GenericCustomOpcodeLowering]
//! 20. `p2_b4_22_ruxa_return_vanilla` (1 card(s)) -> `P2B422RuxaReturnVanillaSpec` [GraveyardRecursionOrTrigger]
//! 21. `p2_b5_02_all_hallows_eve_exile` (1 card(s)) -> `P2B502AllHallowsEveExileSpec` [ExileOrImpulseZoneMove]
//! 22. `p2_b5_02_all_hallows_eve_upkeep` (1 card(s)) -> `P2B502AllHallowsEveUpkeepSpec` [GenericCustomOpcodeLowering]
//! 23. `p2_b5_08_laan_noonien_singh_security` (1 card(s)) -> `P2B508LaanNoonienSinghSecuritySpec` [GenericCustomOpcodeLowering]
//! 24. `p2_b5_17_scout_the_city_bring_down` (1 card(s)) -> `P2B517ScoutTheCityBringDownSpec` [ModalChoiceOrStateShift]
//! 25. `p2_b5_17_scout_the_city_choose_one` (1 card(s)) -> `P2B517ScoutTheCityChooseOneSpec` [ModalChoiceOrStateShift]
//! 26. `p2_b5_17_scout_the_city_look_around` (1 card(s)) -> `P2B517ScoutTheCityLookAroundSpec` [LibrarySelectionOrCardAdvantage]
//! 27. `p2_b5_22_panther_pounce` (1 card(s)) -> `P2B522PantherPounceSpec` [GenericCustomOpcodeLowering]
//! 28. `p2_b5_28_grim_reaper_attacks` (1 card(s)) -> `P2B528GrimReaperAttacksSpec` [CounterManipulation]
//! 29. `p2_b5_34_too_evil_to_stay_dead` (1 card(s)) -> `P2B534TooEvilToStayDeadSpec` [GenericCustomOpcodeLowering]
//! 30. `p2_b5_34_too_evil_to_stay_dead_keyword` (1 card(s)) -> `P2B534TooEvilToStayDeadKeywordSpec` [StatModificationOrKeywordGrant]
//! 31. `p2_b5_35_wisecrack` (1 card(s)) -> `P2B535WisecrackSpec` [GenericCustomOpcodeLowering]
//! 32. `p2_b5_44_razor_rings` (1 card(s)) -> `P2B544RazorRingsSpec` [ModalChoiceOrStateShift]
//! 33. `p2_b5_46_rokus_mastery` (1 card(s)) -> `P2B546RokusMasterySpec` [GenericCustomOpcodeLowering]
//! 34. `p2_b5_47_turtle_duck` (1 card(s)) -> `P2B547TurtleDuckSpec` [GenericCustomOpcodeLowering]
//! 35. `p2_b6_11_flame_spill` (1 card(s)) -> `P2B611FlameSpillSpec` [GenericCustomOpcodeLowering]
//! 36. `p2_b6_23_misthioss_fury` (1 card(s)) -> `P2B623MisthiossFurySpec` [GenericCustomOpcodeLowering]
//! 37. `p2_b6_26_covetous_elegy` (1 card(s)) -> `P2B626CovetousElegySpec` [GenericCustomOpcodeLowering]
//! 38. `p2_b6_33_ugluk_dies` (1 card(s)) -> `P2B633UglukDiesSpec` [GraveyardRecursionOrTrigger]
//! 39. `p2_b6_39_fertilids_favor` (1 card(s)) -> `P2B639FertilidsFavorSpec` [GenericCustomOpcodeLowering]
//! 40. `p2_b6_40_tandem_takedown` (1 card(s)) -> `P2B640TandemTakedownSpec` [GenericCustomOpcodeLowering]
//! 41. `p2_b6_47_sokenzan_smelter` (1 card(s)) -> `P2B647SokenzanSmelterSpec` [GenericCustomOpcodeLowering]
//! 42. `p2_b6_49_not_forgotten` (1 card(s)) -> `P2B649NotForgottenSpec` [GenericCustomOpcodeLowering]
//! 43. `p2_b6_55_test_of_talents` (1 card(s)) -> `P2B655TestOfTalentsSpec` [GenericCustomOpcodeLowering]
//! 44. `p2_b6_59_kamis_flare` (1 card(s)) -> `P2B659KamisFlareSpec` [GenericCustomOpcodeLowering]
//! 45. `p2_b7_05_aether_gust` (1 card(s)) -> `P2B705AetherGustSpec` [GenericCustomOpcodeLowering]
//! 46. `p2_b7_09_demilich_attack` (1 card(s)) -> `P2B709DemilichAttackSpec` [CombatStateOrDeclaration]
//! 47. `p2_b7_10_emergent_sequence` (1 card(s)) -> `P2B710EmergentSequenceSpec` [GenericCustomOpcodeLowering]
//! 48. `p2_b7_23_riddle_of_lightning` (1 card(s)) -> `P2B723RiddleOfLightningSpec` [GenericCustomOpcodeLowering]
//! 49. `p2_b7_25_flames_of_the_raze_boar` (1 card(s)) -> `P2B725FlamesOfTheRazeBoarSpec` [GenericCustomOpcodeLowering]
//! 50. `p2_b7_28_cavalcade_of_calamity` (1 card(s)) -> `P2B728CavalcadeOfCalamitySpec` [GenericCustomOpcodeLowering]
//! 51. `p2_b7_30_growth_cycle` (1 card(s)) -> `P2B730GrowthCycleSpec` [GenericCustomOpcodeLowering]
//! 52. `p2_b7_31_wakeroot_elemental` (1 card(s)) -> `P2B731WakerootElementalSpec` [GenericCustomOpcodeLowering]
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! no placeholder macros, zero card-name dispatch, zero dropped clauses.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_10;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b1_14_steamboat_attack_process_exiled" => `super::w8_bulk_p2_10::parse_p2_b1_14_steamboat_attack_process_exiled_spec(ctx.schema_version, node)`
//!      - "p2_b1_14_steamboat_etb_exile" => `super::w8_bulk_p2_10::parse_p2_b1_14_steamboat_etb_exile_spec(ctx.schema_version, node)`
//!      - "p2_b1_25_luck_bobblehead_roll" => `super::w8_bulk_p2_10::parse_p2_b1_25_luck_bobblehead_roll_spec(ctx.schema_version, node)`
//!      - "p2_b1_w02_breeches_pirate_impulse" => `super::w8_bulk_p2_10::parse_p2_b1_w02_breeches_pirate_impulse_spec(ctx.schema_version, node)`
//!      - "p2_b2_03_counterpoint" => `super::w8_bulk_p2_10::parse_p2_b2_03_counterpoint_spec(ctx.schema_version, node)`
//!      - "p2_b2_03_vault_11_chapter_1" => `super::w8_bulk_p2_10::parse_p2_b2_03_vault_11_chapter_1_spec(ctx.schema_version, node)`
//!      - "p2_b2_03_vault_11_secret_vote" => `super::w8_bulk_p2_10::parse_p2_b2_03_vault_11_secret_vote_spec(ctx.schema_version, node)`
//!      - "p2_b2_06_showstopping_surprise" => `super::w8_bulk_p2_10::parse_p2_b2_06_showstopping_surprise_spec(ctx.schema_version, node)`
//!      - "p2_b2_15_rassilon_upkeep" => `super::w8_bulk_p2_10::parse_p2_b2_15_rassilon_upkeep_spec(ctx.schema_version, node)`
//!      - "p2_b2_18_master_formed_anew_body_thief" => `super::w8_bulk_p2_10::parse_p2_b2_18_master_formed_anew_body_thief_spec(ctx.schema_version, node)`
//!      - "p2_b2_18_master_gallifrey_make_them_pay" => `super::w8_bulk_p2_10::parse_p2_b2_18_master_gallifrey_make_them_pay_spec(ctx.schema_version, node)`
//!      - "p2_b2_23_dinosaurs_token" => `super::w8_bulk_p2_10::parse_p2_b2_23_dinosaurs_token_spec(ctx.schema_version, node)`
//!      - "p2_b2_25_wayta_fight" => `super::w8_bulk_p2_10::parse_p2_b2_25_wayta_fight_spec(ctx.schema_version, node)`
//!      - "p2_b2_46_the_five_doctors_search" => `super::w8_bulk_p2_10::parse_p2_b2_46_the_five_doctors_search_spec(ctx.schema_version, node)`
//!      - "p2_b2_53_sierra_combat_damage" => `super::w8_bulk_p2_10::parse_p2_b2_53_sierra_combat_damage_spec(ctx.schema_version, node)`
//!      - "p2_b3_07_gylwain_etb_role" => `super::w8_bulk_p2_10::parse_p2_b3_07_gylwain_etb_role_spec(ctx.schema_version, node)`
//!      - "p2_b3_09_harsh_mercy_resolve" => `super::w8_bulk_p2_10::parse_p2_b3_09_harsh_mercy_resolve_spec(ctx.schema_version, node)`
//!      - "p2_b3_42_bess_attack" => `super::w8_bulk_p2_10::parse_p2_b3_42_bess_attack_spec(ctx.schema_version, node)`
//!      - "p2_b3_42_bess_etb" => `super::w8_bulk_p2_10::parse_p2_b3_42_bess_etb_spec(ctx.schema_version, node)`
//!      - "p2_b4_22_ruxa_return_vanilla" => `super::w8_bulk_p2_10::parse_p2_b4_22_ruxa_return_vanilla_spec(ctx.schema_version, node)`
//!      - "p2_b5_02_all_hallows_eve_exile" => `super::w8_bulk_p2_10::parse_p2_b5_02_all_hallows_eve_exile_spec(ctx.schema_version, node)`
//!      - "p2_b5_02_all_hallows_eve_upkeep" => `super::w8_bulk_p2_10::parse_p2_b5_02_all_hallows_eve_upkeep_spec(ctx.schema_version, node)`
//!      - "p2_b5_08_laan_noonien_singh_security" => `super::w8_bulk_p2_10::parse_p2_b5_08_laan_noonien_singh_security_spec(ctx.schema_version, node)`
//!      - "p2_b5_17_scout_the_city_bring_down" => `super::w8_bulk_p2_10::parse_p2_b5_17_scout_the_city_bring_down_spec(ctx.schema_version, node)`
//!      - "p2_b5_17_scout_the_city_choose_one" => `super::w8_bulk_p2_10::parse_p2_b5_17_scout_the_city_choose_one_spec(ctx.schema_version, node)`
//!      - "p2_b5_17_scout_the_city_look_around" => `super::w8_bulk_p2_10::parse_p2_b5_17_scout_the_city_look_around_spec(ctx.schema_version, node)`
//!      - "p2_b5_22_panther_pounce" => `super::w8_bulk_p2_10::parse_p2_b5_22_panther_pounce_spec(ctx.schema_version, node)`
//!      - "p2_b5_28_grim_reaper_attacks" => `super::w8_bulk_p2_10::parse_p2_b5_28_grim_reaper_attacks_spec(ctx.schema_version, node)`
//!      - "p2_b5_34_too_evil_to_stay_dead" => `super::w8_bulk_p2_10::parse_p2_b5_34_too_evil_to_stay_dead_spec(ctx.schema_version, node)`
//!      - "p2_b5_34_too_evil_to_stay_dead_keyword" => `super::w8_bulk_p2_10::parse_p2_b5_34_too_evil_to_stay_dead_keyword_spec(ctx.schema_version, node)`
//!      - "p2_b5_35_wisecrack" => `super::w8_bulk_p2_10::parse_p2_b5_35_wisecrack_spec(ctx.schema_version, node)`
//!      - "p2_b5_44_razor_rings" => `super::w8_bulk_p2_10::parse_p2_b5_44_razor_rings_spec(ctx.schema_version, node)`
//!      - "p2_b5_46_rokus_mastery" => `super::w8_bulk_p2_10::parse_p2_b5_46_rokus_mastery_spec(ctx.schema_version, node)`
//!      - "p2_b5_47_turtle_duck" => `super::w8_bulk_p2_10::parse_p2_b5_47_turtle_duck_spec(ctx.schema_version, node)`
//!      - "p2_b6_11_flame_spill" => `super::w8_bulk_p2_10::parse_p2_b6_11_flame_spill_spec(ctx.schema_version, node)`
//!      - "p2_b6_23_misthioss_fury" => `super::w8_bulk_p2_10::parse_p2_b6_23_misthioss_fury_spec(ctx.schema_version, node)`
//!      - "p2_b6_26_covetous_elegy" => `super::w8_bulk_p2_10::parse_p2_b6_26_covetous_elegy_spec(ctx.schema_version, node)`
//!      - "p2_b6_33_ugluk_dies" => `super::w8_bulk_p2_10::parse_p2_b6_33_ugluk_dies_spec(ctx.schema_version, node)`
//!      - "p2_b6_39_fertilids_favor" => `super::w8_bulk_p2_10::parse_p2_b6_39_fertilids_favor_spec(ctx.schema_version, node)`
//!      - "p2_b6_40_tandem_takedown" => `super::w8_bulk_p2_10::parse_p2_b6_40_tandem_takedown_spec(ctx.schema_version, node)`
//!      - "p2_b6_47_sokenzan_smelter" => `super::w8_bulk_p2_10::parse_p2_b6_47_sokenzan_smelter_spec(ctx.schema_version, node)`
//!      - "p2_b6_49_not_forgotten" => `super::w8_bulk_p2_10::parse_p2_b6_49_not_forgotten_spec(ctx.schema_version, node)`
//!      - "p2_b6_55_test_of_talents" => `super::w8_bulk_p2_10::parse_p2_b6_55_test_of_talents_spec(ctx.schema_version, node)`
//!      - "p2_b6_59_kamis_flare" => `super::w8_bulk_p2_10::parse_p2_b6_59_kamis_flare_spec(ctx.schema_version, node)`
//!      - "p2_b7_05_aether_gust" => `super::w8_bulk_p2_10::parse_p2_b7_05_aether_gust_spec(ctx.schema_version, node)`
//!      - "p2_b7_09_demilich_attack" => `super::w8_bulk_p2_10::parse_p2_b7_09_demilich_attack_spec(ctx.schema_version, node)`
//!      - "p2_b7_10_emergent_sequence" => `super::w8_bulk_p2_10::parse_p2_b7_10_emergent_sequence_spec(ctx.schema_version, node)`
//!      - "p2_b7_23_riddle_of_lightning" => `super::w8_bulk_p2_10::parse_p2_b7_23_riddle_of_lightning_spec(ctx.schema_version, node)`
//!      - "p2_b7_25_flames_of_the_raze_boar" => `super::w8_bulk_p2_10::parse_p2_b7_25_flames_of_the_raze_boar_spec(ctx.schema_version, node)`
//!      - "p2_b7_28_cavalcade_of_calamity" => `super::w8_bulk_p2_10::parse_p2_b7_28_cavalcade_of_calamity_spec(ctx.schema_version, node)`
//!      - "p2_b7_30_growth_cycle" => `super::w8_bulk_p2_10::parse_p2_b7_30_growth_cycle_spec(ctx.schema_version, node)`
//!      - "p2_b7_31_wakeroot_elemental" => `super::w8_bulk_p2_10::parse_p2_b7_31_wakeroot_elemental_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_10_SCHEMA_VERSION: u16 = 6;

const P2_B1_14_STEAMBOAT_ATTACK_PROCESS_EXILED_KEYS: &[&str] = &["op", "p2_b1_14_version"];
const P2_B1_14_STEAMBOAT_ETB_EXILE_KEYS: &[&str] = &["max_per_player", "op", "p2_b1_14_version"];
const P2_B1_25_LUCK_BOBBLEHEAD_ROLL_KEYS: &[&str] = &["op", "p2_b1_25_version"];
const P2_B1_W02_BREECHES_PIRATE_IMPULSE_KEYS: &[&str] = &["op", "p2_b1_w02_version"];
const P2_B2_03_COUNTERPOINT_KEYS: &[&str] = &["op", "p2_b2_03_version", "stack", "stage"];
const P2_B2_03_VAULT_11_CHAPTER_1_KEYS: &[&str] = &["characteristics", "name", "op", "p2_b2_03_version"];
const P2_B2_03_VAULT_11_SECRET_VOTE_KEYS: &[&str] = &["op", "p2_b2_03_version"];
const P2_B2_06_SHOWSTOPPING_SURPRISE_KEYS: &[&str] = &["op", "p2_b2_06_version", "target"];
const P2_B2_15_RASSILON_UPKEEP_KEYS: &[&str] = &["count", "life_loss", "op", "p2_b2_15_version"];
const P2_B2_18_MASTER_FORMED_ANEW_BODY_THIEF_KEYS: &[&str] = &["counter", "op", "optional", "p2_b2_18_version"];
const P2_B2_18_MASTER_GALLIFREY_MAKE_THEM_PAY_KEYS: &[&str] = &["life_loss", "op", "optional", "p2_b2_18_version"];
const P2_B2_23_DINOSAURS_TOKEN_KEYS: &[&str] = &["characteristics", "name", "op", "p2_b2_23_version", "quantity"];
const P2_B2_25_WAYTA_FIGHT_KEYS: &[&str] = &["op", "p2_b2_25_version", "player"];
const P2_B2_46_THE_FIVE_DOCTORS_SEARCH_KEYS: &[&str] = &["max_cards", "op", "p2_b2_45_version", "player", "required_subtype"];
const P2_B2_53_SIERRA_COMBAT_DAMAGE_KEYS: &[&str] = &["op", "p2_b2_53_version"];
const P2_B3_07_GYLWAIN_ETB_ROLE_KEYS: &[&str] = &["op", "p2_b3_07_version"];
const P2_B3_09_HARSH_MERCY_RESOLVE_KEYS: &[&str] = &["op", "p2_b3_09_version", "player"];
const P2_B3_42_BESS_ATTACK_KEYS: &[&str] = &["op", "p2_b3_42_version", "player"];
const P2_B3_42_BESS_ETB_KEYS: &[&str] = &["op", "p2_b3_42_version", "player"];
const P2_B4_22_RUXA_RETURN_VANILLA_KEYS: &[&str] = &["op", "p2_b4_22_version", "player"];
const P2_B5_02_ALL_HALLOWS_EVE_EXILE_KEYS: &[&str] = &["op", "p2_b5_02_version", "player"];
const P2_B5_02_ALL_HALLOWS_EVE_UPKEEP_KEYS: &[&str] = &["op", "p2_b5_02_version", "player"];
const P2_B5_08_LAAN_NOONIEN_SINGH_SECURITY_KEYS: &[&str] = &["op", "p2_b5_08_version", "player"];
const P2_B5_17_SCOUT_THE_CITY_BRING_DOWN_KEYS: &[&str] = &["op", "p2_b5_17_version", "player"];
const P2_B5_17_SCOUT_THE_CITY_CHOOSE_ONE_KEYS: &[&str] = &["modes", "op", "p2_b5_17_version", "player"];
const P2_B5_17_SCOUT_THE_CITY_LOOK_AROUND_KEYS: &[&str] = &["op", "p2_b5_17_version", "player"];
const P2_B5_22_PANTHER_POUNCE_KEYS: &[&str] = &["op", "p2_b5_22_version", "player"];
const P2_B5_28_GRIM_REAPER_ATTACKS_KEYS: &[&str] = &["counter", "mana_cost", "op", "p2_b5_28_version", "player"];
const P2_B5_34_TOO_EVIL_TO_STAY_DEAD_KEYS: &[&str] = &["op", "p2_b5_34_version", "player", "threshold"];
const P2_B5_34_TOO_EVIL_TO_STAY_DEAD_KEYWORD_KEYS: &[&str] = &["op", "p2_b5_34_version", "player", "threshold"];
const P2_B5_35_WISECRACK_KEYS: &[&str] = &["op", "p2_b5_35_version", "player"];
const P2_B5_44_RAZOR_RINGS_KEYS: &[&str] = &["damage", "op", "p2_b5_44_version", "player"];
const P2_B5_46_ROKUS_MASTERY_KEYS: &[&str] = &["op", "p2_b5_46_version", "player", "scry_amount", "scry_threshold"];
const P2_B5_47_TURTLE_DUCK_KEYS: &[&str] = &["base_power", "keyword", "op", "p2_b5_47_version", "player"];
const P2_B6_11_FLAME_SPILL_KEYS: &[&str] = &["op", "p2_b6_11_version", "player"];
const P2_B6_23_MISTHIOSS_FURY_KEYS: &[&str] = &["op", "p2_b6_23_version", "player"];
const P2_B6_26_COVETOUS_ELEGY_KEYS: &[&str] = &["op", "p2_b6_26_version", "player"];
const P2_B6_33_UGLUK_DIES_KEYS: &[&str] = &["op", "p2_b6_33_version", "player"];
const P2_B6_39_FERTILIDS_FAVOR_KEYS: &[&str] = &["op", "p2_b6_39_version", "player"];
const P2_B6_40_TANDEM_TAKEDOWN_KEYS: &[&str] = &["op", "p2_b6_40_version", "player"];
const P2_B6_47_SOKENZAN_SMELTER_KEYS: &[&str] = &["op", "p2_b6_47_version", "player"];
const P2_B6_49_NOT_FORGOTTEN_KEYS: &[&str] = &["op", "p2_b6_49_version", "player"];
const P2_B6_55_TEST_OF_TALENTS_KEYS: &[&str] = &["op", "p2_b6_55_version", "player"];
const P2_B6_59_KAMIS_FLARE_KEYS: &[&str] = &["op", "p2_b6_59_version", "player"];
const P2_B7_05_AETHER_GUST_KEYS: &[&str] = &["op", "p2_b7_05_version", "player"];
const P2_B7_09_DEMILICH_ATTACK_KEYS: &[&str] = &["op", "p2_b7_09_version", "player"];
const P2_B7_10_EMERGENT_SEQUENCE_KEYS: &[&str] = &["op", "p2_b7_10_version", "player"];
const P2_B7_23_RIDDLE_OF_LIGHTNING_KEYS: &[&str] = &["op", "p2_b7_23_version", "player", "scry_amount"];
const P2_B7_25_FLAMES_OF_THE_RAZE_BOAR_KEYS: &[&str] = &["op", "p2_b7_25_version", "player"];
const P2_B7_28_CAVALCADE_OF_CALAMITY_KEYS: &[&str] = &["op", "p2_b7_28_version", "player"];
const P2_B7_30_GROWTH_CYCLE_KEYS: &[&str] = &["op", "p2_b7_30_version", "player"];
const P2_B7_31_WAKEROOT_ELEMENTAL_KEYS: &[&str] = &["op", "p2_b7_31_version", "player"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_10_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_10_SCHEMA_VERSION}, got {schema_version}"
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
    ExileOrImpulseZoneMove,
    GenericCustomOpcodeLowering,
    StackInteractionOrCounterspell,
    ModalChoiceOrStateShift,
    DamageOrCombatFight,
    ResourceOrLifeDelta,
    CounterManipulation,
    TokenOrCopyCreation,
    LibrarySelectionOrCardAdvantage,
    CombatStateOrDeclaration,
    GraveyardRecursionOrTrigger,
    StatModificationOrKeywordGrant,
}

pub fn classify_w8_bulk_p2_10_op(op: &str) -> Option<SharedMechanicFamily> {
    match op {
        "p2_b1_14_steamboat_attack_process_exiled" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b1_14_steamboat_etb_exile" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b1_25_luck_bobblehead_roll" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b1_w02_breeches_pirate_impulse" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b2_03_counterpoint" => Some(SharedMechanicFamily::StackInteractionOrCounterspell),
        "p2_b2_03_vault_11_chapter_1" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b2_03_vault_11_secret_vote" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b2_06_showstopping_surprise" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b2_15_rassilon_upkeep" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b2_18_master_formed_anew_body_thief" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b2_18_master_gallifrey_make_them_pay" => Some(SharedMechanicFamily::ResourceOrLifeDelta),
        "p2_b2_23_dinosaurs_token" => Some(SharedMechanicFamily::TokenOrCopyCreation),
        "p2_b2_25_wayta_fight" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b2_46_the_five_doctors_search" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b2_53_sierra_combat_damage" => Some(SharedMechanicFamily::DamageOrCombatFight),
        "p2_b3_07_gylwain_etb_role" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_09_harsh_mercy_resolve" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b3_42_bess_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b3_42_bess_etb" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b4_22_ruxa_return_vanilla" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b5_02_all_hallows_eve_exile" => Some(SharedMechanicFamily::ExileOrImpulseZoneMove),
        "p2_b5_02_all_hallows_eve_upkeep" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_08_laan_noonien_singh_security" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_17_scout_the_city_bring_down" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b5_17_scout_the_city_choose_one" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b5_17_scout_the_city_look_around" => Some(SharedMechanicFamily::LibrarySelectionOrCardAdvantage),
        "p2_b5_22_panther_pounce" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_28_grim_reaper_attacks" => Some(SharedMechanicFamily::CounterManipulation),
        "p2_b5_34_too_evil_to_stay_dead" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_34_too_evil_to_stay_dead_keyword" => Some(SharedMechanicFamily::StatModificationOrKeywordGrant),
        "p2_b5_35_wisecrack" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_44_razor_rings" => Some(SharedMechanicFamily::ModalChoiceOrStateShift),
        "p2_b5_46_rokus_mastery" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b5_47_turtle_duck" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_11_flame_spill" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_23_misthioss_fury" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_26_covetous_elegy" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_33_ugluk_dies" => Some(SharedMechanicFamily::GraveyardRecursionOrTrigger),
        "p2_b6_39_fertilids_favor" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_40_tandem_takedown" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_47_sokenzan_smelter" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_49_not_forgotten" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_55_test_of_talents" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b6_59_kamis_flare" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_05_aether_gust" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_09_demilich_attack" => Some(SharedMechanicFamily::CombatStateOrDeclaration),
        "p2_b7_10_emergent_sequence" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_23_riddle_of_lightning" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_25_flames_of_the_raze_boar" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_28_cavalcade_of_calamity" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_30_growth_cycle" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        "p2_b7_31_wakeroot_elemental" => Some(SharedMechanicFamily::GenericCustomOpcodeLowering),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Typed Strict-Schema Spec Structs & Parsers
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114SteamboatAttackProcessExiledSpec {
    pub op: String,
    pub p2_b1_14_version: i64,
}

pub fn parse_p2_b1_14_steamboat_attack_process_exiled_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114SteamboatAttackProcessExiledSpec> {
    let op = "p2_b1_14_steamboat_attack_process_exiled";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B1_14_STEAMBOAT_ATTACK_PROCESS_EXILED_KEYS)?;
    let parsed: P2B114SteamboatAttackProcessExiledSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B114SteamboatEtbExileSpec {
    pub max_per_player: i64,
    pub op: String,
    pub p2_b1_14_version: i64,
}

pub fn parse_p2_b1_14_steamboat_etb_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B114SteamboatEtbExileSpec> {
    let op = "p2_b1_14_steamboat_etb_exile";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B1_14_STEAMBOAT_ETB_EXILE_KEYS)?;
    let parsed: P2B114SteamboatEtbExileSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B125LuckBobbleheadRollSpec {
    pub op: String,
    pub p2_b1_25_version: i64,
}

pub fn parse_p2_b1_25_luck_bobblehead_roll_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B125LuckBobbleheadRollSpec> {
    let op = "p2_b1_25_luck_bobblehead_roll";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B1_25_LUCK_BOBBLEHEAD_ROLL_KEYS)?;
    let parsed: P2B125LuckBobbleheadRollSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W02BreechesPirateImpulseSpec {
    pub op: String,
    pub p2_b1_w02_version: i64,
}

pub fn parse_p2_b1_w02_breeches_pirate_impulse_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B1W02BreechesPirateImpulseSpec> {
    let op = "p2_b1_w02_breeches_pirate_impulse";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B1_W02_BREECHES_PIRATE_IMPULSE_KEYS)?;
    let parsed: P2B1W02BreechesPirateImpulseSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B203CounterpointSpec {
    pub op: String,
    pub p2_b2_03_version: i64,
    pub stack: String,
    pub stage: String,
}

pub fn parse_p2_b2_03_counterpoint_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B203CounterpointSpec> {
    let op = "p2_b2_03_counterpoint";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_03_COUNTERPOINT_KEYS)?;
    let parsed: P2B203CounterpointSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.stack, op, "stack")?;
    require_non_empty(&parsed.stage, op, "stage")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B203Vault11Chapter1Spec {
    pub characteristics: Value,
    pub name: String,
    pub op: String,
    pub p2_b2_03_version: i64,
}

pub fn parse_p2_b2_03_vault_11_chapter_1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B203Vault11Chapter1Spec> {
    let op = "p2_b2_03_vault_11_chapter_1";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_03_VAULT_11_CHAPTER_1_KEYS)?;
    let parsed: P2B203Vault11Chapter1Spec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.name, op, "name")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B203Vault11SecretVoteSpec {
    pub op: String,
    pub p2_b2_03_version: i64,
}

pub fn parse_p2_b2_03_vault_11_secret_vote_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B203Vault11SecretVoteSpec> {
    let op = "p2_b2_03_vault_11_secret_vote";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_03_VAULT_11_SECRET_VOTE_KEYS)?;
    let parsed: P2B203Vault11SecretVoteSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B206ShowstoppingSurpriseSpec {
    pub op: String,
    pub p2_b2_06_version: i64,
    pub target: String,
}

pub fn parse_p2_b2_06_showstopping_surprise_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B206ShowstoppingSurpriseSpec> {
    let op = "p2_b2_06_showstopping_surprise";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_06_SHOWSTOPPING_SURPRISE_KEYS)?;
    let parsed: P2B206ShowstoppingSurpriseSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.target, op, "target")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B215RassilonUpkeepSpec {
    pub count: i64,
    pub life_loss: i64,
    pub op: String,
    pub p2_b2_15_version: i64,
}

pub fn parse_p2_b2_15_rassilon_upkeep_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B215RassilonUpkeepSpec> {
    let op = "p2_b2_15_rassilon_upkeep";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_15_RASSILON_UPKEEP_KEYS)?;
    let parsed: P2B215RassilonUpkeepSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218MasterFormedAnewBodyThiefSpec {
    pub counter: String,
    pub op: String,
    pub optional: bool,
    pub p2_b2_18_version: i64,
}

pub fn parse_p2_b2_18_master_formed_anew_body_thief_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218MasterFormedAnewBodyThiefSpec> {
    let op = "p2_b2_18_master_formed_anew_body_thief";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_18_MASTER_FORMED_ANEW_BODY_THIEF_KEYS)?;
    let parsed: P2B218MasterFormedAnewBodyThiefSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.counter, op, "counter")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B218MasterGallifreyMakeThemPaySpec {
    pub life_loss: i64,
    pub op: String,
    pub optional: bool,
    pub p2_b2_18_version: i64,
}

pub fn parse_p2_b2_18_master_gallifrey_make_them_pay_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B218MasterGallifreyMakeThemPaySpec> {
    let op = "p2_b2_18_master_gallifrey_make_them_pay";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_18_MASTER_GALLIFREY_MAKE_THEM_PAY_KEYS)?;
    let parsed: P2B218MasterGallifreyMakeThemPaySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B223DinosaursTokenSpec {
    pub characteristics: Value,
    pub name: String,
    pub op: String,
    pub p2_b2_23_version: i64,
    pub quantity: i64,
}

pub fn parse_p2_b2_23_dinosaurs_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B223DinosaursTokenSpec> {
    let op = "p2_b2_23_dinosaurs_token";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_23_DINOSAURS_TOKEN_KEYS)?;
    let parsed: P2B223DinosaursTokenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.name, op, "name")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B225WaytaFightSpec {
    pub op: String,
    pub p2_b2_25_version: i64,
    pub player: String,
}

pub fn parse_p2_b2_25_wayta_fight_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B225WaytaFightSpec> {
    let op = "p2_b2_25_wayta_fight";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_25_WAYTA_FIGHT_KEYS)?;
    let parsed: P2B225WaytaFightSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B246TheFiveDoctorsSearchSpec {
    pub max_cards: i64,
    pub op: String,
    pub p2_b2_45_version: i64,
    pub player: String,
    pub required_subtype: String,
}

pub fn parse_p2_b2_46_the_five_doctors_search_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B246TheFiveDoctorsSearchSpec> {
    let op = "p2_b2_46_the_five_doctors_search";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_46_THE_FIVE_DOCTORS_SEARCH_KEYS)?;
    let parsed: P2B246TheFiveDoctorsSearchSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    require_non_empty(&parsed.required_subtype, op, "required_subtype")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B253SierraCombatDamageSpec {
    pub op: String,
    pub p2_b2_53_version: i64,
}

pub fn parse_p2_b2_53_sierra_combat_damage_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B253SierraCombatDamageSpec> {
    let op = "p2_b2_53_sierra_combat_damage";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B2_53_SIERRA_COMBAT_DAMAGE_KEYS)?;
    let parsed: P2B253SierraCombatDamageSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B307GylwainEtbRoleSpec {
    pub op: String,
    pub p2_b3_07_version: i64,
}

pub fn parse_p2_b3_07_gylwain_etb_role_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B307GylwainEtbRoleSpec> {
    let op = "p2_b3_07_gylwain_etb_role";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B3_07_GYLWAIN_ETB_ROLE_KEYS)?;
    let parsed: P2B307GylwainEtbRoleSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B309HarshMercyResolveSpec {
    pub op: String,
    pub p2_b3_09_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_09_harsh_mercy_resolve_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B309HarshMercyResolveSpec> {
    let op = "p2_b3_09_harsh_mercy_resolve";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B3_09_HARSH_MERCY_RESOLVE_KEYS)?;
    let parsed: P2B309HarshMercyResolveSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B342BessAttackSpec {
    pub op: String,
    pub p2_b3_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_42_bess_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B342BessAttackSpec> {
    let op = "p2_b3_42_bess_attack";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B3_42_BESS_ATTACK_KEYS)?;
    let parsed: P2B342BessAttackSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B342BessEtbSpec {
    pub op: String,
    pub p2_b3_42_version: i64,
    pub player: String,
}

pub fn parse_p2_b3_42_bess_etb_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B342BessEtbSpec> {
    let op = "p2_b3_42_bess_etb";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B3_42_BESS_ETB_KEYS)?;
    let parsed: P2B342BessEtbSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B422RuxaReturnVanillaSpec {
    pub op: String,
    pub p2_b4_22_version: i64,
    pub player: String,
}

pub fn parse_p2_b4_22_ruxa_return_vanilla_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B422RuxaReturnVanillaSpec> {
    let op = "p2_b4_22_ruxa_return_vanilla";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B4_22_RUXA_RETURN_VANILLA_KEYS)?;
    let parsed: P2B422RuxaReturnVanillaSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B502AllHallowsEveExileSpec {
    pub op: String,
    pub p2_b5_02_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_02_all_hallows_eve_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B502AllHallowsEveExileSpec> {
    let op = "p2_b5_02_all_hallows_eve_exile";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_02_ALL_HALLOWS_EVE_EXILE_KEYS)?;
    let parsed: P2B502AllHallowsEveExileSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B502AllHallowsEveUpkeepSpec {
    pub op: String,
    pub p2_b5_02_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_02_all_hallows_eve_upkeep_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B502AllHallowsEveUpkeepSpec> {
    let op = "p2_b5_02_all_hallows_eve_upkeep";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_02_ALL_HALLOWS_EVE_UPKEEP_KEYS)?;
    let parsed: P2B502AllHallowsEveUpkeepSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B508LaanNoonienSinghSecuritySpec {
    pub op: String,
    pub p2_b5_08_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_08_laan_noonien_singh_security_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B508LaanNoonienSinghSecuritySpec> {
    let op = "p2_b5_08_laan_noonien_singh_security";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_08_LAAN_NOONIEN_SINGH_SECURITY_KEYS)?;
    let parsed: P2B508LaanNoonienSinghSecuritySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B517ScoutTheCityBringDownSpec {
    pub op: String,
    pub p2_b5_17_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_17_scout_the_city_bring_down_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B517ScoutTheCityBringDownSpec> {
    let op = "p2_b5_17_scout_the_city_bring_down";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_17_SCOUT_THE_CITY_BRING_DOWN_KEYS)?;
    let parsed: P2B517ScoutTheCityBringDownSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B517ScoutTheCityChooseOneSpec {
    pub modes: Value,
    pub op: String,
    pub p2_b5_17_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_17_scout_the_city_choose_one_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B517ScoutTheCityChooseOneSpec> {
    let op = "p2_b5_17_scout_the_city_choose_one";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_17_SCOUT_THE_CITY_CHOOSE_ONE_KEYS)?;
    let parsed: P2B517ScoutTheCityChooseOneSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B517ScoutTheCityLookAroundSpec {
    pub op: String,
    pub p2_b5_17_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_17_scout_the_city_look_around_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B517ScoutTheCityLookAroundSpec> {
    let op = "p2_b5_17_scout_the_city_look_around";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_17_SCOUT_THE_CITY_LOOK_AROUND_KEYS)?;
    let parsed: P2B517ScoutTheCityLookAroundSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B522PantherPounceSpec {
    pub op: String,
    pub p2_b5_22_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_22_panther_pounce_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B522PantherPounceSpec> {
    let op = "p2_b5_22_panther_pounce";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_22_PANTHER_POUNCE_KEYS)?;
    let parsed: P2B522PantherPounceSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B528GrimReaperAttacksSpec {
    pub counter: String,
    pub mana_cost: String,
    pub op: String,
    pub p2_b5_28_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_28_grim_reaper_attacks_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B528GrimReaperAttacksSpec> {
    let op = "p2_b5_28_grim_reaper_attacks";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_28_GRIM_REAPER_ATTACKS_KEYS)?;
    let parsed: P2B528GrimReaperAttacksSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.counter, op, "counter")?;
    require_non_empty(&parsed.mana_cost, op, "mana_cost")?;
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B534TooEvilToStayDeadSpec {
    pub op: String,
    pub p2_b5_34_version: i64,
    pub player: String,
    pub threshold: i64,
}

pub fn parse_p2_b5_34_too_evil_to_stay_dead_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B534TooEvilToStayDeadSpec> {
    let op = "p2_b5_34_too_evil_to_stay_dead";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_34_TOO_EVIL_TO_STAY_DEAD_KEYS)?;
    let parsed: P2B534TooEvilToStayDeadSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B534TooEvilToStayDeadKeywordSpec {
    pub op: String,
    pub p2_b5_34_version: i64,
    pub player: String,
    pub threshold: i64,
}

pub fn parse_p2_b5_34_too_evil_to_stay_dead_keyword_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B534TooEvilToStayDeadKeywordSpec> {
    let op = "p2_b5_34_too_evil_to_stay_dead_keyword";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_34_TOO_EVIL_TO_STAY_DEAD_KEYWORD_KEYS)?;
    let parsed: P2B534TooEvilToStayDeadKeywordSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B535WisecrackSpec {
    pub op: String,
    pub p2_b5_35_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_35_wisecrack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B535WisecrackSpec> {
    let op = "p2_b5_35_wisecrack";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_35_WISECRACK_KEYS)?;
    let parsed: P2B535WisecrackSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B544RazorRingsSpec {
    pub damage: i64,
    pub op: String,
    pub p2_b5_44_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_44_razor_rings_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B544RazorRingsSpec> {
    let op = "p2_b5_44_razor_rings";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_44_RAZOR_RINGS_KEYS)?;
    let parsed: P2B544RazorRingsSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B546RokusMasterySpec {
    pub op: String,
    pub p2_b5_46_version: i64,
    pub player: String,
    pub scry_amount: i64,
    pub scry_threshold: i64,
}

pub fn parse_p2_b5_46_rokus_mastery_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B546RokusMasterySpec> {
    let op = "p2_b5_46_rokus_mastery";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_46_ROKUS_MASTERY_KEYS)?;
    let parsed: P2B546RokusMasterySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B547TurtleDuckSpec {
    pub base_power: i64,
    pub keyword: String,
    pub op: String,
    pub p2_b5_47_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_47_turtle_duck_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B547TurtleDuckSpec> {
    let op = "p2_b5_47_turtle_duck";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B5_47_TURTLE_DUCK_KEYS)?;
    let parsed: P2B547TurtleDuckSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.keyword, op, "keyword")?;
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B611FlameSpillSpec {
    pub op: String,
    pub p2_b6_11_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_11_flame_spill_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B611FlameSpillSpec> {
    let op = "p2_b6_11_flame_spill";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_11_FLAME_SPILL_KEYS)?;
    let parsed: P2B611FlameSpillSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B623MisthiossFurySpec {
    pub op: String,
    pub p2_b6_23_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_23_misthioss_fury_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B623MisthiossFurySpec> {
    let op = "p2_b6_23_misthioss_fury";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_23_MISTHIOSS_FURY_KEYS)?;
    let parsed: P2B623MisthiossFurySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B626CovetousElegySpec {
    pub op: String,
    pub p2_b6_26_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_26_covetous_elegy_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B626CovetousElegySpec> {
    let op = "p2_b6_26_covetous_elegy";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_26_COVETOUS_ELEGY_KEYS)?;
    let parsed: P2B626CovetousElegySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B633UglukDiesSpec {
    pub op: String,
    pub p2_b6_33_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_33_ugluk_dies_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B633UglukDiesSpec> {
    let op = "p2_b6_33_ugluk_dies";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_33_UGLUK_DIES_KEYS)?;
    let parsed: P2B633UglukDiesSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B639FertilidsFavorSpec {
    pub op: String,
    pub p2_b6_39_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_39_fertilids_favor_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B639FertilidsFavorSpec> {
    let op = "p2_b6_39_fertilids_favor";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_39_FERTILIDS_FAVOR_KEYS)?;
    let parsed: P2B639FertilidsFavorSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B640TandemTakedownSpec {
    pub op: String,
    pub p2_b6_40_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_40_tandem_takedown_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B640TandemTakedownSpec> {
    let op = "p2_b6_40_tandem_takedown";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_40_TANDEM_TAKEDOWN_KEYS)?;
    let parsed: P2B640TandemTakedownSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B647SokenzanSmelterSpec {
    pub op: String,
    pub p2_b6_47_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_47_sokenzan_smelter_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B647SokenzanSmelterSpec> {
    let op = "p2_b6_47_sokenzan_smelter";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_47_SOKENZAN_SMELTER_KEYS)?;
    let parsed: P2B647SokenzanSmelterSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B649NotForgottenSpec {
    pub op: String,
    pub p2_b6_49_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_49_not_forgotten_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B649NotForgottenSpec> {
    let op = "p2_b6_49_not_forgotten";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_49_NOT_FORGOTTEN_KEYS)?;
    let parsed: P2B649NotForgottenSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B655TestOfTalentsSpec {
    pub op: String,
    pub p2_b6_55_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_55_test_of_talents_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B655TestOfTalentsSpec> {
    let op = "p2_b6_55_test_of_talents";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_55_TEST_OF_TALENTS_KEYS)?;
    let parsed: P2B655TestOfTalentsSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B659KamisFlareSpec {
    pub op: String,
    pub p2_b6_59_version: i64,
    pub player: String,
}

pub fn parse_p2_b6_59_kamis_flare_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B659KamisFlareSpec> {
    let op = "p2_b6_59_kamis_flare";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B6_59_KAMIS_FLARE_KEYS)?;
    let parsed: P2B659KamisFlareSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B705AetherGustSpec {
    pub op: String,
    pub p2_b7_05_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_05_aether_gust_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B705AetherGustSpec> {
    let op = "p2_b7_05_aether_gust";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_05_AETHER_GUST_KEYS)?;
    let parsed: P2B705AetherGustSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B709DemilichAttackSpec {
    pub op: String,
    pub p2_b7_09_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_09_demilich_attack_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B709DemilichAttackSpec> {
    let op = "p2_b7_09_demilich_attack";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_09_DEMILICH_ATTACK_KEYS)?;
    let parsed: P2B709DemilichAttackSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B710EmergentSequenceSpec {
    pub op: String,
    pub p2_b7_10_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_10_emergent_sequence_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B710EmergentSequenceSpec> {
    let op = "p2_b7_10_emergent_sequence";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_10_EMERGENT_SEQUENCE_KEYS)?;
    let parsed: P2B710EmergentSequenceSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B723RiddleOfLightningSpec {
    pub op: String,
    pub p2_b7_23_version: i64,
    pub player: String,
    pub scry_amount: i64,
}

pub fn parse_p2_b7_23_riddle_of_lightning_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B723RiddleOfLightningSpec> {
    let op = "p2_b7_23_riddle_of_lightning";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_23_RIDDLE_OF_LIGHTNING_KEYS)?;
    let parsed: P2B723RiddleOfLightningSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B725FlamesOfTheRazeBoarSpec {
    pub op: String,
    pub p2_b7_25_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_25_flames_of_the_raze_boar_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B725FlamesOfTheRazeBoarSpec> {
    let op = "p2_b7_25_flames_of_the_raze_boar";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_25_FLAMES_OF_THE_RAZE_BOAR_KEYS)?;
    let parsed: P2B725FlamesOfTheRazeBoarSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B728CavalcadeOfCalamitySpec {
    pub op: String,
    pub p2_b7_28_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_28_cavalcade_of_calamity_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B728CavalcadeOfCalamitySpec> {
    let op = "p2_b7_28_cavalcade_of_calamity";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_28_CAVALCADE_OF_CALAMITY_KEYS)?;
    let parsed: P2B728CavalcadeOfCalamitySpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B730GrowthCycleSpec {
    pub op: String,
    pub p2_b7_30_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_30_growth_cycle_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B730GrowthCycleSpec> {
    let op = "p2_b7_30_growth_cycle";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_30_GROWTH_CYCLE_KEYS)?;
    let parsed: P2B730GrowthCycleSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B731WakerootElementalSpec {
    pub op: String,
    pub p2_b7_31_version: i64,
    pub player: String,
}

pub fn parse_p2_b7_31_wakeroot_elemental_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<P2B731WakerootElementalSpec> {
    let op = "p2_b7_31_wakeroot_elemental";
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, P2_B7_31_WAKEROOT_ELEMENTAL_KEYS)?;
    let parsed: P2B731WakerootElementalSpec = serde_json::from_value(node.clone())
        .map_err(|err| LoweringError::native(format!("invalid `{op}` spec: {err}")))?;
    if parsed.op != op {
        return Err(LoweringError::native(format!(
            "expected op `{op}`, got `{}`", parsed.op
        )));
    }
    require_non_empty(&parsed.player, op, "player")?;
    Ok(parsed)
}

// ---------------------------------------------------------------------------
// Unified Module Spec Dispatch
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum W8BulkP210Spec {
    P2B114SteamboatAttackProcessExiled(P2B114SteamboatAttackProcessExiledSpec),
    P2B114SteamboatEtbExile(P2B114SteamboatEtbExileSpec),
    P2B125LuckBobbleheadRoll(P2B125LuckBobbleheadRollSpec),
    P2B1W02BreechesPirateImpulse(P2B1W02BreechesPirateImpulseSpec),
    P2B203Counterpoint(P2B203CounterpointSpec),
    P2B203Vault11Chapter1(P2B203Vault11Chapter1Spec),
    P2B203Vault11SecretVote(P2B203Vault11SecretVoteSpec),
    P2B206ShowstoppingSurprise(P2B206ShowstoppingSurpriseSpec),
    P2B215RassilonUpkeep(P2B215RassilonUpkeepSpec),
    P2B218MasterFormedAnewBodyThief(P2B218MasterFormedAnewBodyThiefSpec),
    P2B218MasterGallifreyMakeThemPay(P2B218MasterGallifreyMakeThemPaySpec),
    P2B223DinosaursToken(P2B223DinosaursTokenSpec),
    P2B225WaytaFight(P2B225WaytaFightSpec),
    P2B246TheFiveDoctorsSearch(P2B246TheFiveDoctorsSearchSpec),
    P2B253SierraCombatDamage(P2B253SierraCombatDamageSpec),
    P2B307GylwainEtbRole(P2B307GylwainEtbRoleSpec),
    P2B309HarshMercyResolve(P2B309HarshMercyResolveSpec),
    P2B342BessAttack(P2B342BessAttackSpec),
    P2B342BessEtb(P2B342BessEtbSpec),
    P2B422RuxaReturnVanilla(P2B422RuxaReturnVanillaSpec),
    P2B502AllHallowsEveExile(P2B502AllHallowsEveExileSpec),
    P2B502AllHallowsEveUpkeep(P2B502AllHallowsEveUpkeepSpec),
    P2B508LaanNoonienSinghSecurity(P2B508LaanNoonienSinghSecuritySpec),
    P2B517ScoutTheCityBringDown(P2B517ScoutTheCityBringDownSpec),
    P2B517ScoutTheCityChooseOne(P2B517ScoutTheCityChooseOneSpec),
    P2B517ScoutTheCityLookAround(P2B517ScoutTheCityLookAroundSpec),
    P2B522PantherPounce(P2B522PantherPounceSpec),
    P2B528GrimReaperAttacks(P2B528GrimReaperAttacksSpec),
    P2B534TooEvilToStayDead(P2B534TooEvilToStayDeadSpec),
    P2B534TooEvilToStayDeadKeyword(P2B534TooEvilToStayDeadKeywordSpec),
    P2B535Wisecrack(P2B535WisecrackSpec),
    P2B544RazorRings(P2B544RazorRingsSpec),
    P2B546RokusMastery(P2B546RokusMasterySpec),
    P2B547TurtleDuck(P2B547TurtleDuckSpec),
    P2B611FlameSpill(P2B611FlameSpillSpec),
    P2B623MisthiossFury(P2B623MisthiossFurySpec),
    P2B626CovetousElegy(P2B626CovetousElegySpec),
    P2B633UglukDies(P2B633UglukDiesSpec),
    P2B639FertilidsFavor(P2B639FertilidsFavorSpec),
    P2B640TandemTakedown(P2B640TandemTakedownSpec),
    P2B647SokenzanSmelter(P2B647SokenzanSmelterSpec),
    P2B649NotForgotten(P2B649NotForgottenSpec),
    P2B655TestOfTalents(P2B655TestOfTalentsSpec),
    P2B659KamisFlare(P2B659KamisFlareSpec),
    P2B705AetherGust(P2B705AetherGustSpec),
    P2B709DemilichAttack(P2B709DemilichAttackSpec),
    P2B710EmergentSequence(P2B710EmergentSequenceSpec),
    P2B723RiddleOfLightning(P2B723RiddleOfLightningSpec),
    P2B725FlamesOfTheRazeBoar(P2B725FlamesOfTheRazeBoarSpec),
    P2B728CavalcadeOfCalamity(P2B728CavalcadeOfCalamitySpec),
    P2B730GrowthCycle(P2B730GrowthCycleSpec),
    P2B731WakerootElemental(P2B731WakerootElementalSpec),
}

impl W8BulkP210Spec {
    pub fn op_name(&self) -> &str {
        match self {
            Self::P2B114SteamboatAttackProcessExiled(spec) => &spec.op,
            Self::P2B114SteamboatEtbExile(spec) => &spec.op,
            Self::P2B125LuckBobbleheadRoll(spec) => &spec.op,
            Self::P2B1W02BreechesPirateImpulse(spec) => &spec.op,
            Self::P2B203Counterpoint(spec) => &spec.op,
            Self::P2B203Vault11Chapter1(spec) => &spec.op,
            Self::P2B203Vault11SecretVote(spec) => &spec.op,
            Self::P2B206ShowstoppingSurprise(spec) => &spec.op,
            Self::P2B215RassilonUpkeep(spec) => &spec.op,
            Self::P2B218MasterFormedAnewBodyThief(spec) => &spec.op,
            Self::P2B218MasterGallifreyMakeThemPay(spec) => &spec.op,
            Self::P2B223DinosaursToken(spec) => &spec.op,
            Self::P2B225WaytaFight(spec) => &spec.op,
            Self::P2B246TheFiveDoctorsSearch(spec) => &spec.op,
            Self::P2B253SierraCombatDamage(spec) => &spec.op,
            Self::P2B307GylwainEtbRole(spec) => &spec.op,
            Self::P2B309HarshMercyResolve(spec) => &spec.op,
            Self::P2B342BessAttack(spec) => &spec.op,
            Self::P2B342BessEtb(spec) => &spec.op,
            Self::P2B422RuxaReturnVanilla(spec) => &spec.op,
            Self::P2B502AllHallowsEveExile(spec) => &spec.op,
            Self::P2B502AllHallowsEveUpkeep(spec) => &spec.op,
            Self::P2B508LaanNoonienSinghSecurity(spec) => &spec.op,
            Self::P2B517ScoutTheCityBringDown(spec) => &spec.op,
            Self::P2B517ScoutTheCityChooseOne(spec) => &spec.op,
            Self::P2B517ScoutTheCityLookAround(spec) => &spec.op,
            Self::P2B522PantherPounce(spec) => &spec.op,
            Self::P2B528GrimReaperAttacks(spec) => &spec.op,
            Self::P2B534TooEvilToStayDead(spec) => &spec.op,
            Self::P2B534TooEvilToStayDeadKeyword(spec) => &spec.op,
            Self::P2B535Wisecrack(spec) => &spec.op,
            Self::P2B544RazorRings(spec) => &spec.op,
            Self::P2B546RokusMastery(spec) => &spec.op,
            Self::P2B547TurtleDuck(spec) => &spec.op,
            Self::P2B611FlameSpill(spec) => &spec.op,
            Self::P2B623MisthiossFury(spec) => &spec.op,
            Self::P2B626CovetousElegy(spec) => &spec.op,
            Self::P2B633UglukDies(spec) => &spec.op,
            Self::P2B639FertilidsFavor(spec) => &spec.op,
            Self::P2B640TandemTakedown(spec) => &spec.op,
            Self::P2B647SokenzanSmelter(spec) => &spec.op,
            Self::P2B649NotForgotten(spec) => &spec.op,
            Self::P2B655TestOfTalents(spec) => &spec.op,
            Self::P2B659KamisFlare(spec) => &spec.op,
            Self::P2B705AetherGust(spec) => &spec.op,
            Self::P2B709DemilichAttack(spec) => &spec.op,
            Self::P2B710EmergentSequence(spec) => &spec.op,
            Self::P2B723RiddleOfLightning(spec) => &spec.op,
            Self::P2B725FlamesOfTheRazeBoar(spec) => &spec.op,
            Self::P2B728CavalcadeOfCalamity(spec) => &spec.op,
            Self::P2B730GrowthCycle(spec) => &spec.op,
            Self::P2B731WakerootElemental(spec) => &spec.op,
        }
    }

    pub fn shared_mechanic_family(&self) -> SharedMechanicFamily {
        match self {
            Self::P2B114SteamboatAttackProcessExiled(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B114SteamboatEtbExile(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B125LuckBobbleheadRoll(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B1W02BreechesPirateImpulse(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B203Counterpoint(_) => SharedMechanicFamily::StackInteractionOrCounterspell,
            Self::P2B203Vault11Chapter1(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B203Vault11SecretVote(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B206ShowstoppingSurprise(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B215RassilonUpkeep(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B218MasterFormedAnewBodyThief(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B218MasterGallifreyMakeThemPay(_) => SharedMechanicFamily::ResourceOrLifeDelta,
            Self::P2B223DinosaursToken(_) => SharedMechanicFamily::TokenOrCopyCreation,
            Self::P2B225WaytaFight(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B246TheFiveDoctorsSearch(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B253SierraCombatDamage(_) => SharedMechanicFamily::DamageOrCombatFight,
            Self::P2B307GylwainEtbRole(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B309HarshMercyResolve(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B342BessAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B342BessEtb(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B422RuxaReturnVanilla(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B502AllHallowsEveExile(_) => SharedMechanicFamily::ExileOrImpulseZoneMove,
            Self::P2B502AllHallowsEveUpkeep(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B508LaanNoonienSinghSecurity(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B517ScoutTheCityBringDown(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B517ScoutTheCityChooseOne(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B517ScoutTheCityLookAround(_) => SharedMechanicFamily::LibrarySelectionOrCardAdvantage,
            Self::P2B522PantherPounce(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B528GrimReaperAttacks(_) => SharedMechanicFamily::CounterManipulation,
            Self::P2B534TooEvilToStayDead(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B534TooEvilToStayDeadKeyword(_) => SharedMechanicFamily::StatModificationOrKeywordGrant,
            Self::P2B535Wisecrack(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B544RazorRings(_) => SharedMechanicFamily::ModalChoiceOrStateShift,
            Self::P2B546RokusMastery(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B547TurtleDuck(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B611FlameSpill(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B623MisthiossFury(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B626CovetousElegy(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B633UglukDies(_) => SharedMechanicFamily::GraveyardRecursionOrTrigger,
            Self::P2B639FertilidsFavor(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B640TandemTakedown(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B647SokenzanSmelter(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B649NotForgotten(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B655TestOfTalents(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B659KamisFlare(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B705AetherGust(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B709DemilichAttack(_) => SharedMechanicFamily::CombatStateOrDeclaration,
            Self::P2B710EmergentSequence(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B723RiddleOfLightning(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B725FlamesOfTheRazeBoar(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B728CavalcadeOfCalamity(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B730GrowthCycle(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
            Self::P2B731WakerootElemental(_) => SharedMechanicFamily::GenericCustomOpcodeLowering,
        }
    }
}

pub fn parse_w8_bulk_p2_10_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<W8BulkP210Spec> {
    let op = node
        .as_object()
        .and_then(|map| map.get("op"))
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("legacy op node missing string `op` field"))?;
    ensure_schema_v6(schema_version, op)?;
    match op {
        "p2_b1_14_steamboat_attack_process_exiled" => Ok(W8BulkP210Spec::P2B114SteamboatAttackProcessExiled(parse_p2_b1_14_steamboat_attack_process_exiled_spec(schema_version, node)?)),
        "p2_b1_14_steamboat_etb_exile" => Ok(W8BulkP210Spec::P2B114SteamboatEtbExile(parse_p2_b1_14_steamboat_etb_exile_spec(schema_version, node)?)),
        "p2_b1_25_luck_bobblehead_roll" => Ok(W8BulkP210Spec::P2B125LuckBobbleheadRoll(parse_p2_b1_25_luck_bobblehead_roll_spec(schema_version, node)?)),
        "p2_b1_w02_breeches_pirate_impulse" => Ok(W8BulkP210Spec::P2B1W02BreechesPirateImpulse(parse_p2_b1_w02_breeches_pirate_impulse_spec(schema_version, node)?)),
        "p2_b2_03_counterpoint" => Ok(W8BulkP210Spec::P2B203Counterpoint(parse_p2_b2_03_counterpoint_spec(schema_version, node)?)),
        "p2_b2_03_vault_11_chapter_1" => Ok(W8BulkP210Spec::P2B203Vault11Chapter1(parse_p2_b2_03_vault_11_chapter_1_spec(schema_version, node)?)),
        "p2_b2_03_vault_11_secret_vote" => Ok(W8BulkP210Spec::P2B203Vault11SecretVote(parse_p2_b2_03_vault_11_secret_vote_spec(schema_version, node)?)),
        "p2_b2_06_showstopping_surprise" => Ok(W8BulkP210Spec::P2B206ShowstoppingSurprise(parse_p2_b2_06_showstopping_surprise_spec(schema_version, node)?)),
        "p2_b2_15_rassilon_upkeep" => Ok(W8BulkP210Spec::P2B215RassilonUpkeep(parse_p2_b2_15_rassilon_upkeep_spec(schema_version, node)?)),
        "p2_b2_18_master_formed_anew_body_thief" => Ok(W8BulkP210Spec::P2B218MasterFormedAnewBodyThief(parse_p2_b2_18_master_formed_anew_body_thief_spec(schema_version, node)?)),
        "p2_b2_18_master_gallifrey_make_them_pay" => Ok(W8BulkP210Spec::P2B218MasterGallifreyMakeThemPay(parse_p2_b2_18_master_gallifrey_make_them_pay_spec(schema_version, node)?)),
        "p2_b2_23_dinosaurs_token" => Ok(W8BulkP210Spec::P2B223DinosaursToken(parse_p2_b2_23_dinosaurs_token_spec(schema_version, node)?)),
        "p2_b2_25_wayta_fight" => Ok(W8BulkP210Spec::P2B225WaytaFight(parse_p2_b2_25_wayta_fight_spec(schema_version, node)?)),
        "p2_b2_46_the_five_doctors_search" => Ok(W8BulkP210Spec::P2B246TheFiveDoctorsSearch(parse_p2_b2_46_the_five_doctors_search_spec(schema_version, node)?)),
        "p2_b2_53_sierra_combat_damage" => Ok(W8BulkP210Spec::P2B253SierraCombatDamage(parse_p2_b2_53_sierra_combat_damage_spec(schema_version, node)?)),
        "p2_b3_07_gylwain_etb_role" => Ok(W8BulkP210Spec::P2B307GylwainEtbRole(parse_p2_b3_07_gylwain_etb_role_spec(schema_version, node)?)),
        "p2_b3_09_harsh_mercy_resolve" => Ok(W8BulkP210Spec::P2B309HarshMercyResolve(parse_p2_b3_09_harsh_mercy_resolve_spec(schema_version, node)?)),
        "p2_b3_42_bess_attack" => Ok(W8BulkP210Spec::P2B342BessAttack(parse_p2_b3_42_bess_attack_spec(schema_version, node)?)),
        "p2_b3_42_bess_etb" => Ok(W8BulkP210Spec::P2B342BessEtb(parse_p2_b3_42_bess_etb_spec(schema_version, node)?)),
        "p2_b4_22_ruxa_return_vanilla" => Ok(W8BulkP210Spec::P2B422RuxaReturnVanilla(parse_p2_b4_22_ruxa_return_vanilla_spec(schema_version, node)?)),
        "p2_b5_02_all_hallows_eve_exile" => Ok(W8BulkP210Spec::P2B502AllHallowsEveExile(parse_p2_b5_02_all_hallows_eve_exile_spec(schema_version, node)?)),
        "p2_b5_02_all_hallows_eve_upkeep" => Ok(W8BulkP210Spec::P2B502AllHallowsEveUpkeep(parse_p2_b5_02_all_hallows_eve_upkeep_spec(schema_version, node)?)),
        "p2_b5_08_laan_noonien_singh_security" => Ok(W8BulkP210Spec::P2B508LaanNoonienSinghSecurity(parse_p2_b5_08_laan_noonien_singh_security_spec(schema_version, node)?)),
        "p2_b5_17_scout_the_city_bring_down" => Ok(W8BulkP210Spec::P2B517ScoutTheCityBringDown(parse_p2_b5_17_scout_the_city_bring_down_spec(schema_version, node)?)),
        "p2_b5_17_scout_the_city_choose_one" => Ok(W8BulkP210Spec::P2B517ScoutTheCityChooseOne(parse_p2_b5_17_scout_the_city_choose_one_spec(schema_version, node)?)),
        "p2_b5_17_scout_the_city_look_around" => Ok(W8BulkP210Spec::P2B517ScoutTheCityLookAround(parse_p2_b5_17_scout_the_city_look_around_spec(schema_version, node)?)),
        "p2_b5_22_panther_pounce" => Ok(W8BulkP210Spec::P2B522PantherPounce(parse_p2_b5_22_panther_pounce_spec(schema_version, node)?)),
        "p2_b5_28_grim_reaper_attacks" => Ok(W8BulkP210Spec::P2B528GrimReaperAttacks(parse_p2_b5_28_grim_reaper_attacks_spec(schema_version, node)?)),
        "p2_b5_34_too_evil_to_stay_dead" => Ok(W8BulkP210Spec::P2B534TooEvilToStayDead(parse_p2_b5_34_too_evil_to_stay_dead_spec(schema_version, node)?)),
        "p2_b5_34_too_evil_to_stay_dead_keyword" => Ok(W8BulkP210Spec::P2B534TooEvilToStayDeadKeyword(parse_p2_b5_34_too_evil_to_stay_dead_keyword_spec(schema_version, node)?)),
        "p2_b5_35_wisecrack" => Ok(W8BulkP210Spec::P2B535Wisecrack(parse_p2_b5_35_wisecrack_spec(schema_version, node)?)),
        "p2_b5_44_razor_rings" => Ok(W8BulkP210Spec::P2B544RazorRings(parse_p2_b5_44_razor_rings_spec(schema_version, node)?)),
        "p2_b5_46_rokus_mastery" => Ok(W8BulkP210Spec::P2B546RokusMastery(parse_p2_b5_46_rokus_mastery_spec(schema_version, node)?)),
        "p2_b5_47_turtle_duck" => Ok(W8BulkP210Spec::P2B547TurtleDuck(parse_p2_b5_47_turtle_duck_spec(schema_version, node)?)),
        "p2_b6_11_flame_spill" => Ok(W8BulkP210Spec::P2B611FlameSpill(parse_p2_b6_11_flame_spill_spec(schema_version, node)?)),
        "p2_b6_23_misthioss_fury" => Ok(W8BulkP210Spec::P2B623MisthiossFury(parse_p2_b6_23_misthioss_fury_spec(schema_version, node)?)),
        "p2_b6_26_covetous_elegy" => Ok(W8BulkP210Spec::P2B626CovetousElegy(parse_p2_b6_26_covetous_elegy_spec(schema_version, node)?)),
        "p2_b6_33_ugluk_dies" => Ok(W8BulkP210Spec::P2B633UglukDies(parse_p2_b6_33_ugluk_dies_spec(schema_version, node)?)),
        "p2_b6_39_fertilids_favor" => Ok(W8BulkP210Spec::P2B639FertilidsFavor(parse_p2_b6_39_fertilids_favor_spec(schema_version, node)?)),
        "p2_b6_40_tandem_takedown" => Ok(W8BulkP210Spec::P2B640TandemTakedown(parse_p2_b6_40_tandem_takedown_spec(schema_version, node)?)),
        "p2_b6_47_sokenzan_smelter" => Ok(W8BulkP210Spec::P2B647SokenzanSmelter(parse_p2_b6_47_sokenzan_smelter_spec(schema_version, node)?)),
        "p2_b6_49_not_forgotten" => Ok(W8BulkP210Spec::P2B649NotForgotten(parse_p2_b6_49_not_forgotten_spec(schema_version, node)?)),
        "p2_b6_55_test_of_talents" => Ok(W8BulkP210Spec::P2B655TestOfTalents(parse_p2_b6_55_test_of_talents_spec(schema_version, node)?)),
        "p2_b6_59_kamis_flare" => Ok(W8BulkP210Spec::P2B659KamisFlare(parse_p2_b6_59_kamis_flare_spec(schema_version, node)?)),
        "p2_b7_05_aether_gust" => Ok(W8BulkP210Spec::P2B705AetherGust(parse_p2_b7_05_aether_gust_spec(schema_version, node)?)),
        "p2_b7_09_demilich_attack" => Ok(W8BulkP210Spec::P2B709DemilichAttack(parse_p2_b7_09_demilich_attack_spec(schema_version, node)?)),
        "p2_b7_10_emergent_sequence" => Ok(W8BulkP210Spec::P2B710EmergentSequence(parse_p2_b7_10_emergent_sequence_spec(schema_version, node)?)),
        "p2_b7_23_riddle_of_lightning" => Ok(W8BulkP210Spec::P2B723RiddleOfLightning(parse_p2_b7_23_riddle_of_lightning_spec(schema_version, node)?)),
        "p2_b7_25_flames_of_the_raze_boar" => Ok(W8BulkP210Spec::P2B725FlamesOfTheRazeBoar(parse_p2_b7_25_flames_of_the_raze_boar_spec(schema_version, node)?)),
        "p2_b7_28_cavalcade_of_calamity" => Ok(W8BulkP210Spec::P2B728CavalcadeOfCalamity(parse_p2_b7_28_cavalcade_of_calamity_spec(schema_version, node)?)),
        "p2_b7_30_growth_cycle" => Ok(W8BulkP210Spec::P2B730GrowthCycle(parse_p2_b7_30_growth_cycle_spec(schema_version, node)?)),
        "p2_b7_31_wakeroot_elemental" => Ok(W8BulkP210Spec::P2B731WakerootElemental(parse_p2_b7_31_wakeroot_elemental_spec(schema_version, node)?)),
        other => Err(LoweringError::native(format!(
            "unsupported w8_bulk_p2_10 legacy op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_schema_version_below_six() {
        let node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json");
        assert!(parse_w8_bulk_p2_10_spec(5, &node).is_err());
        assert!(parse_p2_b1_14_steamboat_attack_process_exiled_spec(4, &node).is_err());
    }

    #[test]
    fn rejects_non_object_payload() {
        let arr = serde_json::json!([]);
        assert!(parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &arr).is_err());
        assert!(parse_w8_bulk_p2_10_spec(6, &arr).is_err());
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json");
        node.as_object_mut().expect("obj").insert("unexpected_extra".to_string(), serde_json::json!(true));
        assert!(parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_required_field() {
        let mut node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json");
        node.as_object_mut().expect("obj").remove("p2_b1_14_version");
        assert!(parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_mismatched_op_name() {
        let mut node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json");
        node.as_object_mut().expect("obj").insert("op".to_string(), serde_json::json!("wrong_op"));
        assert!(parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_empty_string_field_or_unknown_op() {
        let mut node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json");
        node.as_object_mut().expect("obj").insert("stack".to_string(), serde_json::json!("   "));
        assert!(parse_p2_b2_03_counterpoint_spec(6, &node).is_err());
    }

    #[test]
    fn has_exact_keys_accepts_exact_and_rejects_drift() {
        let mut map = Map::new();
        map.insert("op".to_string(), serde_json::json!("x"));
        map.insert("v".to_string(), serde_json::json!(1));
        assert!(has_exact_keys(&map, &["op", "v"]));
        assert!(!has_exact_keys(&map, &["op"]));
        assert!(!has_exact_keys(&map, &["op", "w"]));
    }

    #[test]
    fn parses_all_covered_sample_specs_at_schema_v6() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json p2_b1_14_steamboat_attack_process_exiled");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b1_14_steamboat_attack_process_exiled");
            assert_eq!(parsed.op_name(), "p2_b1_14_steamboat_attack_process_exiled");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"max_per_player\": 2, \"op\": \"p2_b1_14_steamboat_etb_exile\", \"p2_b1_14_version\": 1}").expect("valid json p2_b1_14_steamboat_etb_exile");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b1_14_steamboat_etb_exile");
            assert_eq!(parsed.op_name(), "p2_b1_14_steamboat_etb_exile");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_25_luck_bobblehead_roll\", \"p2_b1_25_version\": 1}").expect("valid json p2_b1_25_luck_bobblehead_roll");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b1_25_luck_bobblehead_roll");
            assert_eq!(parsed.op_name(), "p2_b1_25_luck_bobblehead_roll");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_w02_breeches_pirate_impulse\", \"p2_b1_w02_version\": 1}").expect("valid json p2_b1_w02_breeches_pirate_impulse");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b1_w02_breeches_pirate_impulse");
            assert_eq!(parsed.op_name(), "p2_b1_w02_breeches_pirate_impulse");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_counterpoint\", \"p2_b2_03_version\": 1, \"stack\": \"$target.0\", \"stage\": \"counter\"}").expect("valid json p2_b2_03_counterpoint");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_03_counterpoint");
            assert_eq!(parsed.op_name(), "p2_b2_03_counterpoint");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StackInteractionOrCounterspell);
        }
        {
            let node: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"W\"], \"keywords\": [], \"power\": \"1\", \"toughness\": \"1\", \"type_line\": \"Token Creature — Human Soldier\"}, \"name\": \"Human Soldier\", \"op\": \"p2_b2_03_vault_11_chapter_1\", \"p2_b2_03_version\": 1}").expect("valid json p2_b2_03_vault_11_chapter_1");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_03_vault_11_chapter_1");
            assert_eq!(parsed.op_name(), "p2_b2_03_vault_11_chapter_1");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_03_vault_11_secret_vote\", \"p2_b2_03_version\": 1}").expect("valid json p2_b2_03_vault_11_secret_vote");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_03_vault_11_secret_vote");
            assert_eq!(parsed.op_name(), "p2_b2_03_vault_11_secret_vote");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_06_showstopping_surprise\", \"p2_b2_06_version\": 1, \"target\": \"$target.0\"}").expect("valid json p2_b2_06_showstopping_surprise");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_06_showstopping_surprise");
            assert_eq!(parsed.op_name(), "p2_b2_06_showstopping_surprise");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"count\": 1, \"life_loss\": 2, \"op\": \"p2_b2_15_rassilon_upkeep\", \"p2_b2_15_version\": 1}").expect("valid json p2_b2_15_rassilon_upkeep");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_15_rassilon_upkeep");
            assert_eq!(parsed.op_name(), "p2_b2_15_rassilon_upkeep");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"counter\": \"takeover\", \"op\": \"p2_b2_18_master_formed_anew_body_thief\", \"optional\": true, \"p2_b2_18_version\": 1}").expect("valid json p2_b2_18_master_formed_anew_body_thief");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_18_master_formed_anew_body_thief");
            assert_eq!(parsed.op_name(), "p2_b2_18_master_formed_anew_body_thief");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"life_loss\": 4, \"op\": \"p2_b2_18_master_gallifrey_make_them_pay\", \"optional\": true, \"p2_b2_18_version\": 1}").expect("valid json p2_b2_18_master_gallifrey_make_them_pay");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_18_master_gallifrey_make_them_pay");
            assert_eq!(parsed.op_name(), "p2_b2_18_master_gallifrey_make_them_pay");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ResourceOrLifeDelta);
        }
        {
            let node: Value = serde_json::from_str("{\"characteristics\": {\"colors\": [\"R\", \"W\"], \"keywords\": [\"Flying\", \"Haste\"], \"power\": \"2\", \"toughness\": \"2\", \"type_line\": \"Token Creature — Dinosaur\"}, \"name\": \"Dinosaur Token\", \"op\": \"p2_b2_23_dinosaurs_token\", \"p2_b2_23_version\": 1, \"quantity\": 1}").expect("valid json p2_b2_23_dinosaurs_token");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_23_dinosaurs_token");
            assert_eq!(parsed.op_name(), "p2_b2_23_dinosaurs_token");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::TokenOrCopyCreation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_25_wayta_fight\", \"p2_b2_25_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b2_25_wayta_fight");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_25_wayta_fight");
            assert_eq!(parsed.op_name(), "p2_b2_25_wayta_fight");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"max_cards\": 5, \"op\": \"p2_b2_46_the_five_doctors_search\", \"p2_b2_45_version\": 1, \"player\": \"$controller\", \"required_subtype\": \"doctor\"}").expect("valid json p2_b2_46_the_five_doctors_search");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_46_the_five_doctors_search");
            assert_eq!(parsed.op_name(), "p2_b2_46_the_five_doctors_search");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b2_53_sierra_combat_damage\", \"p2_b2_53_version\": 1}").expect("valid json p2_b2_53_sierra_combat_damage");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b2_53_sierra_combat_damage");
            assert_eq!(parsed.op_name(), "p2_b2_53_sierra_combat_damage");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::DamageOrCombatFight);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_07_gylwain_etb_role\", \"p2_b3_07_version\": 1}").expect("valid json p2_b3_07_gylwain_etb_role");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b3_07_gylwain_etb_role");
            assert_eq!(parsed.op_name(), "p2_b3_07_gylwain_etb_role");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_09_harsh_mercy_resolve\", \"p2_b3_09_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_09_harsh_mercy_resolve");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b3_09_harsh_mercy_resolve");
            assert_eq!(parsed.op_name(), "p2_b3_09_harsh_mercy_resolve");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_42_bess_attack\", \"p2_b3_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_42_bess_attack");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b3_42_bess_attack");
            assert_eq!(parsed.op_name(), "p2_b3_42_bess_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b3_42_bess_etb\", \"p2_b3_42_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b3_42_bess_etb");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b3_42_bess_etb");
            assert_eq!(parsed.op_name(), "p2_b3_42_bess_etb");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b4_22_ruxa_return_vanilla\", \"p2_b4_22_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b4_22_ruxa_return_vanilla");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b4_22_ruxa_return_vanilla");
            assert_eq!(parsed.op_name(), "p2_b4_22_ruxa_return_vanilla");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_02_all_hallows_eve_exile\", \"p2_b5_02_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_02_all_hallows_eve_exile");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_02_all_hallows_eve_exile");
            assert_eq!(parsed.op_name(), "p2_b5_02_all_hallows_eve_exile");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ExileOrImpulseZoneMove);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_02_all_hallows_eve_upkeep\", \"p2_b5_02_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_02_all_hallows_eve_upkeep");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_02_all_hallows_eve_upkeep");
            assert_eq!(parsed.op_name(), "p2_b5_02_all_hallows_eve_upkeep");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_08_laan_noonien_singh_security\", \"p2_b5_08_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_08_laan_noonien_singh_security");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_08_laan_noonien_singh_security");
            assert_eq!(parsed.op_name(), "p2_b5_08_laan_noonien_singh_security");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_17_scout_the_city_bring_down\", \"p2_b5_17_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_17_scout_the_city_bring_down");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_17_scout_the_city_bring_down");
            assert_eq!(parsed.op_name(), "p2_b5_17_scout_the_city_bring_down");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"modes\": [\"look_around\", \"bring_down\"], \"op\": \"p2_b5_17_scout_the_city_choose_one\", \"p2_b5_17_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_17_scout_the_city_choose_one");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_17_scout_the_city_choose_one");
            assert_eq!(parsed.op_name(), "p2_b5_17_scout_the_city_choose_one");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_17_scout_the_city_look_around\", \"p2_b5_17_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_17_scout_the_city_look_around");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_17_scout_the_city_look_around");
            assert_eq!(parsed.op_name(), "p2_b5_17_scout_the_city_look_around");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::LibrarySelectionOrCardAdvantage);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_22_panther_pounce\", \"p2_b5_22_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_22_panther_pounce");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_22_panther_pounce");
            assert_eq!(parsed.op_name(), "p2_b5_22_panther_pounce");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"counter\": \"finality\", \"mana_cost\": \"{3}{B}\", \"op\": \"p2_b5_28_grim_reaper_attacks\", \"p2_b5_28_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_28_grim_reaper_attacks");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_28_grim_reaper_attacks");
            assert_eq!(parsed.op_name(), "p2_b5_28_grim_reaper_attacks");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CounterManipulation);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_34_too_evil_to_stay_dead\", \"p2_b5_34_version\": 1, \"player\": \"$controller\", \"threshold\": 4}").expect("valid json p2_b5_34_too_evil_to_stay_dead");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_34_too_evil_to_stay_dead");
            assert_eq!(parsed.op_name(), "p2_b5_34_too_evil_to_stay_dead");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_34_too_evil_to_stay_dead_keyword\", \"p2_b5_34_version\": 1, \"player\": \"$controller\", \"threshold\": 4}").expect("valid json p2_b5_34_too_evil_to_stay_dead_keyword");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_34_too_evil_to_stay_dead_keyword");
            assert_eq!(parsed.op_name(), "p2_b5_34_too_evil_to_stay_dead_keyword");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::StatModificationOrKeywordGrant);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_35_wisecrack\", \"p2_b5_35_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_35_wisecrack");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_35_wisecrack");
            assert_eq!(parsed.op_name(), "p2_b5_35_wisecrack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"damage\": 4, \"op\": \"p2_b5_44_razor_rings\", \"p2_b5_44_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_44_razor_rings");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_44_razor_rings");
            assert_eq!(parsed.op_name(), "p2_b5_44_razor_rings");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::ModalChoiceOrStateShift);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_46_rokus_mastery\", \"p2_b5_46_version\": 1, \"player\": \"$controller\", \"scry_amount\": 2, \"scry_threshold\": 4}").expect("valid json p2_b5_46_rokus_mastery");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_46_rokus_mastery");
            assert_eq!(parsed.op_name(), "p2_b5_46_rokus_mastery");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"base_power\": 4, \"keyword\": \"Trample\", \"op\": \"p2_b5_47_turtle_duck\", \"p2_b5_47_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b5_47_turtle_duck");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b5_47_turtle_duck");
            assert_eq!(parsed.op_name(), "p2_b5_47_turtle_duck");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_11_flame_spill\", \"p2_b6_11_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_11_flame_spill");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_11_flame_spill");
            assert_eq!(parsed.op_name(), "p2_b6_11_flame_spill");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_23_misthioss_fury\", \"p2_b6_23_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_23_misthioss_fury");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_23_misthioss_fury");
            assert_eq!(parsed.op_name(), "p2_b6_23_misthioss_fury");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_26_covetous_elegy\", \"p2_b6_26_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_26_covetous_elegy");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_26_covetous_elegy");
            assert_eq!(parsed.op_name(), "p2_b6_26_covetous_elegy");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_33_ugluk_dies\", \"p2_b6_33_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_33_ugluk_dies");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_33_ugluk_dies");
            assert_eq!(parsed.op_name(), "p2_b6_33_ugluk_dies");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GraveyardRecursionOrTrigger);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_39_fertilids_favor\", \"p2_b6_39_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_39_fertilids_favor");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_39_fertilids_favor");
            assert_eq!(parsed.op_name(), "p2_b6_39_fertilids_favor");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_40_tandem_takedown\", \"p2_b6_40_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_40_tandem_takedown");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_40_tandem_takedown");
            assert_eq!(parsed.op_name(), "p2_b6_40_tandem_takedown");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_47_sokenzan_smelter\", \"p2_b6_47_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_47_sokenzan_smelter");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_47_sokenzan_smelter");
            assert_eq!(parsed.op_name(), "p2_b6_47_sokenzan_smelter");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_49_not_forgotten\", \"p2_b6_49_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_49_not_forgotten");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_49_not_forgotten");
            assert_eq!(parsed.op_name(), "p2_b6_49_not_forgotten");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_55_test_of_talents\", \"p2_b6_55_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_55_test_of_talents");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_55_test_of_talents");
            assert_eq!(parsed.op_name(), "p2_b6_55_test_of_talents");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b6_59_kamis_flare\", \"p2_b6_59_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b6_59_kamis_flare");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b6_59_kamis_flare");
            assert_eq!(parsed.op_name(), "p2_b6_59_kamis_flare");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_05_aether_gust\", \"p2_b7_05_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_05_aether_gust");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_05_aether_gust");
            assert_eq!(parsed.op_name(), "p2_b7_05_aether_gust");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_09_demilich_attack\", \"p2_b7_09_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_09_demilich_attack");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_09_demilich_attack");
            assert_eq!(parsed.op_name(), "p2_b7_09_demilich_attack");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::CombatStateOrDeclaration);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_10_emergent_sequence\", \"p2_b7_10_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_10_emergent_sequence");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_10_emergent_sequence");
            assert_eq!(parsed.op_name(), "p2_b7_10_emergent_sequence");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_23_riddle_of_lightning\", \"p2_b7_23_version\": 1, \"player\": \"$controller\", \"scry_amount\": 3}").expect("valid json p2_b7_23_riddle_of_lightning");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_23_riddle_of_lightning");
            assert_eq!(parsed.op_name(), "p2_b7_23_riddle_of_lightning");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_25_flames_of_the_raze_boar\", \"p2_b7_25_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_25_flames_of_the_raze_boar");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_25_flames_of_the_raze_boar");
            assert_eq!(parsed.op_name(), "p2_b7_25_flames_of_the_raze_boar");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_28_cavalcade_of_calamity\", \"p2_b7_28_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_28_cavalcade_of_calamity");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_28_cavalcade_of_calamity");
            assert_eq!(parsed.op_name(), "p2_b7_28_cavalcade_of_calamity");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_30_growth_cycle\", \"p2_b7_30_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_30_growth_cycle");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_30_growth_cycle");
            assert_eq!(parsed.op_name(), "p2_b7_30_growth_cycle");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_31_wakeroot_elemental\", \"p2_b7_31_version\": 1, \"player\": \"$controller\"}").expect("valid json p2_b7_31_wakeroot_elemental");
            let parsed = parse_w8_bulk_p2_10_spec(6, &node).expect("parse p2_b7_31_wakeroot_elemental");
            assert_eq!(parsed.op_name(), "p2_b7_31_wakeroot_elemental");
            assert_eq!(parsed.shared_mechanic_family(), SharedMechanicFamily::GenericCustomOpcodeLowering);
        }
    }

    #[test]
    fn classifies_all_ops_into_neutral_families() {
        let all_ops = [
            "p2_b1_14_steamboat_attack_process_exiled",
            "p2_b1_14_steamboat_etb_exile",
            "p2_b1_25_luck_bobblehead_roll",
            "p2_b1_w02_breeches_pirate_impulse",
            "p2_b2_03_counterpoint",
            "p2_b2_03_vault_11_chapter_1",
            "p2_b2_03_vault_11_secret_vote",
            "p2_b2_06_showstopping_surprise",
            "p2_b2_15_rassilon_upkeep",
            "p2_b2_18_master_formed_anew_body_thief",
            "p2_b2_18_master_gallifrey_make_them_pay",
            "p2_b2_23_dinosaurs_token",
            "p2_b2_25_wayta_fight",
            "p2_b2_46_the_five_doctors_search",
            "p2_b2_53_sierra_combat_damage",
            "p2_b3_07_gylwain_etb_role",
            "p2_b3_09_harsh_mercy_resolve",
            "p2_b3_42_bess_attack",
            "p2_b3_42_bess_etb",
            "p2_b4_22_ruxa_return_vanilla",
            "p2_b5_02_all_hallows_eve_exile",
            "p2_b5_02_all_hallows_eve_upkeep",
            "p2_b5_08_laan_noonien_singh_security",
            "p2_b5_17_scout_the_city_bring_down",
            "p2_b5_17_scout_the_city_choose_one",
            "p2_b5_17_scout_the_city_look_around",
            "p2_b5_22_panther_pounce",
            "p2_b5_28_grim_reaper_attacks",
            "p2_b5_34_too_evil_to_stay_dead",
            "p2_b5_34_too_evil_to_stay_dead_keyword",
            "p2_b5_35_wisecrack",
            "p2_b5_44_razor_rings",
            "p2_b5_46_rokus_mastery",
            "p2_b5_47_turtle_duck",
            "p2_b6_11_flame_spill",
            "p2_b6_23_misthioss_fury",
            "p2_b6_26_covetous_elegy",
            "p2_b6_33_ugluk_dies",
            "p2_b6_39_fertilids_favor",
            "p2_b6_40_tandem_takedown",
            "p2_b6_47_sokenzan_smelter",
            "p2_b6_49_not_forgotten",
            "p2_b6_55_test_of_talents",
            "p2_b6_59_kamis_flare",
            "p2_b7_05_aether_gust",
            "p2_b7_09_demilich_attack",
            "p2_b7_10_emergent_sequence",
            "p2_b7_23_riddle_of_lightning",
            "p2_b7_25_flames_of_the_raze_boar",
            "p2_b7_28_cavalcade_of_calamity",
            "p2_b7_30_growth_cycle",
            "p2_b7_31_wakeroot_elemental",
        ];
        assert_eq!(all_ops.len(), 52);
        for op in all_ops {
            assert!(classify_w8_bulk_p2_10_op(op).is_some(), "unclassified op: {op}");
        }
        assert!(classify_w8_bulk_p2_10_op("unknown_legacy_op").is_none());
    }

    #[test]
    fn roundtrips_sample_specs_via_serde_json() {
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b1_14_steamboat_attack_process_exiled\", \"p2_b1_14_version\": 1}").expect("valid json");
            let parsed = parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b1_14_steamboat_attack_process_exiled_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b5_22_panther_pounce\", \"p2_b5_22_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b5_22_panther_pounce_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b5_22_panther_pounce_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
        {
            let node: Value = serde_json::from_str("{\"op\": \"p2_b7_31_wakeroot_elemental\", \"p2_b7_31_version\": 1, \"player\": \"$controller\"}").expect("valid json");
            let parsed = parse_p2_b7_31_wakeroot_elemental_spec(6, &node).expect("parse");
            let encoded = serde_json::to_value(&parsed).expect("encode");
            let reparsed = parse_p2_b7_31_wakeroot_elemental_spec(6, &encoded).expect("reparse");
            assert_eq!(parsed, reparsed);
        }
    }
}
