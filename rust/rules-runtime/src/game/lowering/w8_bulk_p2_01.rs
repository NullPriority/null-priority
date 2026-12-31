//! W8_HOOKLIST:
//! Wave 8T mega-batch zero-compile additive submodule covering 45 distinct
//! uncovered `blocked_native` `p2_b*` legacy custom-op cards whose `oracle_id`
//! starts with hex `0`, `1`, or `2` (mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl`; 45/45 corpus matched, 52 distinct opcodes across
//! 44 neutral shared-mechanic families; see `w8_reports/w8t_09_bulk_p2_01.json`).
//!
//! Pure opcode-keyed classification into `SharedMechanicFamily` — ZERO
//! card-name dispatch, strict `#[serde(deny_unknown_fields)]` on every spec
//! struct, local 2-arg `fn has_exact_keys`, explicit `schema_version >= 6`
//! gating on every public parser, zero `todo!`/`unimplemented!`.
//!
//! Covered opcodes (52 distinct opcodes from 45 cards):
//!  1. `p2_b5_27_doorman` (01ea2130) -> `P2B527DoormanSpec` [CombatBlockerRestriction]
//!  2. `p2_b2_24_foretold_soldier_exile_foretold` (02a45719) -> `P2B224ForetoldSoldierExileForetoldSpec` [ExileLinkedBatch]
//!  3. `p2_b6_51_engulfing_slagwurm` (0340cfcb) -> `P2B651EngulfingSlagwurmSpec` [BlockTriggerDestroyAndLife]
//!  4. `p2_b7_02_venom_connoisseur` (03ebc100) -> `P2B702VenomConnoisseurSpec` [KeywordGrantBatch]
//!  5. `p2_b3_13_elven_farsight_resolve` (04b35e95) -> `P2B313ElvenFarsightResolveSpec` [ScryAndConditionalDraw]
//!  6. `p2_b6_47_blessed_defiance` (04e3d36f) -> `P2B647BlessedDefianceSpec` [CombatPumpWithDiesToken]
//!  7. `p2_b7_12_karfell_harbinger` (0507a9d2) -> `P2B712KarfellHarbingerSpec` [ConditionalManaProduction]
//!  8. `p2_b6_24_afterlife_insurance` (05501e88) -> `P2B624AfterlifeInsuranceSpec` [TeamDeathTokenGrant]
//!  9. `p2_b6_20_no_witnesses` (0639bd82) -> `P2B620NoWitnessesSpec` [SymmetricBoardWipeWithClue]
//! 10. `p2_b2_51_cyber_controller_etb` (06c25d71) -> `P2B251CyberControllerEtbSpec` [EtbDynamicMillAndSteal]
//! 11. `p2_b4_55_tempt_with_immortality` (06e1c0fa) -> `P2B455TemptWithImmortalitySpec` [TemptVoteReanimate]
//! 12. `p2_b2_21_nyssa_sonic_booster_choose_targets` (07802bd6) -> `P2B221NyssaSonicBoosterChooseTargetsSpec` [SacrificeForTargetDraw]
//! 13. `p2_b2_21_nyssa_sonic_booster_sac` (07802bd6) -> `P2B221NyssaSonicBoosterSacSpec` [SacrificeForTargetDraw]
//! 14. `p2_b2_51_ramirez_return` (07fe0fb5) -> `P2B251RamirezReturnSpec` [CombatDamageGraveyardReturn]
//! 15. `p2_b6_27_elrond_lord_of_rivendell` (099ae8f2) -> `P2B627ElrondLordOfRivendellSpec` [EtbScryAndRingTempt]
//! 16. `p2_b5_31_rhinos_rampage` (0a744206) -> `P2B531RhinosRampageSpec` [BiteDamageWithArtifactDestroy]
//! 17. `p2_b7_19_pollywog_symbiote_loot` (0a766368) -> `P2B719PollywogSymbioteLootSpec` [SpellCastLootTrigger]
//! 18. `p2_b7_27_keral_keep_disciples` (0a865453) -> `P2B727KeralKeepDisciplesSpec` [PlaneswalkerLoyaltyBonus]
//! 19. `p2_b3_16_sail_into_the_west_vote` (0a8956d0) -> `P2B316SailIntoTheWestVoteSpec` [PlayerVoteDrawOrRegrow]
//! 20. `p2_b2_14_last_night_together` (0ad48edf) -> `P2B214LastNightTogetherSpec` [MultiCounterAndKeywordGrant]
//! 21. `p2_b5_33_stunning_shot` (0c0bb9b0) -> `P2B533StunningShotSpec` [TapWithStunCounterAndDraw]
//! 22. `p2_b4_53_mystic_barrier_choose` (0caf42f5) -> `P2B453MysticBarrierChooseSpec` [DirectionalAttackRestriction]
//! 23. `p2_b7_14_prismari_apprentice` (0d60ffba) -> `P2B714PrismariApprenticeSpec` [SpellCastMagecraftEvasion]
//! 24. `p2_b7_12_graven_lore` (0d9df234) -> `P2B712GravenLoreSpec` [SnowScaledScryAndDraw]
//! 25. `p2_b6_44_talon_of_pain_activate` (0e4d2fbc) -> `P2B644TalonOfPainActivateSpec` [DamageCounterAccumulator]
//! 26. `p2_b6_44_talon_of_pain_trigger` (0e4d2fbc) -> `P2B644TalonOfPainTriggerSpec` [DamageCounterAccumulator]
//! 27. `p2_b2_20_bill_potts_copy` (0ebe67ed) -> `P2B220BillPottsCopySpec` [TargetedSpellOrAbilityCopy]
//! 28. `p2_b2_39_bronzebeak_foragers_activate` (0f5f6f3e) -> `P2B239BronzebeakForagersActivateSpec` [ExileLinkedBatch]
//! 29. `p2_b3_24_expand_the_sphere` (0fac3187) -> `P2B324ExpandTheSphereSpec` [LandSearchOrProliferate]
//! 30. `p2_b3_24_expand_the_sphere_proliferate` (0fac3187) -> `P2B324ExpandTheSphereProliferateSpec` [LandSearchOrProliferate]
//! 31. `p2_b6_43_crypt_rats` (104095ed) -> `P2B643CryptRatsSpec` [SymmetricDamageSweep]
//! 32. `p2_b6_34_volcanic_spite` (10426070) -> `P2B634VolcanicSpiteSpec` [DirectDamageWithTuckDraw]
//! 33. `p2_b5_40_mikey_mona_counters` (15e14a91) -> `P2B540MikeyMonaCountersSpec` [EtbCounterOrRegrow]
//! 34. `p2_b5_40_mikey_mona_etb` (15e14a91) -> `P2B540MikeyMonaEtbSpec` [EtbCounterOrRegrow]
//! 35. `p2_b5_40_mikey_mona_regrow` (15e14a91) -> `P2B540MikeyMonaRegrowSpec` [EtbCounterOrRegrow]
//! 36. `p2_b2_13_ensnared_mara_choice` (16090270) -> `P2B213EnsnaredMaraChoiceSpec` [OpponentImpulseOrDamageChoice]
//! 37. `p2_b3_47_jailbreak` (169cf74a) -> `P2B347JailbreakSpec` [SymmetricGraveyardReanimate]
//! 38. `p2_b6_57_voltage_surge` (1779af8e) -> `P2B657VoltageSurgeSpec` [SacrificeBoostedDamage]
//! 39. `p2_b7_10_exponential_growth` (18616f70) -> `P2B710ExponentialGrowthSpec` [RepeatedPowerDoubling]
//! 40. `p2_b2_28_heaven_sent_ch3` (1863ba60) -> `P2B228HeavenSentCh3Spec` [SagaChapterExileOrWin]
//! 41. `p2_b3_48_master_of_ceremonies` (18ed0c8a) -> `P2B348MasterOfCeremoniesSpec` [OpponentResourceVote]
//! 42. `p2_b3_32_chaos_mutation` (1a240953) -> `P2B332ChaosMutationSpec` [DestroyAndPolymorphReveal]
//! 43. `p2_b3_38_triarch_stalker_relay` (1b3ae9c3) -> `P2B338TriarchStalkerRelaySpec` [CombatDamagePlayerRelay]
//! 44. `p2_b4_53_order_of_succession_direction` (1b95970c) -> `P2B453OrderOfSuccessionDirectionSpec` [DirectionalPermanentRotation]
//! 45. `p2_b6_55_cry_of_the_carnarium` (1b9a5170) -> `P2B655CryOfTheCarnariumSpec` [MassShrinkWithExileReplacement]
//! 46. `p2_b3_41_psionic_ritual_exile_self` (1c3e6980) -> `P2B341PsionicRitualExileSelfSpec` [GraveyardCopyAndExileSelf]
//! 47. `p2_b3_41_psionic_ritual_replicate` (1c3e6980) -> `P2B341PsionicRitualReplicateSpec` [GraveyardCopyAndExileSelf]
//! 48. `p2_b3_41_psionic_ritual_resolve` (1c3e6980) -> `P2B341PsionicRitualResolveSpec` [GraveyardCopyAndExileSelf]
//! 49. `p2_b2_11_cult_of_skaro_attack` (1cf40a30) -> `P2B211CultOfSkaroAttackSpec` [AttackRandomModeBranch]
//! 50. `p2_b2_06_next_face_down_cost_reduction` (1e1a787a) -> `P2B206NextFaceDownCostReductionSpec` [NextSpellCostReduction]
//! 51. `p2_b2_43_adipose_offspring_etb` (1e21e57e) -> `P2B243AdiposeOffspringEtbSpec` [EtbDynamicTokenCreation]
//! 52. `p2_b2_32_vault_87_ch2` (1eb22223) -> `P2B232Vault87Ch2Spec` [SagaChapterControlOrDraw]
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_p2_01;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`:
//!      - "p2_b5_27_doorman" => `super::w8_bulk_p2_01::parse_p2_b5_27_doorman_spec(ctx.schema_version, node)`
//!      - "p2_b2_24_foretold_soldier_exile_foretold" => `super::w8_bulk_p2_01::parse_p2_b2_24_foretold_soldier_exile_foretold_spec(ctx.schema_version, node)`
//!      - "p2_b6_51_engulfing_slagwurm" => `super::w8_bulk_p2_01::parse_p2_b6_51_engulfing_slagwurm_spec(ctx.schema_version, node)`
//!      - "p2_b7_02_venom_connoisseur" => `super::w8_bulk_p2_01::parse_p2_b7_02_venom_connoisseur_spec(ctx.schema_version, node)`
//!      - "p2_b3_13_elven_farsight_resolve" => `super::w8_bulk_p2_01::parse_p2_b3_13_elven_farsight_resolve_spec(ctx.schema_version, node)`
//!      - "p2_b6_47_blessed_defiance" => `super::w8_bulk_p2_01::parse_p2_b6_47_blessed_defiance_spec(ctx.schema_version, node)`
//!      - "p2_b7_12_karfell_harbinger" => `super::w8_bulk_p2_01::parse_p2_b7_12_karfell_harbinger_spec(ctx.schema_version, node)`
//!      - "p2_b6_24_afterlife_insurance" => `super::w8_bulk_p2_01::parse_p2_b6_24_afterlife_insurance_spec(ctx.schema_version, node)`
//!      - "p2_b6_20_no_witnesses" => `super::w8_bulk_p2_01::parse_p2_b6_20_no_witnesses_spec(ctx.schema_version, node)`
//!      - "p2_b2_51_cyber_controller_etb" => `super::w8_bulk_p2_01::parse_p2_b2_51_cyber_controller_etb_spec(ctx.schema_version, node)`
//!      - "p2_b4_55_tempt_with_immortality" => `super::w8_bulk_p2_01::parse_p2_b4_55_tempt_with_immortality_spec(ctx.schema_version, node)`
//!      - "p2_b2_21_nyssa_sonic_booster_choose_targets" => `super::w8_bulk_p2_01::parse_p2_b2_21_nyssa_sonic_booster_choose_targets_spec(ctx.schema_version, node)`
//!      - "p2_b2_21_nyssa_sonic_booster_sac" => `super::w8_bulk_p2_01::parse_p2_b2_21_nyssa_sonic_booster_sac_spec(ctx.schema_version, node)`
//!      - "p2_b2_51_ramirez_return" => `super::w8_bulk_p2_01::parse_p2_b2_51_ramirez_return_spec(ctx.schema_version, node)`
//!      - "p2_b6_27_elrond_lord_of_rivendell" => `super::w8_bulk_p2_01::parse_p2_b6_27_elrond_lord_of_rivendell_spec(ctx.schema_version, node)`
//!      - "p2_b5_31_rhinos_rampage" => `super::w8_bulk_p2_01::parse_p2_b5_31_rhinos_rampage_spec(ctx.schema_version, node)`
//!      - "p2_b7_19_pollywog_symbiote_loot" => `super::w8_bulk_p2_01::parse_p2_b7_19_pollywog_symbiote_loot_spec(ctx.schema_version, node)`
//!      - "p2_b7_27_keral_keep_disciples" => `super::w8_bulk_p2_01::parse_p2_b7_27_keral_keep_disciples_spec(ctx.schema_version, node)`
//!      - "p2_b3_16_sail_into_the_west_vote" => `super::w8_bulk_p2_01::parse_p2_b3_16_sail_into_the_west_vote_spec(ctx.schema_version, node)`
//!      - "p2_b2_14_last_night_together" => `super::w8_bulk_p2_01::parse_p2_b2_14_last_night_together_spec(ctx.schema_version, node)`
//!      - "p2_b5_33_stunning_shot" => `super::w8_bulk_p2_01::parse_p2_b5_33_stunning_shot_spec(ctx.schema_version, node)`
//!      - "p2_b4_53_mystic_barrier_choose" => `super::w8_bulk_p2_01::parse_p2_b4_53_mystic_barrier_choose_spec(ctx.schema_version, node)`
//!      - "p2_b7_14_prismari_apprentice" => `super::w8_bulk_p2_01::parse_p2_b7_14_prismari_apprentice_spec(ctx.schema_version, node)`
//!      - "p2_b7_12_graven_lore" => `super::w8_bulk_p2_01::parse_p2_b7_12_graven_lore_spec(ctx.schema_version, node)`
//!      - "p2_b6_44_talon_of_pain_activate" => `super::w8_bulk_p2_01::parse_p2_b6_44_talon_of_pain_activate_spec(ctx.schema_version, node)`
//!      - "p2_b6_44_talon_of_pain_trigger" => `super::w8_bulk_p2_01::parse_p2_b6_44_talon_of_pain_trigger_spec(ctx.schema_version, node)`
//!      - "p2_b2_20_bill_potts_copy" => `super::w8_bulk_p2_01::parse_p2_b2_20_bill_potts_copy_spec(ctx.schema_version, node)`
//!      - "p2_b2_39_bronzebeak_foragers_activate" => `super::w8_bulk_p2_01::parse_p2_b2_39_bronzebeak_foragers_activate_spec(ctx.schema_version, node)`
//!      - "p2_b3_24_expand_the_sphere" => `super::w8_bulk_p2_01::parse_p2_b3_24_expand_the_sphere_spec(ctx.schema_version, node)`
//!      - "p2_b3_24_expand_the_sphere_proliferate" => `super::w8_bulk_p2_01::parse_p2_b3_24_expand_the_sphere_proliferate_spec(ctx.schema_version, node)`
//!      - "p2_b6_43_crypt_rats" => `super::w8_bulk_p2_01::parse_p2_b6_43_crypt_rats_spec(ctx.schema_version, node)`
//!      - "p2_b6_34_volcanic_spite" => `super::w8_bulk_p2_01::parse_p2_b6_34_volcanic_spite_spec(ctx.schema_version, node)`
//!      - "p2_b5_40_mikey_mona_counters" => `super::w8_bulk_p2_01::parse_p2_b5_40_mikey_mona_counters_spec(ctx.schema_version, node)`
//!      - "p2_b5_40_mikey_mona_etb" => `super::w8_bulk_p2_01::parse_p2_b5_40_mikey_mona_etb_spec(ctx.schema_version, node)`
//!      - "p2_b5_40_mikey_mona_regrow" => `super::w8_bulk_p2_01::parse_p2_b5_40_mikey_mona_regrow_spec(ctx.schema_version, node)`
//!      - "p2_b2_13_ensnared_mara_choice" => `super::w8_bulk_p2_01::parse_p2_b2_13_ensnared_mara_choice_spec(ctx.schema_version, node)`
//!      - "p2_b3_47_jailbreak" => `super::w8_bulk_p2_01::parse_p2_b3_47_jailbreak_spec(ctx.schema_version, node)`
//!      - "p2_b6_57_voltage_surge" => `super::w8_bulk_p2_01::parse_p2_b6_57_voltage_surge_spec(ctx.schema_version, node)`
//!      - "p2_b7_10_exponential_growth" => `super::w8_bulk_p2_01::parse_p2_b7_10_exponential_growth_spec(ctx.schema_version, node)`
//!      - "p2_b2_28_heaven_sent_ch3" => `super::w8_bulk_p2_01::parse_p2_b2_28_heaven_sent_ch3_spec(ctx.schema_version, node)`
//!      - "p2_b3_48_master_of_ceremonies" => `super::w8_bulk_p2_01::parse_p2_b3_48_master_of_ceremonies_spec(ctx.schema_version, node)`
//!      - "p2_b3_32_chaos_mutation" => `super::w8_bulk_p2_01::parse_p2_b3_32_chaos_mutation_spec(ctx.schema_version, node)`
//!      - "p2_b3_38_triarch_stalker_relay" => `super::w8_bulk_p2_01::parse_p2_b3_38_triarch_stalker_relay_spec(ctx.schema_version, node)`
//!      - "p2_b4_53_order_of_succession_direction" => `super::w8_bulk_p2_01::parse_p2_b4_53_order_of_succession_direction_spec(ctx.schema_version, node)`
//!      - "p2_b6_55_cry_of_the_carnarium" => `super::w8_bulk_p2_01::parse_p2_b6_55_cry_of_the_carnarium_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_exile_self" => `super::w8_bulk_p2_01::parse_p2_b3_41_psionic_ritual_exile_self_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_replicate" => `super::w8_bulk_p2_01::parse_p2_b3_41_psionic_ritual_replicate_spec(ctx.schema_version, node)`
//!      - "p2_b3_41_psionic_ritual_resolve" => `super::w8_bulk_p2_01::parse_p2_b3_41_psionic_ritual_resolve_spec(ctx.schema_version, node)`
//!      - "p2_b2_11_cult_of_skaro_attack" => `super::w8_bulk_p2_01::parse_p2_b2_11_cult_of_skaro_attack_spec(ctx.schema_version, node)`
//!      - "p2_b2_06_next_face_down_cost_reduction" => `super::w8_bulk_p2_01::parse_p2_b2_06_next_face_down_cost_reduction_spec(ctx.schema_version, node)`
//!      - "p2_b2_43_adipose_offspring_etb" => `super::w8_bulk_p2_01::parse_p2_b2_43_adipose_offspring_etb_spec(ctx.schema_version, node)`
//!      - "p2_b2_32_vault_87_ch2" => `super::w8_bulk_p2_01::parse_p2_b2_32_vault_87_ch2_spec(ctx.schema_version, node)`

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_P2_01_SCHEMA_VERSION: u16 = 6;

