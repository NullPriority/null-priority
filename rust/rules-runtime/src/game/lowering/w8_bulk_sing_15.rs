//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `c`/`d`,
//! sorted ascending, slice `[45:90]`, skipping all opcodes/cards already in
//! sibling `w8_*.rs` modules), joined against `corpus_enriched_jsonl`
//! (45/45 matched; see `w8_reports/w8u_07_bulk_sing_15.json`).
//!
//! Covered singleton specs (45 distinct blocker keys, 45 unique cards):
//!  1. `crew-and-saddle-toughness-contribution-v1` (template_id, oracle `c4272676...`) -> `CrewAndSaddleToughnessContributionV1Spec`
//!  2. `counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2` (template_id, oracle `c4485bf9...`) -> `CounterTargetInstantSpellSorcerySpellOrTriggSpec`
//!  3. `destroy-creature-or-planeswalker-then-paid-convoke-connive-v1` (template_id, oracle `c4660b3c...`) -> `DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec`
//!  4. `declare-attackers-entry-reselect-batch-v1` (template_id, oracle `c47050c2...`) -> `DeclareAttackersEntryReselectBatchV1Spec`
//!  5. `whole-hand-discard-result-draw-v2` (template_id, oracle `c527eb80...`) -> `WholeHandDiscardResultDrawV2Spec`
//!  6. `fixed-nonrepeating-modal-939de4d883d70ebc-v1` (template_id, oracle `c52e4704...`) -> `FixedNonrepeatingModal939de4d883d70ebcV1Spec`
//!  7. `source-power-controller-block-prohibition-v1` (template_id, oracle `c549b0fd...`) -> `SourcePowerControllerBlockProhibitionV1Spec`
//!  8. `draw-opposing-hand-excess-v1` (template_id, oracle `c57ee68e...`) -> `DrawOpposingHandExcessV1Spec`
//!  9. `optional-temporary-as-unblocked-rule-v1` (template_id, oracle `c5866507...`) -> `OptionalTemporaryAsUnblockedRuleV1Spec`
//! 10. `p2-b5-40-manhole-missile-v1` (template_id, oracle `c596b847...`) -> `P2B540ManholeMissileV1Spec`
//! 11. `owned-commander-entry-and-delayed-return-v1` (template_id, oracle `c5abd58f...`) -> `OwnedCommanderEntryAndDelayedReturnV1Spec`
//! 12. `p2-b6-23-battlefield-improvisation-v1` (template_id, oracle `c5b85aa7...`) -> `P2B623BattlefieldImprovisationV1Spec`
//! 13. `conditional-source-exile-cast-incarnation-v1` (template_id, oracle `c5c2d209...`) -> `ConditionalSourceExileCastIncarnationV1Spec`
//! 14. `exile-two-face-down-piles-opponent-choice-v1` (template_id, oracle `c5cbd852...`) -> `ExileTwoFaceDownPilesOpponentChoiceV1Spec`
//! 15. `destroy-fixed-set-b4ecb92b51e8cebd-v1` (template_id, oracle `c5e817f9...`) -> `DestroyFixedSetB4ecb92b51e8cebdV1Spec`
//! 16. `create-fixed-creature-token-v2-then-haste-v1` (template_id, oracle `c5ee72d5...`) -> `CreateFixedCreatureTokenV2ThenHasteV1Spec`
//! 17. `p2-b3-49-parnesse-tax-trigger-v1` (template_id, oracle `c6040e8d...`) -> `P2B349ParnesseTaxTriggerV1Spec`
//! 18. `spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1` (template_id, oracle `c62b5c22...`) -> `SpellAdditionalCostFixedAlternativeFixedLifeSpec`
//! 19. `p2-b6-46-ob-nixiliss-cruelty-v1` (template_id, oracle `c638957f...`) -> `P2B646ObNixilissCrueltyV1Spec`
//! 20. `linked-graveyard-exile-activation-v1` (template_id, oracle `c640654c...`) -> `LinkedGraveyardExileActivationV1Spec`
//! 21. `fixed-entwine-modal-0ab8f7555b910654-v1` (template_id, oracle `c65dc9cb...`) -> `FixedEntwineModal0ab8f7555b910654V1Spec`
//! 22. `fixed-defender-declaration-draw-v1` (template_id, oracle `c6639b52...`) -> `FixedDefenderDeclarationDrawV1Spec`
//! 23. `fixed-global-token-quantity-replacement-v1` (template_id, oracle `c665544f...`) -> `FixedGlobalTokenQuantityReplacementV1Spec`
//! 24. `draw-target-hand-count-v1` (template_id, oracle `c6815bbb...`) -> `DrawTargetHandCountV1Spec`
//! 25. `p2-b7-41-cerebral-vortex-v1` (template_id, oracle `c68b4003...`) -> `P2B741CerebralVortexV1Spec`
//! 26. `p2-b1-15-synth-attack-exile-energy-or-play-v1` (template_id, oracle `c68f09d8...`) -> `P2B115SynthAttackExileEnergyOrPlayV1Spec`
//! 27. `source-counter-threshold-hand-graveyard-reset-v1` (template_id, oracle `c68faebc...`) -> `SourceCounterThresholdHandGraveyardResetV1Spec`
//! 28. `p2-b7-34-rakdos-roustabout-blocked-v1` (template_id, oracle `c696d82e...`) -> `P2B734RakdosRoustaboutBlockedV1Spec`
//! 29. `other_designated_player_loss` (effect_op, oracle `c6aadaf0...`) -> `OtherDesignatedPlayerLossSpec`
//! 30. `slavering-nulls-swamp-combat-discard-v1` (template_id, oracle `c6d39445...`) -> `SlaveringNullsSwampCombatDiscardV1Spec`
//! 31. `return-own-permanent-from-current-battlefield-arrival-v1` (template_id, oracle `c6dc70de...`) -> `ReturnOwnPermanentFromCurrentBattlefieldArriSpec`
//! 32. `mill-drain-lilianas-indignation-v1` (template_id, oracle `c724dd2e...`) -> `MillDrainLilianasIndignationV1Spec`
//! 33. `ability.static.trigger-participation-dungeon-room.v2` (handler_id, oracle `c7371040...`) -> `AbilityStaticTriggerParticipationDungeonRoomSpec`
//! 34. `entry-phase-out-until-source-departs-v1` (template_id, oracle `c753e9e3...`) -> `EntryPhaseOutUntilSourceDepartsV1Spec`
//! 35. `graveyard-exile-zombie-copy-token-v2` (template_id, oracle `c75e55f2...`) -> `GraveyardExileZombieCopyTokenV2Spec`
//! 36. `fixed-entwine-modal-4eb673a7f3304b66-v1` (template_id, oracle `c77c3618...`) -> `FixedEntwineModal4eb673a7f3304b66V1Spec`
//! 37. `private-hand-bottom-exile-play-v1` (template_id, oracle `c7aecca5...`) -> `PrivateHandBottomExilePlayV1Spec`
//! 38. `destroy-fixed-set-eb1a923ced74b2c9-v1` (template_id, oracle `c7b088d6...`) -> `DestroyFixedSetEb1a923ced74b2c9V1Spec`
//! 39. `entry-phase-out-source-and-optional-controlled-creature-v1` (template_id, oracle `c7c529c4...`) -> `EntryPhaseOutSourceAndOptionalControlledCreaSpec`
//! 40. `exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1` (template_id, oracle `c7d8beb6...`) -> `ExileTargetCardFromPublicGraveyardV1FixedUpTSpec`
//! 41. `p2-b6-32-pippins-bravery-v1` (template_id, oracle `c7ec52b1...`) -> `P2B632PippinsBraveryV1Spec`
//! 42. `linked-entry-player-graveyard-definition-v1` (template_id, oracle `c7f1a49a...`) -> `LinkedEntryPlayerGraveyardDefinitionV1Spec`
//! 43. `announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2` (template_id, oracle `c8119ebe...`) -> `AnnouncedManaValueTargetV1DestroyTargetArtifSpec`
//! 44. `fixed-typed-effect-opponent-damage-untapped-source-draw-v1` (template_id, oracle `c82091b2...`) -> `FixedTypedEffectOpponentDamageUntappedSourceSpec`
//! 45. `spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1` (template_id, oracle `c82cc78b...`) -> `SpellAdditionalCostSacrificeCreatureAnnounceSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec, exact-key
//! checks via local 2-arg `has_exact_keys`, and explicit `schema_version >= 6`
//! gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_15;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` / lowering dispatch when `ctx.schema_version >= 6`,
//!    route each key above to its corresponding
//!    `super::w8_bulk_sing_15::parse_<key>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_15_SCHEMA_VERSION: u16 = 6;