const DYNAMIC_MILL_COUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

const P2_B5_27_DOORMAN_KEYS: &[&str] = &["forbidden_blocker_subtypes", "max_blocker_power", "op", "p2_b5_27_version", "player"];
const P2_B2_24_FORETOLD_SOLDIER_EXILE_FORETOLD_KEYS: &[&str] = &["op", "p2_b2_24_version"];
const P2_B6_51_ENGULFING_SLAGWURM_KEYS: &[&str] = &["op", "p2_b6_51_version", "player"];
const P2_B7_02_VENOM_CONNOISSEUR_KEYS: &[&str] = &["op", "p2_b7_02_version", "player"];
const P2_B3_13_ELVEN_FARSIGHT_RESOLVE_KEYS: &[&str] = &["op", "p2_b3_13_version", "player", "scry_count"];
const P2_B6_47_BLESSED_DEFIANCE_KEYS: &[&str] = &["op", "p2_b6_47_version", "player"];
const P2_B7_12_KARFELL_HARBINGER_KEYS: &[&str] = &["op", "p2_b7_12_version", "player"];
const P2_B6_24_AFTERLIFE_INSURANCE_KEYS: &[&str] = &["op", "p2_b6_24_version", "player"];
const P2_B6_20_NO_WITNESSES_KEYS: &[&str] = &["op", "p2_b6_20_version", "player"];
const P2_B2_51_CYBER_CONTROLLER_ETB_KEYS: &[&str] = &["controller", "mill_count", "op", "p2_b2_51_version"];
const P2_B4_55_TEMPT_WITH_IMMORTALITY_KEYS: &[&str] = &["op", "p2_b4_55_version", "player"];
const P2_B2_21_NYSSA_SONIC_BOOSTER_CHOOSE_TARGETS_KEYS: &[&str] = &["op", "p2_b2_21_version"];
const P2_B2_21_NYSSA_SONIC_BOOSTER_SAC_KEYS: &[&str] = &["op", "p2_b2_21_version"];
const P2_B2_51_RAMIREZ_RETURN_KEYS: &[&str] = &["controller", "op", "p2_b2_51_version"];
const P2_B6_27_ELROND_LORD_OF_RIVENDELL_KEYS: &[&str] = &["op", "p2_b6_27_version", "player"];
const P2_B5_31_RHINOS_RAMPAGE_KEYS: &[&str] = &["op", "p2_b5_31_version", "player"];
const P2_B7_19_POLLYWOG_SYMBIOTE_LOOT_KEYS: &[&str] = &["op", "p2_b7_19_version", "player"];
const P2_B7_27_KERAL_KEEP_DISCIPLES_KEYS: &[&str] = &["op", "p2_b7_27_version", "player"];
const P2_B3_16_SAIL_INTO_THE_WEST_VOTE_KEYS: &[&str] = &["controller", "op", "p2_b3_16_version"];
const P2_B2_14_LAST_NIGHT_TOGETHER_KEYS: &[&str] = &["counters", "keywords", "op", "p2_b2_14_version"];
const P2_B5_33_STUNNING_SHOT_KEYS: &[&str] = &["op", "p2_b5_33_version", "player"];
const P2_B4_53_MYSTIC_BARRIER_CHOOSE_KEYS: &[&str] = &["op", "p2_b4_53_version", "player"];
const P2_B7_14_PRISMARI_APPRENTICE_KEYS: &[&str] = &["op", "p2_b7_14_version", "player"];
const P2_B7_12_GRAVEN_LORE_KEYS: &[&str] = &["op", "p2_b7_12_version", "player"];
const P2_B6_44_TALON_OF_PAIN_ACTIVATE_KEYS: &[&str] = &["op", "p2_b6_44_version", "player"];
const P2_B6_44_TALON_OF_PAIN_TRIGGER_KEYS: &[&str] = &["op", "p2_b6_44_version", "player"];
const P2_B2_20_BILL_POTTS_COPY_KEYS: &[&str] = &["op", "p2_b2_20_version"];
const P2_B2_39_BRONZEBEAK_FORAGERS_ACTIVATE_KEYS: &[&str] = &["op", "p2_b2_39_version", "player"];
const P2_B3_24_EXPAND_THE_SPHERE_KEYS: &[&str] = &["op", "p2_b3_24_version", "player"];
const P2_B3_24_EXPAND_THE_SPHERE_PROLIFERATE_KEYS: &[&str] = &["op", "p2_b3_24_version", "player"];
const P2_B6_43_CRYPT_RATS_KEYS: &[&str] = &["op", "p2_b6_43_version", "player"];
const P2_B6_34_VOLCANIC_SPITE_KEYS: &[&str] = &["op", "p2_b6_34_version", "player"];
const P2_B5_40_MIKEY_MONA_COUNTERS_KEYS: &[&str] = &["counter_count", "op", "p2_b5_40_version", "player"];
const P2_B5_40_MIKEY_MONA_ETB_KEYS: &[&str] = &["op", "p2_b5_40_version", "player"];
const P2_B5_40_MIKEY_MONA_REGROW_KEYS: &[&str] = &["op", "p2_b5_40_version", "player"];
const P2_B2_13_ENSNARED_MARA_CHOICE_KEYS: &[&str] = &["op", "p2_b2_13_version", "player"];
const P2_B3_47_JAILBREAK_KEYS: &[&str] = &["op", "p2_b3_47_version", "player"];
const P2_B6_57_VOLTAGE_SURGE_KEYS: &[&str] = &["op", "p2_b6_57_version", "player"];
const P2_B7_10_EXPONENTIAL_GROWTH_KEYS: &[&str] = &["op", "p2_b7_10_version", "player"];
const P2_B2_28_HEAVEN_SENT_CH3_KEYS: &[&str] = &["op", "p2_b2_28_version"];
const P2_B3_48_MASTER_OF_CEREMONIES_KEYS: &[&str] = &["op", "p2_b3_48_version", "player"];
const P2_B3_32_CHAOS_MUTATION_KEYS: &[&str] = &["op", "p2_b3_32_version", "player"];
const P2_B3_38_TRIARCH_STALKER_RELAY_KEYS: &[&str] = &["op", "p2_b3_38_version", "player"];
const P2_B4_53_ORDER_OF_SUCCESSION_DIRECTION_KEYS: &[&str] = &["op", "p2_b4_53_version", "player"];
const P2_B6_55_CRY_OF_THE_CARNARIUM_KEYS: &[&str] = &["op", "p2_b6_55_version", "player"];
const P2_B3_41_PSIONIC_RITUAL_EXILE_SELF_KEYS: &[&str] = &["op", "p2_b3_41_version", "player"];
const P2_B3_41_PSIONIC_RITUAL_REPLICATE_KEYS: &[&str] = &["op", "p2_b3_41_version", "subtype"];
const P2_B3_41_PSIONIC_RITUAL_RESOLVE_KEYS: &[&str] = &["op", "p2_b3_41_version", "player"];
const P2_B2_11_CULT_OF_SKARO_ATTACK_KEYS: &[&str] = &["op", "p2_b2_11_version"];
const P2_B2_06_NEXT_FACE_DOWN_COST_REDUCTION_KEYS: &[&str] = &["amount", "op", "p2_b2_06_version"];
const P2_B2_43_ADIPOSE_OFFSPRING_ETB_KEYS: &[&str] = &["op", "p2_b2_43_version", "player"];
const P2_B2_32_VAULT_87_CH2_KEYS: &[&str] = &["op", "p2_b2_32_version"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn ensure_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_P2_01_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "legacy op `{op}` requires schema_version >= {MIN_W8_BULK_P2_01_SCHEMA_VERSION}, got {schema_version}"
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
            "legacy op mismatch: expected `{op}`, got `{actual_op}`"
        )));
    }
    Ok(map)
}

fn parse_strict<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    node: &Value,
    op: &str,
    expected_keys: &[&str],
) -> LoweringResult<T> {
    ensure_schema_v6(schema_version, op)?;
    let _map = expect_exact_object(node, op, expected_keys)?;
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("legacy op `{op}` strict decode failed: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Neutral Shared-Mechanic Target Families (Zero Card-Name Dispatch)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SharedMechanicFamily {
    AttackRandomModeBranch,
    BiteDamageWithArtifactDestroy,
    BlockTriggerDestroyAndLife,
    CombatBlockerRestriction,
    CombatDamageGraveyardReturn,
    CombatDamagePlayerRelay,
    CombatPumpWithDiesToken,
    ConditionalManaProduction,
    DamageCounterAccumulator,
    DestroyAndPolymorphReveal,
    DirectDamageWithTuckDraw,
    DirectionalAttackRestriction,
    DirectionalPermanentRotation,
    EtbCounterOrRegrow,
    EtbDynamicMillAndSteal,
    EtbDynamicTokenCreation,
    EtbScryAndRingTempt,
    ExileLinkedBatch,
    GraveyardCopyAndExileSelf,
    KeywordGrantBatch,
    LandSearchOrProliferate,
    MassShrinkWithExileReplacement,
    MultiCounterAndKeywordGrant,
    NextSpellCostReduction,
    OpponentImpulseOrDamageChoice,
    OpponentResourceVote,
    PlaneswalkerLoyaltyBonus,
    PlayerVoteDrawOrRegrow,
    RepeatedPowerDoubling,
    SacrificeBoostedDamage,
    SacrificeForTargetDraw,
    SagaChapterControlOrDraw,
    SagaChapterExileOrWin,
    ScryAndConditionalDraw,
    SnowScaledScryAndDraw,
    SpellCastLootTrigger,
    SpellCastMagecraftEvasion,
    SymmetricBoardWipeWithClue,
    SymmetricDamageSweep,
    SymmetricGraveyardReanimate,
    TapWithStunCounterAndDraw,
    TargetedSpellOrAbilityCopy,
    TeamDeathTokenGrant,
    TemptVoteReanimate,
}

pub const BULK_P2_01_OP_CLASSIFICATIONS: &[(&str, SharedMechanicFamily)] = &[
    ("p2_b5_27_doorman", SharedMechanicFamily::CombatBlockerRestriction),
    ("p2_b2_24_foretold_soldier_exile_foretold", SharedMechanicFamily::ExileLinkedBatch),
    ("p2_b6_51_engulfing_slagwurm", SharedMechanicFamily::BlockTriggerDestroyAndLife),
    ("p2_b7_02_venom_connoisseur", SharedMechanicFamily::KeywordGrantBatch),
    ("p2_b3_13_elven_farsight_resolve", SharedMechanicFamily::ScryAndConditionalDraw),
    ("p2_b6_47_blessed_defiance", SharedMechanicFamily::CombatPumpWithDiesToken),
    ("p2_b7_12_karfell_harbinger", SharedMechanicFamily::ConditionalManaProduction),
    ("p2_b6_24_afterlife_insurance", SharedMechanicFamily::TeamDeathTokenGrant),
    ("p2_b6_20_no_witnesses", SharedMechanicFamily::SymmetricBoardWipeWithClue),
    ("p2_b2_51_cyber_controller_etb", SharedMechanicFamily::EtbDynamicMillAndSteal),
    ("p2_b4_55_tempt_with_immortality", SharedMechanicFamily::TemptVoteReanimate),
    ("p2_b2_21_nyssa_sonic_booster_choose_targets", SharedMechanicFamily::SacrificeForTargetDraw),
    ("p2_b2_21_nyssa_sonic_booster_sac", SharedMechanicFamily::SacrificeForTargetDraw),
    ("p2_b2_51_ramirez_return", SharedMechanicFamily::CombatDamageGraveyardReturn),
    ("p2_b6_27_elrond_lord_of_rivendell", SharedMechanicFamily::EtbScryAndRingTempt),
    ("p2_b5_31_rhinos_rampage", SharedMechanicFamily::BiteDamageWithArtifactDestroy),
    ("p2_b7_19_pollywog_symbiote_loot", SharedMechanicFamily::SpellCastLootTrigger),
    ("p2_b7_27_keral_keep_disciples", SharedMechanicFamily::PlaneswalkerLoyaltyBonus),
    ("p2_b3_16_sail_into_the_west_vote", SharedMechanicFamily::PlayerVoteDrawOrRegrow),
    ("p2_b2_14_last_night_together", SharedMechanicFamily::MultiCounterAndKeywordGrant),
    ("p2_b5_33_stunning_shot", SharedMechanicFamily::TapWithStunCounterAndDraw),
    ("p2_b4_53_mystic_barrier_choose", SharedMechanicFamily::DirectionalAttackRestriction),
    ("p2_b7_14_prismari_apprentice", SharedMechanicFamily::SpellCastMagecraftEvasion),
    ("p2_b7_12_graven_lore", SharedMechanicFamily::SnowScaledScryAndDraw),
    ("p2_b6_44_talon_of_pain_activate", SharedMechanicFamily::DamageCounterAccumulator),
    ("p2_b6_44_talon_of_pain_trigger", SharedMechanicFamily::DamageCounterAccumulator),
    ("p2_b2_20_bill_potts_copy", SharedMechanicFamily::TargetedSpellOrAbilityCopy),
    ("p2_b2_39_bronzebeak_foragers_activate", SharedMechanicFamily::ExileLinkedBatch),
    ("p2_b3_24_expand_the_sphere", SharedMechanicFamily::LandSearchOrProliferate),
    ("p2_b3_24_expand_the_sphere_proliferate", SharedMechanicFamily::LandSearchOrProliferate),
    ("p2_b6_43_crypt_rats", SharedMechanicFamily::SymmetricDamageSweep),
    ("p2_b6_34_volcanic_spite", SharedMechanicFamily::DirectDamageWithTuckDraw),
    ("p2_b5_40_mikey_mona_counters", SharedMechanicFamily::EtbCounterOrRegrow),
    ("p2_b5_40_mikey_mona_etb", SharedMechanicFamily::EtbCounterOrRegrow),
    ("p2_b5_40_mikey_mona_regrow", SharedMechanicFamily::EtbCounterOrRegrow),
    ("p2_b2_13_ensnared_mara_choice", SharedMechanicFamily::OpponentImpulseOrDamageChoice),
    ("p2_b3_47_jailbreak", SharedMechanicFamily::SymmetricGraveyardReanimate),
    ("p2_b6_57_voltage_surge", SharedMechanicFamily::SacrificeBoostedDamage),
    ("p2_b7_10_exponential_growth", SharedMechanicFamily::RepeatedPowerDoubling),
    ("p2_b2_28_heaven_sent_ch3", SharedMechanicFamily::SagaChapterExileOrWin),
    ("p2_b3_48_master_of_ceremonies", SharedMechanicFamily::OpponentResourceVote),
    ("p2_b3_32_chaos_mutation", SharedMechanicFamily::DestroyAndPolymorphReveal),
    ("p2_b3_38_triarch_stalker_relay", SharedMechanicFamily::CombatDamagePlayerRelay),
    ("p2_b4_53_order_of_succession_direction", SharedMechanicFamily::DirectionalPermanentRotation),
    ("p2_b6_55_cry_of_the_carnarium", SharedMechanicFamily::MassShrinkWithExileReplacement),
    ("p2_b3_41_psionic_ritual_exile_self", SharedMechanicFamily::GraveyardCopyAndExileSelf),
    ("p2_b3_41_psionic_ritual_replicate", SharedMechanicFamily::GraveyardCopyAndExileSelf),
    ("p2_b3_41_psionic_ritual_resolve", SharedMechanicFamily::GraveyardCopyAndExileSelf),
    ("p2_b2_11_cult_of_skaro_attack", SharedMechanicFamily::AttackRandomModeBranch),
    ("p2_b2_06_next_face_down_cost_reduction", SharedMechanicFamily::NextSpellCostReduction),
    ("p2_b2_43_adipose_offspring_etb", SharedMechanicFamily::EtbDynamicTokenCreation),
    ("p2_b2_32_vault_87_ch2", SharedMechanicFamily::SagaChapterControlOrDraw),
];

pub fn classify_bulk_p2_01_op(op: &str) -> Option<SharedMechanicFamily> {
    BULK_P2_01_OP_CLASSIFICATIONS
        .iter()
        .find_map(|(name, family)| (*name == op).then_some(*family))
}

// ---------------------------------------------------------------------------
// Strict Nested Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicMillCountSpec {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: u32,
}