const K01_CREWANDSADDLETOUGHNESSCONTRIBUTIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K02_COUNTERTARGETINSTANTSPELLSORCERYSPELLORTRIGGSPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K03_DESTROYCREATUREORPLANESWALKERTHENPAIDCONVOKESPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K04_DECLAREATTACKERSENTRYRESELECTBATCHV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K05_WHOLEHANDDISCARDRESULTDRAWV2SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K06_FIXEDNONREPEATINGMODAL939DE4D883D70EBCV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K07_SOURCEPOWERCONTROLLERBLOCKPROHIBITIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K08_DRAWOPPOSINGHANDEXCESSV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K09_OPTIONALTEMPORARYASUNBLOCKEDRULEV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K10_P2B540MANHOLEMISSILEV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K11_OWNEDCOMMANDERENTRYANDDELAYEDRETURNV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K12_P2B623BATTLEFIELDIMPROVISATIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K13_CONDITIONALSOURCEEXILECASTINCARNATIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K14_EXILETWOFACEDOWNPILESOPPONENTCHOICEV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K15_DESTROYFIXEDSETB4ECB92B51E8CEBDV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "card_program_admission", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K16_CREATEFIXEDCREATURETOKENV2THENHASTEV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "card_program_admission", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K17_P2B349PARNESSETAXTRIGGERV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K18_SPELLADDITIONALCOSTFIXEDALTERNATIVEFIXEDLIFESPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "card_program_admission", "dependency_trust", "face_id", "requires_complete_card_program", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K19_P2B646OBNIXILISSCRUELTYV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K20_LINKEDGRAVEYARDEXILEACTIVATIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K21_FIXEDENTWINEMODAL0AB8F7555B910654V1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K22_FIXEDDEFENDERDECLARATIONDRAWV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K23_FIXEDGLOBALTOKENQUANTITYREPLACEMENTV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K24_DRAWTARGETHANDCOUNTV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K25_P2B741CEREBRALVORTEXV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K26_P2B115SYNTHATTACKEXILEENERGYORPLAYV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K27_SOURCECOUNTERTHRESHOLDHANDGRAVEYARDRESETV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K28_P2B734RAKDOSROUSTABOUTBLOCKEDV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K29_OTHERDESIGNATEDPLAYERLOSSSPEC_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K30_SLAVERINGNULLSSWAMPCOMBATDISCARDV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K31_RETURNOWNPERMANENTFROMCURRENTBATTLEFIELDARRISPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K32_MILLDRAINLILIANASINDIGNATIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K33_ABILITYSTATICTRIGGERPARTICIPATIONDUNGEONROOMSPEC_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const K34_ENTRYPHASEOUTUNTILSOURCEDEPARTSV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K35_GRAVEYARDEXILEZOMBIECOPYTOKENV2SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K36_FIXEDENTWINEMODAL4EB673A7F3304B66V1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K37_PRIVATEHANDBOTTOMEXILEPLAYV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K38_DESTROYFIXEDSETEB1A923CED74B2C9V1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K39_ENTRYPHASEOUTSOURCEANDOPTIONALCONTROLLEDCREASPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K40_EXILETARGETCARDFROMPUBLICGRAVEYARDV1FIXEDUPTSPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K41_P2B632PIPPINSBRAVERYV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K42_LINKEDENTRYPLAYERGRAVEYARDDEFINITIONV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K43_ANNOUNCEDMANAVALUETARGETV1DESTROYTARGETARTIFSPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "card_program_admission", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K44_FIXEDTYPEDEFFECTOPPONENTDAMAGEUNTAPPEDSOURCESPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K45_SPELLADDITIONALCOSTSACRIFICECREATUREANNOUNCESPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewAndSaddleToughnessContributionV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterTargetInstantSpellSorcerySpellOrTriggSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeclareAttackersEntryReselectBatchV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct WholeHandDiscardResultDrawV2Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNonrepeatingModal939de4d883d70ebcV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourcePowerControllerBlockProhibitionV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawOpposingHandExcessV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalTemporaryAsUnblockedRuleV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B540ManholeMissileV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OwnedCommanderEntryAndDelayedReturnV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B623BattlefieldImprovisationV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalSourceExileCastIncarnationV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTwoFaceDownPilesOpponentChoiceV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyFixedSetB4ecb92b51e8cebdV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: Value,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateFixedCreatureTokenV2ThenHasteV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: Value,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B349ParnesseTaxTriggerV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostFixedAlternativeFixedLifeSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: Value,
    pub dependency_trust: String,
    pub face_id: String,
    pub requires_complete_card_program: bool,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B646ObNixilissCrueltyV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedGraveyardExileActivationV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwineModal0ab8f7555b910654V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedDefenderDeclarationDrawV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedGlobalTokenQuantityReplacementV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawTargetHandCountV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B741CerebralVortexV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B115SynthAttackExileEnergyOrPlayV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCounterThresholdHandGraveyardResetV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B734RakdosRoustaboutBlockedV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OtherDesignatedPlayerLossSpec {
    pub amount: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SlaveringNullsSwampCombatDiscardV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnOwnPermanentFromCurrentBattlefieldArriSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillDrainLilianasIndignationV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationDungeonRoomSpec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryPhaseOutUntilSourceDepartsV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardExileZombieCopyTokenV2Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEntwineModal4eb673a7f3304b66V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrivateHandBottomExilePlayV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyFixedSetEb1a923ced74b2c9V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryPhaseOutSourceAndOptionalControlledCreaSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTargetCardFromPublicGraveyardV1FixedUpTSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B632PippinsBraveryV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedEntryPlayerGraveyardDefinitionV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedManaValueTargetV1DestroyTargetArtifSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: Value,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectOpponentDamageUntappedSourceSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellAdditionalCostSacrificeCreatureAnnounceSpec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_crew_and_saddle_toughness_contribution_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CrewAndSaddleToughnessContributionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for crew-and-saddle-toughness-contribution-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for crew-and-saddle-toughness-contribution-v1")
    })?;
    if !has_exact_keys(map, K01_CREWANDSADDLETOUGHNESSCONTRIBUTIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for crew-and-saddle-toughness-contribution-v1",
        ));
    }
    let spec: CrewAndSaddleToughnessContributionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid CrewAndSaddleToughnessContributionV1Spec spec: {err}"))
    })?;
    if spec.template_id != "crew-and-saddle-toughness-contribution-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for CrewAndSaddleToughnessContributionV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_counter_target_instant_spell_sorcery_spell_or_triggered_ability_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterTargetInstantSpellSorcerySpellOrTriggSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2")
    })?;
    if !has_exact_keys(map, K02_COUNTERTARGETINSTANTSPELLSORCERYSPELLORTRIGGSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2",
        ));
    }
    let spec: CounterTargetInstantSpellSorcerySpellOrTriggSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid CounterTargetInstantSpellSorcerySpellOrTriggSpec spec: {err}"))
    })?;
    if spec.template_id != "counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2" {
        return Err(LoweringError::native(
            format!("unexpected template_id for CounterTargetInstantSpellSorcerySpellOrTriggSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_destroy_creature_or_planeswalker_then_paid_convoke_connive_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1")
    })?;
    if !has_exact_keys(map, K03_DESTROYCREATUREORPLANESWALKERTHENPAIDCONVOKESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1",
        ));
    }
    let spec: DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec spec: {err}"))
    })?;
    if spec.template_id != "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DestroyCreatureOrPlaneswalkerThenPaidConvokeSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_declare_attackers_entry_reselect_batch_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DeclareAttackersEntryReselectBatchV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for declare-attackers-entry-reselect-batch-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for declare-attackers-entry-reselect-batch-v1")
    })?;
    if !has_exact_keys(map, K04_DECLAREATTACKERSENTRYRESELECTBATCHV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for declare-attackers-entry-reselect-batch-v1",
        ));
    }
    let spec: DeclareAttackersEntryReselectBatchV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DeclareAttackersEntryReselectBatchV1Spec spec: {err}"))
    })?;
    if spec.template_id != "declare-attackers-entry-reselect-batch-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DeclareAttackersEntryReselectBatchV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_whole_hand_discard_result_draw_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<WholeHandDiscardResultDrawV2Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for whole-hand-discard-result-draw-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for whole-hand-discard-result-draw-v2")
    })?;
    if !has_exact_keys(map, K05_WHOLEHANDDISCARDRESULTDRAWV2SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for whole-hand-discard-result-draw-v2",
        ));
    }
    let spec: WholeHandDiscardResultDrawV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid WholeHandDiscardResultDrawV2Spec spec: {err}"))
    })?;
    if spec.template_id != "whole-hand-discard-result-draw-v2" {
        return Err(LoweringError::native(
            format!("unexpected template_id for WholeHandDiscardResultDrawV2Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_nonrepeating_modal_939de4d883d70ebc_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNonrepeatingModal939de4d883d70ebcV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-nonrepeating-modal-939de4d883d70ebc-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-nonrepeating-modal-939de4d883d70ebc-v1")
    })?;
    if !has_exact_keys(map, K06_FIXEDNONREPEATINGMODAL939DE4D883D70EBCV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-nonrepeating-modal-939de4d883d70ebc-v1",
        ));
    }
    let spec: FixedNonrepeatingModal939de4d883d70ebcV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedNonrepeatingModal939de4d883d70ebcV1Spec spec: {err}"))
    })?;
    if spec.template_id != "fixed-nonrepeating-modal-939de4d883d70ebc-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedNonrepeatingModal939de4d883d70ebcV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_source_power_controller_block_prohibition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SourcePowerControllerBlockProhibitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for source-power-controller-block-prohibition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for source-power-controller-block-prohibition-v1")
    })?;
    if !has_exact_keys(map, K07_SOURCEPOWERCONTROLLERBLOCKPROHIBITIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for source-power-controller-block-prohibition-v1",
        ));
    }
    let spec: SourcePowerControllerBlockProhibitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid SourcePowerControllerBlockProhibitionV1Spec spec: {err}"))
    })?;
    if spec.template_id != "source-power-controller-block-prohibition-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for SourcePowerControllerBlockProhibitionV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_draw_opposing_hand_excess_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawOpposingHandExcessV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw-opposing-hand-excess-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw-opposing-hand-excess-v1")
    })?;
    if !has_exact_keys(map, K08_DRAWOPPOSINGHANDEXCESSV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw-opposing-hand-excess-v1",
        ));
    }
    let spec: DrawOpposingHandExcessV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DrawOpposingHandExcessV1Spec spec: {err}"))
    })?;
    if spec.template_id != "draw-opposing-hand-excess-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DrawOpposingHandExcessV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_optional_temporary_as_unblocked_rule_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalTemporaryAsUnblockedRuleV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for optional-temporary-as-unblocked-rule-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional-temporary-as-unblocked-rule-v1")
    })?;
    if !has_exact_keys(map, K09_OPTIONALTEMPORARYASUNBLOCKEDRULEV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for optional-temporary-as-unblocked-rule-v1",
        ));
    }
    let spec: OptionalTemporaryAsUnblockedRuleV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid OptionalTemporaryAsUnblockedRuleV1Spec spec: {err}"))
    })?;
    if spec.template_id != "optional-temporary-as-unblocked-rule-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for OptionalTemporaryAsUnblockedRuleV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b5_40_manhole_missile_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B540ManholeMissileV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b5-40-manhole-missile-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b5-40-manhole-missile-v1")
    })?;
    if !has_exact_keys(map, K10_P2B540MANHOLEMISSILEV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b5-40-manhole-missile-v1",
        ));
    }
    let spec: P2B540ManholeMissileV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B540ManholeMissileV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b5-40-manhole-missile-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B540ManholeMissileV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_owned_commander_entry_and_delayed_return_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OwnedCommanderEntryAndDelayedReturnV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for owned-commander-entry-and-delayed-return-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for owned-commander-entry-and-delayed-return-v1")
    })?;
    if !has_exact_keys(map, K11_OWNEDCOMMANDERENTRYANDDELAYEDRETURNV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for owned-commander-entry-and-delayed-return-v1",
        ));
    }
    let spec: OwnedCommanderEntryAndDelayedReturnV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid OwnedCommanderEntryAndDelayedReturnV1Spec spec: {err}"))
    })?;
    if spec.template_id != "owned-commander-entry-and-delayed-return-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for OwnedCommanderEntryAndDelayedReturnV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b6_23_battlefield_improvisation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B623BattlefieldImprovisationV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b6-23-battlefield-improvisation-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b6-23-battlefield-improvisation-v1")
    })?;
    if !has_exact_keys(map, K12_P2B623BATTLEFIELDIMPROVISATIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b6-23-battlefield-improvisation-v1",
        ));
    }
    let spec: P2B623BattlefieldImprovisationV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B623BattlefieldImprovisationV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b6-23-battlefield-improvisation-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B623BattlefieldImprovisationV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_conditional_source_exile_cast_incarnation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ConditionalSourceExileCastIncarnationV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for conditional-source-exile-cast-incarnation-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for conditional-source-exile-cast-incarnation-v1")
    })?;
    if !has_exact_keys(map, K13_CONDITIONALSOURCEEXILECASTINCARNATIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for conditional-source-exile-cast-incarnation-v1",
        ));
    }
    let spec: ConditionalSourceExileCastIncarnationV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ConditionalSourceExileCastIncarnationV1Spec spec: {err}"))
    })?;
    if spec.template_id != "conditional-source-exile-cast-incarnation-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for ConditionalSourceExileCastIncarnationV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_two_face_down_piles_opponent_choice_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileTwoFaceDownPilesOpponentChoiceV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile-two-face-down-piles-opponent-choice-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile-two-face-down-piles-opponent-choice-v1")
    })?;
    if !has_exact_keys(map, K14_EXILETWOFACEDOWNPILESOPPONENTCHOICEV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile-two-face-down-piles-opponent-choice-v1",
        ));
    }
    let spec: ExileTwoFaceDownPilesOpponentChoiceV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ExileTwoFaceDownPilesOpponentChoiceV1Spec spec: {err}"))
    })?;
    if spec.template_id != "exile-two-face-down-piles-opponent-choice-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for ExileTwoFaceDownPilesOpponentChoiceV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_destroy_fixed_set_b4ecb92b51e8cebd_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyFixedSetB4ecb92b51e8cebdV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy-fixed-set-b4ecb92b51e8cebd-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy-fixed-set-b4ecb92b51e8cebd-v1")
    })?;
    if !has_exact_keys(map, K15_DESTROYFIXEDSETB4ECB92B51E8CEBDV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy-fixed-set-b4ecb92b51e8cebd-v1",
        ));
    }
    let spec: DestroyFixedSetB4ecb92b51e8cebdV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DestroyFixedSetB4ecb92b51e8cebdV1Spec spec: {err}"))
    })?;
    if spec.template_id != "destroy-fixed-set-b4ecb92b51e8cebd-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DestroyFixedSetB4ecb92b51e8cebdV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_create_fixed_creature_token_v2_then_haste_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateFixedCreatureTokenV2ThenHasteV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create-fixed-creature-token-v2-then-haste-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create-fixed-creature-token-v2-then-haste-v1")
    })?;
    if !has_exact_keys(map, K16_CREATEFIXEDCREATURETOKENV2THENHASTEV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create-fixed-creature-token-v2-then-haste-v1",
        ));
    }
    let spec: CreateFixedCreatureTokenV2ThenHasteV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid CreateFixedCreatureTokenV2ThenHasteV1Spec spec: {err}"))
    })?;
    if spec.template_id != "create-fixed-creature-token-v2-then-haste-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for CreateFixedCreatureTokenV2ThenHasteV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b3_49_parnesse_tax_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B349ParnesseTaxTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b3-49-parnesse-tax-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b3-49-parnesse-tax-trigger-v1")
    })?;
    if !has_exact_keys(map, K17_P2B349PARNESSETAXTRIGGERV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b3-49-parnesse-tax-trigger-v1",
        ));
    }
    let spec: P2B349ParnesseTaxTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B349ParnesseTaxTriggerV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b3-49-parnesse-tax-trigger-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B349ParnesseTaxTriggerV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_spell_additional_cost_fixed_alternative_fixed_life_5_or_fixed_mana_generic_2_v1_mandatory_single_stack_target_change_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SpellAdditionalCostFixedAlternativeFixedLifeSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1")
    })?;
    if !has_exact_keys(map, K18_SPELLADDITIONALCOSTFIXEDALTERNATIVEFIXEDLIFESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1",
        ));
    }
    let spec: SpellAdditionalCostFixedAlternativeFixedLifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid SpellAdditionalCostFixedAlternativeFixedLifeSpec spec: {err}"))
    })?;
    if spec.template_id != "spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for SpellAdditionalCostFixedAlternativeFixedLifeSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b6_46_ob_nixiliss_cruelty_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B646ObNixilissCrueltyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b6-46-ob-nixiliss-cruelty-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b6-46-ob-nixiliss-cruelty-v1")
    })?;
    if !has_exact_keys(map, K19_P2B646OBNIXILISSCRUELTYV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b6-46-ob-nixiliss-cruelty-v1",
        ));
    }
    let spec: P2B646ObNixilissCrueltyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B646ObNixilissCrueltyV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b6-46-ob-nixiliss-cruelty-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B646ObNixilissCrueltyV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_linked_graveyard_exile_activation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedGraveyardExileActivationV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked-graveyard-exile-activation-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked-graveyard-exile-activation-v1")
    })?;
    if !has_exact_keys(map, K20_LINKEDGRAVEYARDEXILEACTIVATIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked-graveyard-exile-activation-v1",
        ));
    }
    let spec: LinkedGraveyardExileActivationV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid LinkedGraveyardExileActivationV1Spec spec: {err}"))
    })?;
    if spec.template_id != "linked-graveyard-exile-activation-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for LinkedGraveyardExileActivationV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_entwine_modal_0ab8f7555b910654_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedEntwineModal0ab8f7555b910654V1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-entwine-modal-0ab8f7555b910654-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-entwine-modal-0ab8f7555b910654-v1")
    })?;
    if !has_exact_keys(map, K21_FIXEDENTWINEMODAL0AB8F7555B910654V1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-entwine-modal-0ab8f7555b910654-v1",
        ));
    }
    let spec: FixedEntwineModal0ab8f7555b910654V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedEntwineModal0ab8f7555b910654V1Spec spec: {err}"))
    })?;
    if spec.template_id != "fixed-entwine-modal-0ab8f7555b910654-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedEntwineModal0ab8f7555b910654V1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_defender_declaration_draw_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedDefenderDeclarationDrawV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-defender-declaration-draw-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-defender-declaration-draw-v1")
    })?;
    if !has_exact_keys(map, K22_FIXEDDEFENDERDECLARATIONDRAWV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-defender-declaration-draw-v1",
        ));
    }
    let spec: FixedDefenderDeclarationDrawV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedDefenderDeclarationDrawV1Spec spec: {err}"))
    })?;
    if spec.template_id != "fixed-defender-declaration-draw-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedDefenderDeclarationDrawV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_global_token_quantity_replacement_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedGlobalTokenQuantityReplacementV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-global-token-quantity-replacement-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-global-token-quantity-replacement-v1")
    })?;
    if !has_exact_keys(map, K23_FIXEDGLOBALTOKENQUANTITYREPLACEMENTV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-global-token-quantity-replacement-v1",
        ));
    }
    let spec: FixedGlobalTokenQuantityReplacementV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedGlobalTokenQuantityReplacementV1Spec spec: {err}"))
    })?;
    if spec.template_id != "fixed-global-token-quantity-replacement-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedGlobalTokenQuantityReplacementV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_draw_target_hand_count_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawTargetHandCountV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw-target-hand-count-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw-target-hand-count-v1")
    })?;
    if !has_exact_keys(map, K24_DRAWTARGETHANDCOUNTV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw-target-hand-count-v1",
        ));
    }
    let spec: DrawTargetHandCountV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DrawTargetHandCountV1Spec spec: {err}"))
    })?;
    if spec.template_id != "draw-target-hand-count-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DrawTargetHandCountV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b7_41_cerebral_vortex_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B741CerebralVortexV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b7-41-cerebral-vortex-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b7-41-cerebral-vortex-v1")
    })?;
    if !has_exact_keys(map, K25_P2B741CEREBRALVORTEXV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b7-41-cerebral-vortex-v1",
        ));
    }
    let spec: P2B741CerebralVortexV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B741CerebralVortexV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b7-41-cerebral-vortex-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B741CerebralVortexV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b1_15_synth_attack_exile_energy_or_play_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B115SynthAttackExileEnergyOrPlayV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b1-15-synth-attack-exile-energy-or-play-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b1-15-synth-attack-exile-energy-or-play-v1")
    })?;
    if !has_exact_keys(map, K26_P2B115SYNTHATTACKEXILEENERGYORPLAYV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b1-15-synth-attack-exile-energy-or-play-v1",
        ));
    }
    let spec: P2B115SynthAttackExileEnergyOrPlayV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B115SynthAttackExileEnergyOrPlayV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b1-15-synth-attack-exile-energy-or-play-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B115SynthAttackExileEnergyOrPlayV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_source_counter_threshold_hand_graveyard_reset_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SourceCounterThresholdHandGraveyardResetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for source-counter-threshold-hand-graveyard-reset-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for source-counter-threshold-hand-graveyard-reset-v1")
    })?;
    if !has_exact_keys(map, K27_SOURCECOUNTERTHRESHOLDHANDGRAVEYARDRESETV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for source-counter-threshold-hand-graveyard-reset-v1",
        ));
    }
    let spec: SourceCounterThresholdHandGraveyardResetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid SourceCounterThresholdHandGraveyardResetV1Spec spec: {err}"))
    })?;
    if spec.template_id != "source-counter-threshold-hand-graveyard-reset-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for SourceCounterThresholdHandGraveyardResetV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b7_34_rakdos_roustabout_blocked_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B734RakdosRoustaboutBlockedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b7-34-rakdos-roustabout-blocked-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b7-34-rakdos-roustabout-blocked-v1")
    })?;
    if !has_exact_keys(map, K28_P2B734RAKDOSROUSTABOUTBLOCKEDV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b7-34-rakdos-roustabout-blocked-v1",
        ));
    }
    let spec: P2B734RakdosRoustaboutBlockedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B734RakdosRoustaboutBlockedV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b7-34-rakdos-roustabout-blocked-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B734RakdosRoustaboutBlockedV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_other_designated_player_loss_spec(schema_version: u16, node: &Value) -> LoweringResult<OtherDesignatedPlayerLossSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for other_designated_player_loss",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for other_designated_player_loss")
    })?;
    if !has_exact_keys(map, K29_OTHERDESIGNATEDPLAYERLOSSSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for other_designated_player_loss",
        ));
    }
    let spec: OtherDesignatedPlayerLossSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid OtherDesignatedPlayerLossSpec spec: {err}"))
    })?;
    if spec.op != "other_designated_player_loss" {
        return Err(LoweringError::native(
            format!("unexpected op for OtherDesignatedPlayerLossSpec: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_slavering_nulls_swamp_combat_discard_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SlaveringNullsSwampCombatDiscardV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for slavering-nulls-swamp-combat-discard-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for slavering-nulls-swamp-combat-discard-v1")
    })?;
    if !has_exact_keys(map, K30_SLAVERINGNULLSSWAMPCOMBATDISCARDV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for slavering-nulls-swamp-combat-discard-v1",
        ));
    }
    let spec: SlaveringNullsSwampCombatDiscardV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid SlaveringNullsSwampCombatDiscardV1Spec spec: {err}"))
    })?;
    if spec.template_id != "slavering-nulls-swamp-combat-discard-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for SlaveringNullsSwampCombatDiscardV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_return_own_permanent_from_current_battlefield_arrival_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnOwnPermanentFromCurrentBattlefieldArriSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for return-own-permanent-from-current-battlefield-arrival-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return-own-permanent-from-current-battlefield-arrival-v1")
    })?;
    if !has_exact_keys(map, K31_RETURNOWNPERMANENTFROMCURRENTBATTLEFIELDARRISPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for return-own-permanent-from-current-battlefield-arrival-v1",
        ));
    }
    let spec: ReturnOwnPermanentFromCurrentBattlefieldArriSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ReturnOwnPermanentFromCurrentBattlefieldArriSpec spec: {err}"))
    })?;
    if spec.template_id != "return-own-permanent-from-current-battlefield-arrival-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for ReturnOwnPermanentFromCurrentBattlefieldArriSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_mill_drain_lilianas_indignation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<MillDrainLilianasIndignationV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for mill-drain-lilianas-indignation-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for mill-drain-lilianas-indignation-v1")
    })?;
    if !has_exact_keys(map, K32_MILLDRAINLILIANASINDIGNATIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for mill-drain-lilianas-indignation-v1",
        ));
    }
    let spec: MillDrainLilianasIndignationV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid MillDrainLilianasIndignationV1Spec spec: {err}"))
    })?;
    if spec.template_id != "mill-drain-lilianas-indignation-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for MillDrainLilianasIndignationV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_trigger_participation_dungeon_room_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticTriggerParticipationDungeonRoomSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.trigger-participation-dungeon-room.v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.trigger-participation-dungeon-room.v2")
    })?;
    if !has_exact_keys(map, K33_ABILITYSTATICTRIGGERPARTICIPATIONDUNGEONROOMSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.trigger-participation-dungeon-room.v2",
        ));
    }
    let spec: AbilityStaticTriggerParticipationDungeonRoomSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid AbilityStaticTriggerParticipationDungeonRoomSpec spec: {err}"))
    })?;
    Ok(spec)
}