pub fn parse_dynamic_mill_count_spec(node: &Value) -> LoweringResult<DynamicMillCountSpec> {
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("mill_count must be a JSON object")
    })?;
    if !has_exact_keys(map, DYNAMIC_MILL_COUNT_KEYS) {
        return Err(LoweringError::native(format!(
            "mill_count keys mismatch; expected {DYNAMIC_MILL_COUNT_KEYS:?}"
        )));
    }
    serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("mill_count strict decode failed: {err}"))
    })
}

// ---------------------------------------------------------------------------
// Strict Per-Opcode Legacy Specs (52 ops, 45 cards)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B527DoormanSpec {
    pub forbidden_blocker_subtypes: Vec<String>,
    pub max_blocker_power: i64,
    pub op: String,
    pub p2_b5_27_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_27_doorman_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B527DoormanSpec> {
    parse_strict(schema_version, node, "p2_b5_27_doorman", P2_B5_27_DOORMAN_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B224ForetoldSoldierExileForetoldSpec {
    pub op: String,
    pub p2_b2_24_version: u32,
}

pub fn parse_p2_b2_24_foretold_soldier_exile_foretold_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B224ForetoldSoldierExileForetoldSpec> {
    parse_strict(schema_version, node, "p2_b2_24_foretold_soldier_exile_foretold", P2_B2_24_FORETOLD_SOLDIER_EXILE_FORETOLD_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B651EngulfingSlagwurmSpec {
    pub op: String,
    pub p2_b6_51_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_51_engulfing_slagwurm_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B651EngulfingSlagwurmSpec> {
    parse_strict(schema_version, node, "p2_b6_51_engulfing_slagwurm", P2_B6_51_ENGULFING_SLAGWURM_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B702VenomConnoisseurSpec {
    pub op: String,
    pub p2_b7_02_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_02_venom_connoisseur_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B702VenomConnoisseurSpec> {
    parse_strict(schema_version, node, "p2_b7_02_venom_connoisseur", P2_B7_02_VENOM_CONNOISSEUR_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B313ElvenFarsightResolveSpec {
    pub op: String,
    pub p2_b3_13_version: u32,
    pub player: String,
    pub scry_count: i64,
}

pub fn parse_p2_b3_13_elven_farsight_resolve_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B313ElvenFarsightResolveSpec> {
    parse_strict(schema_version, node, "p2_b3_13_elven_farsight_resolve", P2_B3_13_ELVEN_FARSIGHT_RESOLVE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B647BlessedDefianceSpec {
    pub op: String,
    pub p2_b6_47_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_47_blessed_defiance_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B647BlessedDefianceSpec> {
    parse_strict(schema_version, node, "p2_b6_47_blessed_defiance", P2_B6_47_BLESSED_DEFIANCE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B712KarfellHarbingerSpec {
    pub op: String,
    pub p2_b7_12_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_12_karfell_harbinger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B712KarfellHarbingerSpec> {
    parse_strict(schema_version, node, "p2_b7_12_karfell_harbinger", P2_B7_12_KARFELL_HARBINGER_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B624AfterlifeInsuranceSpec {
    pub op: String,
    pub p2_b6_24_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_24_afterlife_insurance_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B624AfterlifeInsuranceSpec> {
    parse_strict(schema_version, node, "p2_b6_24_afterlife_insurance", P2_B6_24_AFTERLIFE_INSURANCE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B620NoWitnessesSpec {
    pub op: String,
    pub p2_b6_20_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_20_no_witnesses_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B620NoWitnessesSpec> {
    parse_strict(schema_version, node, "p2_b6_20_no_witnesses", P2_B6_20_NO_WITNESSES_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B251CyberControllerEtbSpec {
    pub controller: String,
    pub mill_count: DynamicMillCountSpec,
    pub op: String,
    pub p2_b2_51_version: u32,
}

pub fn parse_p2_b2_51_cyber_controller_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B251CyberControllerEtbSpec> {
    ensure_schema_v6(schema_version, "p2_b2_51_cyber_controller_etb")?;
    let map = expect_exact_object(node, "p2_b2_51_cyber_controller_etb", P2_B2_51_CYBER_CONTROLLER_ETB_KEYS)?;
    let _ = parse_dynamic_mill_count_spec(map.get("mill_count").expect("checked"))?;
    parse_strict(schema_version, node, "p2_b2_51_cyber_controller_etb", P2_B2_51_CYBER_CONTROLLER_ETB_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B455TemptWithImmortalitySpec {
    pub op: String,
    pub p2_b4_55_version: u32,
    pub player: String,
}

pub fn parse_p2_b4_55_tempt_with_immortality_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B455TemptWithImmortalitySpec> {
    parse_strict(schema_version, node, "p2_b4_55_tempt_with_immortality", P2_B4_55_TEMPT_WITH_IMMORTALITY_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B221NyssaSonicBoosterChooseTargetsSpec {
    pub op: String,
    pub p2_b2_21_version: u32,
}

pub fn parse_p2_b2_21_nyssa_sonic_booster_choose_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B221NyssaSonicBoosterChooseTargetsSpec> {
    parse_strict(schema_version, node, "p2_b2_21_nyssa_sonic_booster_choose_targets", P2_B2_21_NYSSA_SONIC_BOOSTER_CHOOSE_TARGETS_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B221NyssaSonicBoosterSacSpec {
    pub op: String,
    pub p2_b2_21_version: u32,
}

pub fn parse_p2_b2_21_nyssa_sonic_booster_sac_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B221NyssaSonicBoosterSacSpec> {
    parse_strict(schema_version, node, "p2_b2_21_nyssa_sonic_booster_sac", P2_B2_21_NYSSA_SONIC_BOOSTER_SAC_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B251RamirezReturnSpec {
    pub controller: String,
    pub op: String,
    pub p2_b2_51_version: u32,
}

pub fn parse_p2_b2_51_ramirez_return_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B251RamirezReturnSpec> {
    parse_strict(schema_version, node, "p2_b2_51_ramirez_return", P2_B2_51_RAMIREZ_RETURN_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B627ElrondLordOfRivendellSpec {
    pub op: String,
    pub p2_b6_27_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_27_elrond_lord_of_rivendell_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B627ElrondLordOfRivendellSpec> {
    parse_strict(schema_version, node, "p2_b6_27_elrond_lord_of_rivendell", P2_B6_27_ELROND_LORD_OF_RIVENDELL_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B531RhinosRampageSpec {
    pub op: String,
    pub p2_b5_31_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_31_rhinos_rampage_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B531RhinosRampageSpec> {
    parse_strict(schema_version, node, "p2_b5_31_rhinos_rampage", P2_B5_31_RHINOS_RAMPAGE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B719PollywogSymbioteLootSpec {
    pub op: String,
    pub p2_b7_19_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_19_pollywog_symbiote_loot_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B719PollywogSymbioteLootSpec> {
    parse_strict(schema_version, node, "p2_b7_19_pollywog_symbiote_loot", P2_B7_19_POLLYWOG_SYMBIOTE_LOOT_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B727KeralKeepDisciplesSpec {
    pub op: String,
    pub p2_b7_27_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_27_keral_keep_disciples_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B727KeralKeepDisciplesSpec> {
    parse_strict(schema_version, node, "p2_b7_27_keral_keep_disciples", P2_B7_27_KERAL_KEEP_DISCIPLES_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B316SailIntoTheWestVoteSpec {
    pub controller: String,
    pub op: String,
    pub p2_b3_16_version: u32,
}

pub fn parse_p2_b3_16_sail_into_the_west_vote_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B316SailIntoTheWestVoteSpec> {
    parse_strict(schema_version, node, "p2_b3_16_sail_into_the_west_vote", P2_B3_16_SAIL_INTO_THE_WEST_VOTE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B214LastNightTogetherSpec {
    pub counters: i64,
    pub keywords: Vec<String>,
    pub op: String,
    pub p2_b2_14_version: u32,
}

pub fn parse_p2_b2_14_last_night_together_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B214LastNightTogetherSpec> {
    parse_strict(schema_version, node, "p2_b2_14_last_night_together", P2_B2_14_LAST_NIGHT_TOGETHER_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B533StunningShotSpec {
    pub op: String,
    pub p2_b5_33_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_33_stunning_shot_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B533StunningShotSpec> {
    parse_strict(schema_version, node, "p2_b5_33_stunning_shot", P2_B5_33_STUNNING_SHOT_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B453MysticBarrierChooseSpec {
    pub op: String,
    pub p2_b4_53_version: u32,
    pub player: String,
}

pub fn parse_p2_b4_53_mystic_barrier_choose_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B453MysticBarrierChooseSpec> {
    parse_strict(schema_version, node, "p2_b4_53_mystic_barrier_choose", P2_B4_53_MYSTIC_BARRIER_CHOOSE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B714PrismariApprenticeSpec {
    pub op: String,
    pub p2_b7_14_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_14_prismari_apprentice_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B714PrismariApprenticeSpec> {
    parse_strict(schema_version, node, "p2_b7_14_prismari_apprentice", P2_B7_14_PRISMARI_APPRENTICE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B712GravenLoreSpec {
    pub op: String,
    pub p2_b7_12_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_12_graven_lore_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B712GravenLoreSpec> {
    parse_strict(schema_version, node, "p2_b7_12_graven_lore", P2_B7_12_GRAVEN_LORE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B644TalonOfPainActivateSpec {
    pub op: String,
    pub p2_b6_44_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_44_talon_of_pain_activate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B644TalonOfPainActivateSpec> {
    parse_strict(schema_version, node, "p2_b6_44_talon_of_pain_activate", P2_B6_44_TALON_OF_PAIN_ACTIVATE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B644TalonOfPainTriggerSpec {
    pub op: String,
    pub p2_b6_44_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_44_talon_of_pain_trigger_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B644TalonOfPainTriggerSpec> {
    parse_strict(schema_version, node, "p2_b6_44_talon_of_pain_trigger", P2_B6_44_TALON_OF_PAIN_TRIGGER_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B220BillPottsCopySpec {
    pub op: String,
    pub p2_b2_20_version: u32,
}

pub fn parse_p2_b2_20_bill_potts_copy_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B220BillPottsCopySpec> {
    parse_strict(schema_version, node, "p2_b2_20_bill_potts_copy", P2_B2_20_BILL_POTTS_COPY_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B239BronzebeakForagersActivateSpec {
    pub op: String,
    pub p2_b2_39_version: u32,
    pub player: String,
}

pub fn parse_p2_b2_39_bronzebeak_foragers_activate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B239BronzebeakForagersActivateSpec> {
    parse_strict(schema_version, node, "p2_b2_39_bronzebeak_foragers_activate", P2_B2_39_BRONZEBEAK_FORAGERS_ACTIVATE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B324ExpandTheSphereSpec {
    pub op: String,
    pub p2_b3_24_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_24_expand_the_sphere_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B324ExpandTheSphereSpec> {
    parse_strict(schema_version, node, "p2_b3_24_expand_the_sphere", P2_B3_24_EXPAND_THE_SPHERE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B324ExpandTheSphereProliferateSpec {
    pub op: String,
    pub p2_b3_24_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_24_expand_the_sphere_proliferate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B324ExpandTheSphereProliferateSpec> {
    parse_strict(schema_version, node, "p2_b3_24_expand_the_sphere_proliferate", P2_B3_24_EXPAND_THE_SPHERE_PROLIFERATE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B643CryptRatsSpec {
    pub op: String,
    pub p2_b6_43_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_43_crypt_rats_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B643CryptRatsSpec> {
    parse_strict(schema_version, node, "p2_b6_43_crypt_rats", P2_B6_43_CRYPT_RATS_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B634VolcanicSpiteSpec {
    pub op: String,
    pub p2_b6_34_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_34_volcanic_spite_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B634VolcanicSpiteSpec> {
    parse_strict(schema_version, node, "p2_b6_34_volcanic_spite", P2_B6_34_VOLCANIC_SPITE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B540MikeyMonaCountersSpec {
    pub counter_count: i64,
    pub op: String,
    pub p2_b5_40_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_40_mikey_mona_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B540MikeyMonaCountersSpec> {
    parse_strict(schema_version, node, "p2_b5_40_mikey_mona_counters", P2_B5_40_MIKEY_MONA_COUNTERS_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B540MikeyMonaEtbSpec {
    pub op: String,
    pub p2_b5_40_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_40_mikey_mona_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B540MikeyMonaEtbSpec> {
    parse_strict(schema_version, node, "p2_b5_40_mikey_mona_etb", P2_B5_40_MIKEY_MONA_ETB_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B540MikeyMonaRegrowSpec {
    pub op: String,
    pub p2_b5_40_version: u32,
    pub player: String,
}

pub fn parse_p2_b5_40_mikey_mona_regrow_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B540MikeyMonaRegrowSpec> {
    parse_strict(schema_version, node, "p2_b5_40_mikey_mona_regrow", P2_B5_40_MIKEY_MONA_REGROW_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B213EnsnaredMaraChoiceSpec {
    pub op: String,
    pub p2_b2_13_version: u32,
    pub player: String,
}

pub fn parse_p2_b2_13_ensnared_mara_choice_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B213EnsnaredMaraChoiceSpec> {
    parse_strict(schema_version, node, "p2_b2_13_ensnared_mara_choice", P2_B2_13_ENSNARED_MARA_CHOICE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B347JailbreakSpec {
    pub op: String,
    pub p2_b3_47_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_47_jailbreak_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B347JailbreakSpec> {
    parse_strict(schema_version, node, "p2_b3_47_jailbreak", P2_B3_47_JAILBREAK_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B657VoltageSurgeSpec {
    pub op: String,
    pub p2_b6_57_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_57_voltage_surge_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B657VoltageSurgeSpec> {
    parse_strict(schema_version, node, "p2_b6_57_voltage_surge", P2_B6_57_VOLTAGE_SURGE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B710ExponentialGrowthSpec {
    pub op: String,
    pub p2_b7_10_version: u32,
    pub player: String,
}

pub fn parse_p2_b7_10_exponential_growth_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B710ExponentialGrowthSpec> {
    parse_strict(schema_version, node, "p2_b7_10_exponential_growth", P2_B7_10_EXPONENTIAL_GROWTH_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B228HeavenSentCh3Spec {
    pub op: String,
    pub p2_b2_28_version: u32,
}

pub fn parse_p2_b2_28_heaven_sent_ch3_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B228HeavenSentCh3Spec> {
    parse_strict(schema_version, node, "p2_b2_28_heaven_sent_ch3", P2_B2_28_HEAVEN_SENT_CH3_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B348MasterOfCeremoniesSpec {
    pub op: String,
    pub p2_b3_48_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_48_master_of_ceremonies_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B348MasterOfCeremoniesSpec> {
    parse_strict(schema_version, node, "p2_b3_48_master_of_ceremonies", P2_B3_48_MASTER_OF_CEREMONIES_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B332ChaosMutationSpec {
    pub op: String,
    pub p2_b3_32_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_32_chaos_mutation_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B332ChaosMutationSpec> {
    parse_strict(schema_version, node, "p2_b3_32_chaos_mutation", P2_B3_32_CHAOS_MUTATION_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B338TriarchStalkerRelaySpec {
    pub op: String,
    pub p2_b3_38_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_38_triarch_stalker_relay_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B338TriarchStalkerRelaySpec> {
    parse_strict(schema_version, node, "p2_b3_38_triarch_stalker_relay", P2_B3_38_TRIARCH_STALKER_RELAY_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B453OrderOfSuccessionDirectionSpec {
    pub op: String,
    pub p2_b4_53_version: u32,
    pub player: String,
}

pub fn parse_p2_b4_53_order_of_succession_direction_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B453OrderOfSuccessionDirectionSpec> {
    parse_strict(schema_version, node, "p2_b4_53_order_of_succession_direction", P2_B4_53_ORDER_OF_SUCCESSION_DIRECTION_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B655CryOfTheCarnariumSpec {
    pub op: String,
    pub p2_b6_55_version: u32,
    pub player: String,
}

pub fn parse_p2_b6_55_cry_of_the_carnarium_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B655CryOfTheCarnariumSpec> {
    parse_strict(schema_version, node, "p2_b6_55_cry_of_the_carnarium", P2_B6_55_CRY_OF_THE_CARNARIUM_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualExileSelfSpec {
    pub op: String,
    pub p2_b3_41_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_41_psionic_ritual_exile_self_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B341PsionicRitualExileSelfSpec> {
    parse_strict(schema_version, node, "p2_b3_41_psionic_ritual_exile_self", P2_B3_41_PSIONIC_RITUAL_EXILE_SELF_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualReplicateSpec {
    pub op: String,
    pub p2_b3_41_version: u32,
    pub subtype: String,
}

pub fn parse_p2_b3_41_psionic_ritual_replicate_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B341PsionicRitualReplicateSpec> {
    parse_strict(schema_version, node, "p2_b3_41_psionic_ritual_replicate", P2_B3_41_PSIONIC_RITUAL_REPLICATE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B341PsionicRitualResolveSpec {
    pub op: String,
    pub p2_b3_41_version: u32,
    pub player: String,
}

pub fn parse_p2_b3_41_psionic_ritual_resolve_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B341PsionicRitualResolveSpec> {
    parse_strict(schema_version, node, "p2_b3_41_psionic_ritual_resolve", P2_B3_41_PSIONIC_RITUAL_RESOLVE_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B211CultOfSkaroAttackSpec {
    pub op: String,
    pub p2_b2_11_version: u32,
}

pub fn parse_p2_b2_11_cult_of_skaro_attack_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B211CultOfSkaroAttackSpec> {
    parse_strict(schema_version, node, "p2_b2_11_cult_of_skaro_attack", P2_B2_11_CULT_OF_SKARO_ATTACK_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B206NextFaceDownCostReductionSpec {
    pub amount: i64,
    pub op: String,
    pub p2_b2_06_version: u32,
}

pub fn parse_p2_b2_06_next_face_down_cost_reduction_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B206NextFaceDownCostReductionSpec> {
    parse_strict(schema_version, node, "p2_b2_06_next_face_down_cost_reduction", P2_B2_06_NEXT_FACE_DOWN_COST_REDUCTION_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B243AdiposeOffspringEtbSpec {
    pub op: String,
    pub p2_b2_43_version: u32,
    pub player: String,
}

pub fn parse_p2_b2_43_adipose_offspring_etb_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B243AdiposeOffspringEtbSpec> {
    parse_strict(schema_version, node, "p2_b2_43_adipose_offspring_etb", P2_B2_43_ADIPOSE_OFFSPRING_ETB_KEYS)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B232Vault87Ch2Spec {
    pub op: String,
    pub p2_b2_32_version: u32,
}

pub fn parse_p2_b2_32_vault_87_ch2_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B232Vault87Ch2Spec> {
    parse_strict(schema_version, node, "p2_b2_32_vault_87_ch2", P2_B2_32_VAULT_87_CH2_KEYS)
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
        let node = json!({"forbidden_blocker_subtypes": ["wall"], "max_blocker_power": 2, "op": "p2_b5_27_doorman", "p2_b5_27_version": 1, "player": "$controller"});
        assert!(parse_p2_b5_27_doorman_spec(5, &node).is_err());
        assert!(parse_p2_b5_27_doorman_spec(6, &node).is_ok());
    }

    #[test]
    fn has_exact_keys_rejects_missing_and_extra_keys() {
        let ok_val = json!({"op": "x", "p2_b2_24_version": 1});
        let miss_val = json!({"op": "x"});
        let extra_val = json!({"op": "x", "p2_b2_24_version": 1, "extra": true});
        assert!(has_exact_keys(ok_val.as_object().unwrap(), P2_B2_24_FORETOLD_SOLDIER_EXILE_FORETOLD_KEYS));
        assert!(!has_exact_keys(miss_val.as_object().unwrap(), P2_B2_24_FORETOLD_SOLDIER_EXILE_FORETOLD_KEYS));
        assert!(!has_exact_keys(extra_val.as_object().unwrap(), P2_B2_24_FORETOLD_SOLDIER_EXILE_FORETOLD_KEYS));
    }

    #[test]
    fn parses_blocker_restriction_spec() {
        let node = json!({"forbidden_blocker_subtypes": ["wall"], "max_blocker_power": 2, "op": "p2_b5_27_doorman", "p2_b5_27_version": 1, "player": "$controller"});
        let spec = parse_p2_b5_27_doorman_spec(6, &node).unwrap();
        assert_eq!(spec.max_blocker_power, 2);
        assert_eq!(spec.forbidden_blocker_subtypes, vec!["wall"]);
        assert_eq!(spec.player, "$controller");
    }

    #[test]
    fn parses_nested_dynamic_mill_count_spec() {
        let node = json!({"controller": "$controller", "mill_count": {"coefficient": 1, "kind": "source_entry_x_amount", "schema_version": 1}, "op": "p2_b2_51_cyber_controller_etb", "p2_b2_51_version": 1});
        let spec = parse_p2_b2_51_cyber_controller_etb_spec(6, &node).unwrap();
        assert_eq!(spec.mill_count.kind, "source_entry_x_amount");
        assert_eq!(spec.mill_count.coefficient, 1);
        assert_eq!(spec.mill_count.schema_version, 1);
    }

    #[test]
    fn parses_multi_counter_and_keyword_grant_spec() {
        let node = json!({"counters": 2, "keywords": ["Vigilance", "Indestructible", "Haste"], "op": "p2_b2_14_last_night_together", "p2_b2_14_version": 1});
        let spec = parse_p2_b2_14_last_night_together_spec(6, &node).unwrap();
        assert_eq!(spec.counters, 2);
        assert_eq!(spec.keywords, vec!["Vigilance", "Indestructible", "Haste"]);
    }

    #[test]
    fn parses_scry_and_counter_count_specs() {
        let scry_node = json!({"op": "p2_b3_13_elven_farsight_resolve", "p2_b3_13_version": 1, "player": "$controller", "scry_count": 3});
        let scry = parse_p2_b3_13_elven_farsight_resolve_spec(6, &scry_node).unwrap();
        assert_eq!(scry.scry_count, 3);
        let ctr_node = json!({"counter_count": 2, "op": "p2_b5_40_mikey_mona_counters", "p2_b5_40_version": 1, "player": "$controller"});
        let ctr = parse_p2_b5_40_mikey_mona_counters_spec(6, &ctr_node).unwrap();
        assert_eq!(ctr.counter_count, 2);
    }

    #[test]
    fn parses_subtype_and_cost_reduction_specs() {
        let rep_node = json!({"op": "p2_b3_41_psionic_ritual_replicate", "p2_b3_41_version": 1, "subtype": "horror"});
        let rep = parse_p2_b3_41_psionic_ritual_replicate_spec(6, &rep_node).unwrap();
        assert_eq!(rep.subtype, "horror");
        let red_node = json!({"amount": 3, "op": "p2_b2_06_next_face_down_cost_reduction", "p2_b2_06_version": 1});
        let red = parse_p2_b2_06_next_face_down_cost_reduction_spec(6, &red_node).unwrap();
        assert_eq!(red.amount, 3);
    }

    #[test]
    fn parses_minimal_and_player_marker_specs() {
        let m_node = json!({"op": "p2_b2_24_foretold_soldier_exile_foretold", "p2_b2_24_version": 1});
        assert!(parse_p2_b2_24_foretold_soldier_exile_foretold_spec(6, &m_node).is_ok());
        let p_node = json!({"op": "p2_b6_51_engulfing_slagwurm", "p2_b6_51_version": 1, "player": "$controller"});
        let p = parse_p2_b6_51_engulfing_slagwurm_spec(6, &p_node).unwrap();
        assert_eq!(p.player, "$controller");
    }

    #[test]
    fn rejects_extra_field_and_wrong_op() {
        let extra = json!({"op": "p2_b6_51_engulfing_slagwurm", "p2_b6_51_version": 1, "player": "$controller", "unknown": 1});
        assert!(parse_p2_b6_51_engulfing_slagwurm_spec(6, &extra).is_err());
        let wrong_op = json!({"op": "other_op", "p2_b6_51_version": 1, "player": "$controller"});
        assert!(parse_p2_b6_51_engulfing_slagwurm_spec(6, &wrong_op).is_err());
    }

    #[test]
    fn classifies_all_ops_into_neutral_shared_mechanic_families() {
        assert_eq!(BULK_P2_01_OP_CLASSIFICATIONS.len(), 52);
        for (op, expected) in BULK_P2_01_OP_CLASSIFICATIONS {
            assert_eq!(classify_bulk_p2_01_op(op), Some(*expected));
        }
        assert_eq!(classify_bulk_p2_01_op("unknown_op"), None);
    }
}