pub fn parse_entry_phase_out_until_source_departs_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EntryPhaseOutUntilSourceDepartsV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for entry-phase-out-until-source-departs-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for entry-phase-out-until-source-departs-v1")
    })?;
    if !has_exact_keys(map, K34_ENTRYPHASEOUTUNTILSOURCEDEPARTSV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for entry-phase-out-until-source-departs-v1",
        ));
    }
    let spec: EntryPhaseOutUntilSourceDepartsV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid EntryPhaseOutUntilSourceDepartsV1Spec spec: {err}"))
    })?;
    if spec.template_id != "entry-phase-out-until-source-departs-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for EntryPhaseOutUntilSourceDepartsV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_graveyard_exile_zombie_copy_token_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<GraveyardExileZombieCopyTokenV2Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for graveyard-exile-zombie-copy-token-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for graveyard-exile-zombie-copy-token-v2")
    })?;
    if !has_exact_keys(map, K35_GRAVEYARDEXILEZOMBIECOPYTOKENV2SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for graveyard-exile-zombie-copy-token-v2",
        ));
    }
    let spec: GraveyardExileZombieCopyTokenV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid GraveyardExileZombieCopyTokenV2Spec spec: {err}"))
    })?;
    if spec.template_id != "graveyard-exile-zombie-copy-token-v2" {
        return Err(LoweringError::native(
            format!("unexpected template_id for GraveyardExileZombieCopyTokenV2Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_entwine_modal_4eb673a7f3304b66_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedEntwineModal4eb673a7f3304b66V1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-entwine-modal-4eb673a7f3304b66-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-entwine-modal-4eb673a7f3304b66-v1")
    })?;
    if !has_exact_keys(map, K36_FIXEDENTWINEMODAL4EB673A7F3304B66V1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-entwine-modal-4eb673a7f3304b66-v1",
        ));
    }
    let spec: FixedEntwineModal4eb673a7f3304b66V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedEntwineModal4eb673a7f3304b66V1Spec spec: {err}"))
    })?;
    if spec.template_id != "fixed-entwine-modal-4eb673a7f3304b66-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedEntwineModal4eb673a7f3304b66V1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_private_hand_bottom_exile_play_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrivateHandBottomExilePlayV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for private-hand-bottom-exile-play-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for private-hand-bottom-exile-play-v1")
    })?;
    if !has_exact_keys(map, K37_PRIVATEHANDBOTTOMEXILEPLAYV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for private-hand-bottom-exile-play-v1",
        ));
    }
    let spec: PrivateHandBottomExilePlayV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid PrivateHandBottomExilePlayV1Spec spec: {err}"))
    })?;
    if spec.template_id != "private-hand-bottom-exile-play-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for PrivateHandBottomExilePlayV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_destroy_fixed_set_eb1a923ced74b2c9_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyFixedSetEb1a923ced74b2c9V1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy-fixed-set-eb1a923ced74b2c9-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy-fixed-set-eb1a923ced74b2c9-v1")
    })?;
    if !has_exact_keys(map, K38_DESTROYFIXEDSETEB1A923CED74B2C9V1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy-fixed-set-eb1a923ced74b2c9-v1",
        ));
    }
    let spec: DestroyFixedSetEb1a923ced74b2c9V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid DestroyFixedSetEb1a923ced74b2c9V1Spec spec: {err}"))
    })?;
    if spec.template_id != "destroy-fixed-set-eb1a923ced74b2c9-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for DestroyFixedSetEb1a923ced74b2c9V1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_entry_phase_out_source_and_optional_controlled_creature_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EntryPhaseOutSourceAndOptionalControlledCreaSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for entry-phase-out-source-and-optional-controlled-creature-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for entry-phase-out-source-and-optional-controlled-creature-v1")
    })?;
    if !has_exact_keys(map, K39_ENTRYPHASEOUTSOURCEANDOPTIONALCONTROLLEDCREASPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for entry-phase-out-source-and-optional-controlled-creature-v1",
        ));
    }
    let spec: EntryPhaseOutSourceAndOptionalControlledCreaSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid EntryPhaseOutSourceAndOptionalControlledCreaSpec spec: {err}"))
    })?;
    if spec.template_id != "entry-phase-out-source-and-optional-controlled-creature-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for EntryPhaseOutSourceAndOptionalControlledCreaSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_target_card_from_public_graveyard_v1_fixed_up_to_2_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileTargetCardFromPublicGraveyardV1FixedUpTSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1")
    })?;
    if !has_exact_keys(map, K40_EXILETARGETCARDFROMPUBLICGRAVEYARDV1FIXEDUPTSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1",
        ));
    }
    let spec: ExileTargetCardFromPublicGraveyardV1FixedUpTSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ExileTargetCardFromPublicGraveyardV1FixedUpTSpec spec: {err}"))
    })?;
    if spec.template_id != "exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for ExileTargetCardFromPublicGraveyardV1FixedUpTSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b6_32_pippins_bravery_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B632PippinsBraveryV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b6-32-pippins-bravery-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b6-32-pippins-bravery-v1")
    })?;
    if !has_exact_keys(map, K41_P2B632PIPPINSBRAVERYV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b6-32-pippins-bravery-v1",
        ));
    }
    let spec: P2B632PippinsBraveryV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid P2B632PippinsBraveryV1Spec spec: {err}"))
    })?;
    if spec.template_id != "p2-b6-32-pippins-bravery-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for P2B632PippinsBraveryV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_linked_entry_player_graveyard_definition_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedEntryPlayerGraveyardDefinitionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked-entry-player-graveyard-definition-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked-entry-player-graveyard-definition-v1")
    })?;
    if !has_exact_keys(map, K42_LINKEDENTRYPLAYERGRAVEYARDDEFINITIONV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked-entry-player-graveyard-definition-v1",
        ));
    }
    let spec: LinkedEntryPlayerGraveyardDefinitionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid LinkedEntryPlayerGraveyardDefinitionV1Spec spec: {err}"))
    })?;
    if spec.template_id != "linked-entry-player-graveyard-definition-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for LinkedEntryPlayerGraveyardDefinitionV1Spec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_announced_mana_value_target_v1_destroy_target_artifact_or_creature_mana_value_0_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<AnnouncedManaValueTargetV1DestroyTargetArtifSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2")
    })?;
    if !has_exact_keys(map, K43_ANNOUNCEDMANAVALUETARGETV1DESTROYTARGETARTIFSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2",
        ));
    }
    let spec: AnnouncedManaValueTargetV1DestroyTargetArtifSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid AnnouncedManaValueTargetV1DestroyTargetArtifSpec spec: {err}"))
    })?;
    if spec.template_id != "announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2" {
        return Err(LoweringError::native(
            format!("unexpected template_id for AnnouncedManaValueTargetV1DestroyTargetArtifSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_opponent_damage_untapped_source_draw_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectOpponentDamageUntappedSourceSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-opponent-damage-untapped-source-draw-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-opponent-damage-untapped-source-draw-v1")
    })?;
    if !has_exact_keys(map, K44_FIXEDTYPEDEFFECTOPPONENTDAMAGEUNTAPPEDSOURCESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-opponent-damage-untapped-source-draw-v1",
        ));
    }
    let spec: FixedTypedEffectOpponentDamageUntappedSourceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid FixedTypedEffectOpponentDamageUntappedSourceSpec spec: {err}"))
    })?;
    if spec.template_id != "fixed-typed-effect-opponent-damage-untapped-source-draw-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for FixedTypedEffectOpponentDamageUntappedSourceSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_spell_additional_cost_sacrifice_creature_announced_x_v3_destroy_target_nonland_permanent_v2_mana_x_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SpellAdditionalCostSacrificeCreatureAnnounceSpec> {
    if schema_version < MIN_W8_BULK_SING_15_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1")
    })?;
    if !has_exact_keys(map, K45_SPELLADDITIONALCOSTSACRIFICECREATUREANNOUNCESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1",
        ));
    }
    let spec: SpellAdditionalCostSacrificeCreatureAnnounceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid SpellAdditionalCostSacrificeCreatureAnnounceSpec spec: {err}"))
    })?;
    if spec.template_id != "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for SpellAdditionalCostSacrificeCreatureAnnounceSpec: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering schema gate, unknown keys, and all 45 specs)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let node = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "c5263b54346b9ce19a2b40d0a7a63f41ddbdfbe7f6423dd1a316d285c44216f0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "157242b7ed02af060847e97a9f70b447d4dc3d5213c6ebb5a77b541d555a571d",
  "source_oracle_hash": "0b55af38b5eef8fb6d0d5417013aaa75f0e068f7f841eee4440bcede2b44a98f",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 90,
    "line": 1,
    "start": 0
  },
  "template_id": "crew-and-saddle-toughness-contribution-v1"
});
        assert!(parse_crew_and_saddle_toughness_contribution_v1_spec(5, &node).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let node = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "c5263b54346b9ce19a2b40d0a7a63f41ddbdfbe7f6423dd1a316d285c44216f0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "157242b7ed02af060847e97a9f70b447d4dc3d5213c6ebb5a77b541d555a571d",
  "source_oracle_hash": "0b55af38b5eef8fb6d0d5417013aaa75f0e068f7f841eee4440bcede2b44a98f",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 90,
    "line": 1,
    "start": 0
  },
  "template_id": "crew-and-saddle-toughness-contribution-v1",
  "__unexpected_extra_key__": true
});
        assert!(parse_crew_and_saddle_toughness_contribution_v1_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_non_object() {
        let node = json!(["not", "an", "object"]);
        assert!(parse_crew_and_saddle_toughness_contribution_v1_spec(6, &node).is_err());
    }

    #[test]
    fn parses_group_1_to_7() {
        let n1 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "c5263b54346b9ce19a2b40d0a7a63f41ddbdfbe7f6423dd1a316d285c44216f0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "157242b7ed02af060847e97a9f70b447d4dc3d5213c6ebb5a77b541d555a571d",
  "source_oracle_hash": "0b55af38b5eef8fb6d0d5417013aaa75f0e068f7f841eee4440bcede2b44a98f",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 90,
    "line": 1,
    "start": 0
  },
  "template_id": "crew-and-saddle-toughness-contribution-v1"
});
        let _s1 = parse_crew_and_saddle_toughness_contribution_v1_spec(6, &n1).expect("crew-and-saddle-toughness-contribution-v1");
        let n2 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "2e1dad481fd357cb35120be90bf19241ddc3eaccf183805ac59ebb10e0b78f71",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "50e063a748977cb77de454b5c443ccd7122a051bc9d0c5ef119e167f3bd60508",
  "source_oracle_hash": "e968600420d9f33766b2ba3162fb1f0f5c29913abe106648b615de29d468dc76",
  "source_rulings_hash": "70380c3057ac27e41a4e253b998ffbc0fbe2a3b7c0206c42dadc34993eab51c8",
  "source_span": {
    "end": 187,
    "line": 2,
    "start": 121
  },
  "template_id": "counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2"
});
        let _s2 = parse_counter_target_instant_spell_sorcery_spell_or_triggered_ability_v2_spec(6, &n2).expect("counter-target-instant-spell-sorcery-spell-or-triggered-ability-v2");
        let n3 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "ed1244eae9e445a97b0c75f04670c7f0ca92979879d0b88dff452a046bc6c30b",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "b6697b1a8f3aaaf489d40d6b739c13486a33dab77efd837ad0e0f5a956f2af36",
  "source_oracle_hash": "47b0a4b6da9f6aaa0a66cd2fffb31830bcd6b54288b67d6e1404495f96f8efce",
  "source_rulings_hash": "5518f78a52896d03240cb36ab1034be06b7bc02b75cff3b0a2402d8e9d2e8d25",
  "source_span": {
    "end": 345,
    "line": 2,
    "start": 149
  },
  "template_id": "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1"
});
        let _s3 = parse_destroy_creature_or_planeswalker_then_paid_convoke_connive_v1_spec(6, &n3).expect("destroy-creature-or-planeswalker-then-paid-convoke-connive-v1");
        let n4 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "293755a8b87ea0eed49f89774e1aca79cb8f7783364ebed87421487422007927",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "9e8830d5b119c310ad66b14bc406d04a61d57d0f3d92202ca71e2eed11582bc1",
  "source_oracle_hash": "0aa99b73928fab8d49d18df85f68f851a4f7bbce6bed22ad0ba87cd293425dc7",
  "source_rulings_hash": "fc0ffaa6255e9529bd44d5fee44f100ba30533b96cc640aadad558ccf47a4649",
  "source_span": {
    "end": 227,
    "line": 3,
    "start": 13
  },
  "template_id": "declare-attackers-entry-reselect-batch-v1"
});
        let _s4 = parse_declare_attackers_entry_reselect_batch_v1_spec(6, &n4).expect("declare-attackers-entry-reselect-batch-v1");
        let n5 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "173a3689b9c48051acc2143af041139dcd8399788200b749e728b2dd860d2ea5",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "aa0df70a942806e995fb348b5e1fe6101ed7b50739ae8a79bc2a507d32c4bc4c",
  "source_oracle_hash": "6411af6815c68af723d648b7e8e0a3442bd6cf15e6ec77ffe1586c7c727d1cdd",
  "source_rulings_hash": "5f18f8f0cef6435a32661d74cf749ddd5d0166e9fbd6aa24a4dd84055c40d910",
  "source_span": {
    "end": 87,
    "line": 1,
    "start": 0
  },
  "template_id": "whole-hand-discard-result-draw-v2"
});
        let _s5 = parse_whole_hand_discard_result_draw_v2_spec(6, &n5).expect("whole-hand-discard-result-draw-v2");
        let n6 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "4ba2c36e23e9b1c5d125c46918e70901fc64dba759baa9b36f8c65bc0d9ae6ee",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "5bb52d12fe1f37d23d2e223c033c474e73bcf2dd838f86b16476a6605677e675",
  "source_oracle_hash": "02a4f8cb6edc75d7ffdcebc1eb8a7afa3c11d81e13d4f27c8e028a8ba012d1b2",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 217,
    "line": 2,
    "start": 53
  },
  "template_id": "fixed-nonrepeating-modal-939de4d883d70ebc-v1"
});
        let _s6 = parse_fixed_nonrepeating_modal_939de4d883d70ebc_v1_spec(6, &n6).expect("fixed-nonrepeating-modal-939de4d883d70ebc-v1");
        let n7 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "2616a8ac21807f4e61b108351463aaec60a6aacd4ee1e3b9a3b1d7c9f1965a68",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "51c2a3d83b745f6f4a6448c72138c1dc90703004afb2a9f26b7237f727c12d5c",
  "source_oracle_hash": "23317f8d7006e4f08690d401c4c3ca280297e3f31ffaf61b7b7eda6caf204825",
  "source_rulings_hash": "0888e452647be8580d88a1f1c19917d42de8bd8e4c1af95bf87771eeb249cfe8",
  "source_span": {
    "end": 87,
    "line": 1,
    "start": 0
  },
  "template_id": "source-power-controller-block-prohibition-v1"
});
        let _s7 = parse_source_power_controller_block_prohibition_v1_spec(6, &n7).expect("source-power-controller-block-prohibition-v1");
    }

    #[test]
    fn parses_group_8_to_14() {
        let n8 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "72988867381808b16334c05b0d11cf87abe425ea8b38db0308b50efb0d8c84d0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "268a45be2a55fabc72eb785fa9cb8880eb2d3d77a11c93ac9c260b4fa5605c11",
  "source_oracle_hash": "7209a7eb7055e46e3fa024f721dfd0b2099ad863456c4278c89dd146950004d2",
  "source_rulings_hash": "09ac8f72d924de2dd569377d483d0c72539e86276a5c71f2e34447f00e4bc29b",
  "source_span": {
    "end": 87,
    "line": 1,
    "start": 0
  },
  "template_id": "draw-opposing-hand-excess-v1"
});
        let _s8 = parse_draw_opposing_hand_excess_v1_spec(6, &n8).expect("draw-opposing-hand-excess-v1");
        let n9 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "8931fb318c3cd20b4302f9e7a89239ab0da49e2175e06ecdf0447e99437bbf12",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "3123d5c5a3ee759bbb1782c88feb114b32dac33019aa1ad2cb575f26d47ae386",
  "source_oracle_hash": "03f868712778956df57d39ae5522affffead020705b2d2630f88829718002323",
  "source_rulings_hash": "c05cbd86fd929f41dcefffbf6b9530d6610051ca7759483c21dbc8459e2540e3",
  "source_span": {
    "end": 103,
    "line": 1,
    "start": 0
  },
  "template_id": "optional-temporary-as-unblocked-rule-v1"
});
        let _s9 = parse_optional_temporary_as_unblocked_rule_v1_spec(6, &n9).expect("optional-temporary-as-unblocked-rule-v1");
        let n10 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "3e2eb0a17539fbd3cfb9063d825b388f32316e0aca81bc4c5fe3c41ddecf2291",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "052f53c2e8359eb13b07d1050873efd8b15c7ded8eef4dd67d017017b8784b5a",
  "source_oracle_hash": "407bddf9054c61cd1795c40ce102c2f0ad7c87f9e67f4bd5838a07f764957a27",
  "source_rulings_hash": "9886fc74a89e72f8d3e1b9a0535c756c56f3ba9b67d1b2b6b057f8d13018c928",
  "source_span": {
    "end": 139,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b5-40-manhole-missile-v1"
});
        let _s10 = parse_p2_b5_40_manhole_missile_v1_spec(6, &n10).expect("p2-b5-40-manhole-missile-v1");
        let n11 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "105c8bb9b781624b1506f1dc651ee91c620596c40f3875fd1d91a72ff6c07e7f",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "2de0ee30b870e188d7eedeeeafb5e51a95a8b40d4a6df0f929d8acf10cc13507",
  "source_oracle_hash": "80c247df467968dc80993d4f6813c0673ea04f2c9264b95ee5fcd1f1d4083b07",
  "source_rulings_hash": "0e16b4ed56c122abc706cb9a2d4faa81e645260b15320dd3be87009fd0803fd4",
  "source_span": {
    "end": 194,
    "line": 2,
    "start": 7
  },
  "template_id": "owned-commander-entry-and-delayed-return-v1"
});
        let _s11 = parse_owned_commander_entry_and_delayed_return_v1_spec(6, &n11).expect("owned-commander-entry-and-delayed-return-v1");
        let n12 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "f229a3e9bea13f71bc7286b3393cb7a5f79c44c759d02f58b8b2cafaab9c52f9",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "eba3d137fbb2816ccc2060445b4c87cdac4b3e7eb439be21c8c9d23ac82092b9",
  "source_oracle_hash": "4cb72aea1d70f10fccbcb5461f2702674942747c2a1560149013b66ddb6c0543",
  "source_rulings_hash": "a54efa3712556c7a86b3dbff1abf5e5b901ed8a8e6906301bcead42ce1d73e62",
  "source_span": {
    "end": 134,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b6-23-battlefield-improvisation-v1"
});
        let _s12 = parse_p2_b6_23_battlefield_improvisation_v1_spec(6, &n12).expect("p2-b6-23-battlefield-improvisation-v1");
        let n13 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "2aaa9ad4b8765ce5fc76f7c8954137d2e2925e14aa929401e3183d73676f80f4",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "8157ee1a23536cd66464606928c52e04538c6ce7cfa677a0c9f9a2ea17c8747e",
  "source_oracle_hash": "089f04d706e996f3720fc5568637380b47c8404c1cf44bcc2eee477e3a8615dd",
  "source_rulings_hash": "ca40c12a99bf883aebda72ca4a56c25ab65b32ed1283534ffb463ff28735c693",
  "source_span": {
    "end": 223,
    "line": 1,
    "start": 0
  },
  "template_id": "conditional-source-exile-cast-incarnation-v1"
});
        let _s13 = parse_conditional_source_exile_cast_incarnation_v1_spec(6, &n13).expect("conditional-source-exile-cast-incarnation-v1");
        let n14 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "f71ed9898af62fb4d476f06ad35b1b70d96be173c24737a6c6808224225287ea",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "f1d31f27d952665f6cdf547ddc8d82a5ee4b9f6ff055c8d14caca95f2a86df20",
  "source_oracle_hash": "f96aa7e182ae39d37e70c766971425f209b311cceaa240434d5165cc7e044fb7",
  "source_rulings_hash": "032026ab6a7e1601eb54b6259c8247cb0155c3944c9bdc23a3fc8fb715c2bde1",
  "source_span": {
    "end": 330,
    "line": 1,
    "start": 0
  },
  "template_id": "exile-two-face-down-piles-opponent-choice-v1"
});
        let _s14 = parse_exile_two_face_down_piles_opponent_choice_v1_spec(6, &n14).expect("exile-two-face-down-piles-opponent-choice-v1");
    }

    #[test]
    fn parses_group_15_to_21() {
        let n15 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "0c414e8a3edaee08893814b0eedaae1711a0b67efd0628c2a29b47b54b615c42",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "card_program_admission": {
    "material_residual_count": 0,
    "oracle_ir_status": "exact",
    "schema_version": 1
  },
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "6b6cea7dda9fcf8b5a61f4d34fd6af42301f836c5999c605dbb12c21fdfd91fd",
  "source_oracle_hash": "43b93ee7c75ed7262a3baab56984dd19358e32cc4f1d6c5b629e9a47ad210767",
  "source_rulings_hash": "fbbc9ac51b17212af7c049cba5ff20d4fdb91a4ed67f919aa1d8880517f84440",
  "source_span": {
    "end": 234,
    "line": 3,
    "start": 119
  },
  "template_id": "destroy-fixed-set-b4ecb92b51e8cebd-v1"
});
        let _s15 = parse_destroy_fixed_set_b4ecb92b51e8cebd_v1_spec(6, &n15).expect("destroy-fixed-set-b4ecb92b51e8cebd-v1");
        let n16 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "2428ae44c063b242f06f29f3a71d3fd473409ab7c03dcb765395258f4eb6042c",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "card_program_admission": {
    "material_residual_count": 0,
    "oracle_ir_status": "exact",
    "schema_version": 1
  },
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "1be3ff252fbc532d57d2472f1ed2342bfe79ad8204c99e01b82a1bf90167209f",
  "source_oracle_hash": "ca8cbae3991951b79b2eabea21661152f334c078f8a04ea4a0b0089a9f1a4d8a",
  "source_rulings_hash": "e5d06081e8715d18a2fc91bd3db6554bc0477875a7292dee4ca0eb7b965c4c52",
  "source_span": {
    "end": 215,
    "line": 2,
    "start": 14
  },
  "template_id": "create-fixed-creature-token-v2-then-haste-v1"
});
        let _s16 = parse_create_fixed_creature_token_v2_then_haste_v1_spec(6, &n16).expect("create-fixed-creature-token-v2-then-haste-v1");
        let n17 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "d854e3082109d09fbdb74feba4a73608359d73bce358e8d39262eb2f85128998",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "0dff1c32a55a87a61854772e97ae141aeb451cf13ef7325d9b5eb8617942377d",
  "source_oracle_hash": "e65164b6ccf589eab16783fc4b7163f061a77309868f188599b7c077b7897ad4",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 164,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b3-49-parnesse-tax-trigger-v1"
});
        let _s17 = parse_p2_b3_49_parnesse_tax_trigger_v1_spec(6, &n17).expect("p2-b3-49-parnesse-tax-trigger-v1");
        let n18 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "258d7ca7d2276fb609169c701579cf1ea87585fdca9276d633ef20ae480cfa8d",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "card_program_admission": {
    "material_residual_count": 0,
    "oracle_ir_status": "exact",
    "schema_version": 1
  },
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "requires_complete_card_program": true,
  "review_status": "capability_closure_verified",
  "semantic_hash": "2c9ab4edbe0f4b0abe457f9171c20bcd5e3ea8e94d2e6d717bba0da6df07d1d6",
  "source_oracle_hash": "989704aa06f36ab8b78b2a35f14f93983b4a3f0822cceaf2818bca648b1e92ff",
  "source_rulings_hash": "baa691b805afa9eb47fd917b1e8e80d1c3172a5ba93883572b79783e0958ed5a",
  "source_span": {
    "end": 131,
    "line": 1,
    "start": 0
  },
  "template_id": "spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1"
});
        let _s18 = parse_spell_additional_cost_fixed_alternative_fixed_life_5_or_fixed_mana_generic_2_v1_mandatory_single_stack_target_change_v1_spec(6, &n18).expect("spell-additional-cost-fixed-alternative-fixed-life-5-or-fixed-mana-generic-2-v1+mandatory-single-stack-target-change-v1");
        let n19 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "2e3f267492fdf12afb4580d31ba14078767b51ef3588e6713818c25528e5d0c4",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "93e48bac659998998411066af4d477f32dae7addb8d80f54b4ee01104f4ba199",
  "source_oracle_hash": "478ebde2a981c80ef36828fcf4806ef9b002c57ad8b9c5a9d033df3a93319302",
  "source_rulings_hash": "a19029db677bf78d5e113afa533824d2a7a2f3272ac50f283f7923edec22d1d1",
  "source_span": {
    "end": 101,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b6-46-ob-nixiliss-cruelty-v1"
});
        let _s19 = parse_p2_b6_46_ob_nixiliss_cruelty_v1_spec(6, &n19).expect("p2-b6-46-ob-nixiliss-cruelty-v1");
        let n20 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "a5766046198ccf71e8b95d3aa334c4c97150d524fabb8eebe9abf6467e9446fb",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "dfea6ad249fd9ba145dee75449eb2c8716e15acb0ea09043a53765fce2ed618e",
  "source_oracle_hash": "85921614c4f983a235cc0333471a02eb5c88b3527fb091ca8e998fd9476e26ec",
  "source_rulings_hash": "bf0f4f8c27782e8cd830037d2e1f620be041b7430bbef220237755ab9ed821fe",
  "source_span": {
    "end": 58,
    "line": 1,
    "start": 0
  },
  "template_id": "linked-graveyard-exile-activation-v1"
});
        let _s20 = parse_linked_graveyard_exile_activation_v1_spec(6, &n20).expect("linked-graveyard-exile-activation-v1");
        let n21 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "9ec6b482def86ab33ad1d0ca48c7f2f2506363d1fc14ae7609e243b5262ae404",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "f793af1eae6659bd500333c874c9a24c8c246f002cd6e8dfcafe952a05b8c785",
  "source_oracle_hash": "0f8f21609e001485bd4eecaa45576822b37c56fec3d35f3b4dc7d11c37205cad",
  "source_rulings_hash": "a7c41bf5e7f082dbb39802ec7af12a140b0c578390605ad29ea8f635960d4b62",
  "source_span": {
    "end": 168,
    "line": 1,
    "start": 0
  },
  "template_id": "fixed-entwine-modal-0ab8f7555b910654-v1"
});
        let _s21 = parse_fixed_entwine_modal_0ab8f7555b910654_v1_spec(6, &n21).expect("fixed-entwine-modal-0ab8f7555b910654-v1");
    }

    #[test]
    fn parses_group_22_to_27() {
        let n22 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "6da6901bba9375117eb2309f21f6a4490e2b6046aed16111e96d474de0b7ed86",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "4da621fd0df10c1f64bd3089735859f8dfb1b672f9cfdbac6ec480df451e7370",
  "source_oracle_hash": "01ca345f482601faaa48fd655bc09d50bd73ac7853c06c8e6effcbd9ef37a451",
  "source_rulings_hash": "154b61b0b3534f7df065041831ce41f213aa6c2b947a3724d2267a8350d98ccb",
  "source_span": {
    "end": 98,
    "line": 1,
    "start": 0
  },
  "template_id": "fixed-defender-declaration-draw-v1"
});
        let _s22 = parse_fixed_defender_declaration_draw_v1_spec(6, &n22).expect("fixed-defender-declaration-draw-v1");
        let n23 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "c426fc76f3b6d3dce9220077c701b77c97284f8b6846cc9045189f57b00056e0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "b03e275a30a8df5f65f301a4870a432bc7bc725a161976354b1ff3b64651241c",
  "source_oracle_hash": "c98d20feb493125b9526a9da1cc9c9c680b9e00533fa4cb6e580fe54583746d1",
  "source_rulings_hash": "bbe9fb2851f4fef5fd81b6676d93725db0ef4f4720ca8ec4040eb20bcff7cfee",
  "source_span": {
    "end": 92,
    "line": 1,
    "start": 0
  },
  "template_id": "fixed-global-token-quantity-replacement-v1"
});
        let _s23 = parse_fixed_global_token_quantity_replacement_v1_spec(6, &n23).expect("fixed-global-token-quantity-replacement-v1");
        let n24 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "72988867381808b16334c05b0d11cf87abe425ea8b38db0308b50efb0d8c84d0",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "28ee60ef64423b8d9acc7ff5094d723efa87875b8438127f6a0ccf1e715deadf",
  "source_oracle_hash": "4774ea65939b16d41af02660a52ab4ebcee3bba8ad7142550d264e7ce53c0673",
  "source_rulings_hash": "e7a49ba3f9c9ff7ab94c71e05ffed87893f8fa5aae3244875230ecb012dd4602",
  "source_span": {
    "end": 66,
    "line": 1,
    "start": 0
  },
  "template_id": "draw-target-hand-count-v1"
});
        let _s24 = parse_draw_target_hand_count_v1_spec(6, &n24).expect("draw-target-hand-count-v1");
        let n25 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "0e6f50429f96bca2360f301571e1ab1053ace10f830724177d280819cd6785e6",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "8f8ffea1d7842542ae8773fcb3f89dd18116010fe3dc8f0c182148284610d879",
  "source_oracle_hash": "fe16eedc958d2aa7661ab39005c4611d0491c82b59e8b854572e7995bc6b8c9f",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 133,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b7-41-cerebral-vortex-v1"
});
        let _s25 = parse_p2_b7_41_cerebral_vortex_v1_spec(6, &n25).expect("p2-b7-41-cerebral-vortex-v1");
        let n26 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "8469533a5cb5233348fd9289cd60c69a3446212dc543c92e353017e673301ea2",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "80f29102bf71a3278d453873e65195109ca71e7257f63ef79bff4cd512a7aafd",
  "source_oracle_hash": "d296e7a4e0dfbfacacb467809ae168415046e26724fc8b27b38fa8e2504c131a",
  "source_rulings_hash": "dccdf2996172dc4da5e6998ae8d08cce1ae4bfe7e4b587cef0a9a9df67604ece",
  "source_span": {
    "end": 163,
    "line": 2,
    "start": 6
  },
  "template_id": "p2-b1-15-synth-attack-exile-energy-or-play-v1"
});
        let _s26 = parse_p2_b1_15_synth_attack_exile_energy_or_play_v1_spec(6, &n26).expect("p2-b1-15-synth-attack-exile-energy-or-play-v1");
        let n27 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "35613b6f32bc224433b3d011b52ea963983b785adcfa1d2819c3fbded9fe8a1b",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "f74374af8e956e693ad2cc257a98c1832c948c8c306e6a160eadcb0eedb9623c",
  "source_oracle_hash": "04e4d4048c7b615a0647a9ded89344b7bb1fb6a6c7437efdd16fcc8e803f8b03",
  "source_rulings_hash": "fc65b998dd00044fa57f26fed91e0cf5c546988fd9614dd347f03032c84ece5d",
  "source_span": {
    "end": 280,
    "line": 4,
    "start": 131
  },
  "template_id": "source-counter-threshold-hand-graveyard-reset-v1"
});
        let _s27 = parse_source_counter_threshold_hand_graveyard_reset_v1_spec(6, &n27).expect("source-counter-threshold-hand-graveyard-reset-v1");
    }

    #[test]
    fn parses_group_28_to_33() {
        let n28 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "57a35adb2dd543d74d376065f7fe33376cf983293cc2fff984e0f4b50496a95e",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "4b40734e97ef11735fb297e5f1c385e376ebeb129d4362f6bdaf43869f96f33b",
  "source_oracle_hash": "1226a3b39a91bcf16fcacb9053774635ae765d8cfee64fa5fefb3bc5be226f64",
  "source_rulings_hash": "5f3726f05bc25ffee1ad294ce1efbb56446730fdb575523aabae922b6f7387c9",
  "source_span": {
    "end": 103,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b7-34-rakdos-roustabout-blocked-v1"
});
        let _s28 = parse_p2_b7_34_rakdos_roustabout_blocked_v1_spec(6, &n28).expect("p2-b7-34-rakdos-roustabout-blocked-v1");
        let n29 = json!({
  "amount": "$context.amount",
  "op": "other_designated_player_loss",
  "player": "$context.other_designated_player",
  "schema_version": 1
});
        let _s29 = parse_other_designated_player_loss_spec(6, &n29).expect("other_designated_player_loss");
        let n30 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "cd66732de7e28a6c3a10b94617de9ba87629d1d643fce920c40a34f6e7d6dda4",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "61d59396fc59358f8d0e941d86834c28891672f511bcec58360252b7de8e4667",
  "source_oracle_hash": "371a4ae0659fc209cee2a0f52d5ab3a65a5f54d8c6e8b3568e1bb05f19d2b08e",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 120,
    "line": 1,
    "start": 0
  },
  "template_id": "slavering-nulls-swamp-combat-discard-v1"
});
        let _s30 = parse_slavering_nulls_swamp_combat_discard_v1_spec(6, &n30).expect("slavering-nulls-swamp-combat-discard-v1");
        let n31 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "e3ad0908711a4f94c68f890644348b25eb5ce249de14b49d99cf853e338ee20f",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "28a61c2c76b0beeac8168c09699c2d8f0f53ee0e03136618c5644f69d206fa83",
  "source_oracle_hash": "d255b9da89b70e767d29a3f9bd64ababc12bae7c5c6180cd84ee794bcc465dd0",
  "source_rulings_hash": "20dc58aba8bbfa72421e931ba75f02398e9de3edc281a175a391d488d99bd2d2",
  "source_span": {
    "end": 146,
    "line": 1,
    "start": 0
  },
  "template_id": "return-own-permanent-from-current-battlefield-arrival-v1"
});
        let _s31 = parse_return_own_permanent_from_current_battlefield_arrival_v1_spec(6, &n31).expect("return-own-permanent-from-current-battlefield-arrival-v1");
        let n32 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "32a340169f63a7fe8062ac9950424d7943998fdb4361caaa96a86ede6b5ad9a6",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "07847e5a026f6109a016582a912aaef6918b7d8142c8ae07fb754c00f7c7c476",
  "source_oracle_hash": "62edf517df956a9e22b8b675c9de97f7f55a038f700af542c9d266e3dcfc3e7f",
  "source_rulings_hash": "3cfba2c86bd5ecdd3ef22e5c7b883ecb19063d8d35babc318d515d5e715a0e9d",
  "source_span": {
    "end": 97,
    "line": 1,
    "start": 0
  },
  "template_id": "mill-drain-lilianas-indignation-v1"
});
        let _s32 = parse_mill_drain_lilianas_indignation_v1_spec(6, &n32).expect("mill-drain-lilianas-indignation-v1");
        let n33 = json!({
  "event": "continuous",
  "fragment": {
    "kind": "trigger_multiplier",
    "value": {
      "predicate": "typed_source_event",
      "rule": "owned_dungeon_room",
      "schema_version": 2,
      "subtype": null
    }
  },
  "handler_id": "ability.static.trigger-participation-dungeon-room.v2",
  "schema_version": 1
});
        let _s33 = parse_ability_static_trigger_participation_dungeon_room_v2_spec(6, &n33).expect("ability.static.trigger-participation-dungeon-room.v2");
    }

    #[test]
    fn parses_group_34_to_39() {
        let n34 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "b173e54a6f4e8aed441187af15a7cf528116526c0c1a733448923ccd5bb35e91",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "aaca3215c5471e8aa4de03aa0eec16f86b2197c33c2356e5635770d856cfb19e",
  "source_oracle_hash": "d7bb1333c060732338ea0823147bae13afde223bc4d16f6f1bcf8bdd396cd0c1",
  "source_rulings_hash": "dc640996ed35f5cf961bef49c065b9fa8bb8d662a1a050f102d1686f2668862d",
  "source_span": {
    "end": 265,
    "line": 1,
    "start": 0
  },
  "template_id": "entry-phase-out-until-source-departs-v1"
});
        let _s34 = parse_entry_phase_out_until_source_departs_v1_spec(6, &n34).expect("entry-phase-out-until-source-departs-v1");
        let n35 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "417c92287042a0ba5d78873417968d501e64132fdaecb5767f714f711e488819",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "88f3250896ee0b456d865c482fd8dcd515a292d6f01aca6a5c459875405de524",
  "source_oracle_hash": "15afcb43721c7f5b757e4fb409557b7ffdaf287e1918c03cf00cad6d152cb172",
  "source_rulings_hash": "a54c2bb2376d58247c5ed4a2d2cea4ff5eeb19463e8ddc541a4ae2aba3042628",
  "source_span": {
    "end": 245,
    "line": 2,
    "start": 122
  },
  "template_id": "graveyard-exile-zombie-copy-token-v2"
});
        let _s35 = parse_graveyard_exile_zombie_copy_token_v2_spec(6, &n35).expect("graveyard-exile-zombie-copy-token-v2");
        let n36 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "80173c333f0c0125842c266e84935f7308c6a8fb18d388db08a9b4f915882111",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "82e105c89d8ec69d0ffc7e3b9abecc959e56b46d778398198f2064d86fcf9980",
  "source_oracle_hash": "4600ae7b6a16c6d5b3428765a068d961c8a80b896de991b810325d5239b51f61",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 190,
    "line": 1,
    "start": 0
  },
  "template_id": "fixed-entwine-modal-4eb673a7f3304b66-v1"
});
        let _s36 = parse_fixed_entwine_modal_4eb673a7f3304b66_v1_spec(6, &n36).expect("fixed-entwine-modal-4eb673a7f3304b66-v1");
        let n37 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "ced2138451e7c5fc4adc62efc560e755a974e00f03c57549a582267bd49be4fd",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "0ba257a4e0be35c57fac9bf3e618d6de0a45a9d2458ae5ec33636fba2605a173",
  "source_oracle_hash": "0c9fb3dc12144ee3f992c22ae91dfd70e1c17926798aae244a6b01387f153caf",
  "source_rulings_hash": "dcb53be83fc2537c6265424cb4083a2d3b88c78e799e7484f5b7a1b8ffa30648",
  "source_span": {
    "end": 186,
    "line": 1,
    "start": 0
  },
  "template_id": "private-hand-bottom-exile-play-v1"
});
        let _s37 = parse_private_hand_bottom_exile_play_v1_spec(6, &n37).expect("private-hand-bottom-exile-play-v1");
        let n38 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "d80ad5a1ab3bf391806b2ba416bfd9fc8e28ef5f8467292f9a23d40751f0b18d",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "262f3dc4502ca3c90c4f56e5da407a7d05e543bf684b80f2dd71b624185195c2",
  "source_oracle_hash": "74a65bd81806c235ce794e95163c527c5900414f99803072f712298ecccf1a3d",
  "source_rulings_hash": "5eb7cdbf12bb9da0dffdb14b6e8ebcd32d95146e965f9b9c78a68c7a35914226",
  "source_span": {
    "end": 266,
    "line": 3,
    "start": 181
  },
  "template_id": "destroy-fixed-set-eb1a923ced74b2c9-v1"
});
        let _s38 = parse_destroy_fixed_set_eb1a923ced74b2c9_v1_spec(6, &n38).expect("destroy-fixed-set-eb1a923ced74b2c9-v1");
        let n39 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "01975a0486829397d093a28cc84d73dc7173824ed700cc837c19f714be1e4bae",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "538adabe6c443d006ae39bb90dd4d1bbd567b6bab495457f579e441c9240ceae",
  "source_oracle_hash": "43ad4cf1fcd95fecb5273abb2e2a4674aa042394f74a149158a2b0dcc1df4104",
  "source_rulings_hash": "2e62ea3a504dd99cad89ffd59351f01eefedeb4da28e5184b116e3847611acc5",
  "source_span": {
    "end": 181,
    "line": 2,
    "start": 6
  },
  "template_id": "entry-phase-out-source-and-optional-controlled-creature-v1"
});
        let _s39 = parse_entry_phase_out_source_and_optional_controlled_creature_v1_spec(6, &n39).expect("entry-phase-out-source-and-optional-controlled-creature-v1");
    }

    #[test]
    fn parses_group_40_to_45() {
        let n40 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "f74bd1b2db6f769ebdb2448b200ecd21bad1dac4d8dad315671f2c765f19e182",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "10517f08955beb21d5d9047fd02041b437dbd8deb8ba5dec87b1fbd3c92b8eba",
  "source_oracle_hash": "75b518ac7aeaea14358393390c9fa5e85f3e51d7c2f127037414f5243d78df9d",
  "source_rulings_hash": "81b6e262fe0728e3e1ca7139ad2c4e3b366be42544de6e830d3153c33cc0e882",
  "source_span": {
    "end": 71,
    "line": 2,
    "start": 7
  },
  "template_id": "exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1"
});
        let _s40 = parse_exile_target_card_from_public_graveyard_v1_fixed_up_to_2_target_set_v1_spec(6, &n40).expect("exile-target-card-from-public-graveyard-v1-fixed-up-to-2-target-set-v1");
        let n41 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "64fdb29cdc8aca485c425b6990290357e78b7ca4e2fcd6b98b75f025e77aa317",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "f7702433c62e5fea3f20d1d27ed7d6893344b0d09d03a4eb603476833dc34b3c",
  "source_oracle_hash": "6eecb353c8561da608ab9b35e6d58560c9b556f1ee391556012ef372805cfd62",
  "source_rulings_hash": "d6970e0813f96f7d9baadcf248ede7300b3bd712738ecb7efeea0a8c70205604",
  "source_span": {
    "end": 137,
    "line": 1,
    "start": 0
  },
  "template_id": "p2-b6-32-pippins-bravery-v1"
});
        let _s41 = parse_p2_b6_32_pippins_bravery_v1_spec(6, &n41).expect("p2-b6-32-pippins-bravery-v1");
        let n42 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "6ffb22e8d1dd33cfdf746b41a9d19d21b16bd7f40073c504810fd91ea9532f6a",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "26b8e749da45483f724ad6aab50893e6b9496a1a490f3a147eeb15645152dad4",
  "source_oracle_hash": "718e8c911e482a20916c4774ac21739e1630f8ad0561aaab6e6a21153afcd0ee",
  "source_rulings_hash": "801ff9c718fad5976acc021770d99e40e3f9c39a7e8aec9fa3df0b763fbe4bdf",
  "source_span": {
    "end": 149,
    "line": 2,
    "start": 42
  },
  "template_id": "linked-entry-player-graveyard-definition-v1"
});
        let _s42 = parse_linked_entry_player_graveyard_definition_v1_spec(6, &n42).expect("linked-entry-player-graveyard-definition-v1");
        let n43 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "14f0e3035b855461b01949465434becfa4d96fc1a0ee652cd750c662108ca0f3",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "card_program_admission": {
    "material_residual_count": 0,
    "oracle_ir_status": "exact",
    "schema_version": 1
  },
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "e9ef34c965ab15a0a1aadd56be61009b36a67ea019b2527886b06b8da5cabf19",
  "source_oracle_hash": "1c2f9c23e9dd7986efa864e7766a4a798c34d55c88d8b95d38300113311689fe",
  "source_rulings_hash": "227ba6fc6c099d0295c571e67d6d74f9b2647e9806a353557991df0b0edc06cd",
  "source_span": {
    "end": 65,
    "line": 1,
    "start": 0
  },
  "template_id": "announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2"
});
        let _s43 = parse_announced_mana_value_target_v1_destroy_target_artifact_or_creature_mana_value_0_v2_spec(6, &n43).expect("announced-mana-value-target-v1+destroy-target-artifact-or-creature-mana-value-0-v2");
        let n44 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "b87a90eb94826e47e448e07dc51f130478dd8a4973adb1fc1915cf662ab3a473",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "b60c7d96f1c2333081bfe6d412ff2eb99c485c98ba662bc3be486ca19b69bdd7",
  "source_oracle_hash": "d53cf1cbd770646846cfd48b4d180048fe01129ac01e5a9257180649e7365030",
  "source_rulings_hash": "42e196513c8cb77ccf433e43ff540566e819693b904193920062d987324790ef",
  "source_span": {
    "end": 110,
    "line": 1,
    "start": 0
  },
  "template_id": "fixed-typed-effect-opponent-damage-untapped-source-draw-v1"
});
        let _s44 = parse_fixed_typed_effect_opponent_damage_untapped_source_draw_v1_spec(6, &n44).expect("fixed-typed-effect-opponent-damage-untapped-source-draw-v1");
        let n45 = json!({
  "authored_by": "oracle-ir-v1301",
  "capability_closure_fingerprint": "fe9767741f0257f7a140a6c8c8d61f56fe1136a3ba2f7c4d544a1324d886f3b4",
  "capability_profile": "commander_review",
  "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
  "dependency_trust": "capability_closure_verified",
  "face_id": "front",
  "review_status": "capability_closure_verified",
  "semantic_hash": "2753ae09f79204766831e8f4a67e750c7f98404333821e481a663f7395782b33",
  "source_oracle_hash": "b65a66137bf06510524fb7c2627f28feb222807ba9812d3920a80579b5e0715e",
  "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "source_span": {
    "end": 101,
    "line": 1,
    "start": 0
  },
  "template_id": "spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1"
});
        let _s45 = parse_spell_additional_cost_sacrifice_creature_announced_x_v3_destroy_target_nonland_permanent_v2_mana_x_target_set_v1_spec(6, &n45).expect("spell-additional-cost-sacrifice-creature-announced-x-v3+destroy-target-nonland-permanent-v2-mana-x-target-set-v1");
    }

}
