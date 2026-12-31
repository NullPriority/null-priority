//! W8_HOOKLIST:
//! Additive Wave 9A-15 MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` hex prefix `8`..`f`,
//! sorted ascending by `oracle_id`, slice `[225:270]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w9a_15_bulk_sing_23.json`).
//!
//! Covered singleton specs (45 distinct entries, 45 unique cards):
//!  1. `composed-spell-effect-sequence-v1` (oracle `b4b724bb...`) -> `ComposedSpellEffectSequenceV1Spec`
//!  2. `create-fixed-creature-token-v2` (oracle `b4c27c89...`) -> `CreateFixedCreatureTokenV2Spec`
//!  3. `printed-keyword-list-v1` (oracle `b5a146e6...`) -> `PrintedKeywordListV1Spec`
//!  4. `fixed-hand-warp-grant-v1` (oracle `b5ae8016...`) -> `FixedHandWarpGrantV1Spec`
//!  5. `source-death-power-basic-land-search-v1` (oracle `b5f5d6e3...`) -> `SourceDeathPowerBasicLandSearchV1Spec`
//!  6. `draw-then-depleted-source-pilot-token-batch-v1` (oracle `b6be94dc...`) -> `DrawThenDepletedSourcePilotTokenBatchV1Spec`
//!  7. `fixed-typed-effect-source-attacks-trigger-v1` (oracle `b6f67539...`) -> `FixedTypedEffectSourceAttacksTriggerV1Spec`
//!  8. `loyalty-draw-discard-nonland-reflexive-damage-v1` (oracle `b7ac6e89...`) -> `LoyaltyDrawDiscardNonlandReflexiveDamageV1Spec`
//!  9. `intrinsic-defending-player-shared-subtype-block-unless-v1` (oracle `b81ed78a...`) -> `IntrinsicDefendingPlayerSharedSubtypeBlockUnlessV1Spec`
//! 10. `revealed-permanent-counter-hand-v1` (oracle `b8add484...`) -> `RevealedPermanentCounterHandV1Spec`
//! 11. `fixed-source-characteristics-until-end-of-turn-v1` (oracle `b8c748ed...`) -> `FixedSourceCharacteristicsUntilEndOfTurnV1Spec`
//! 12. `enduring-story-dwarf-trigger-multiplier-v1` (oracle `b8d563e4...`) -> `EnduringStoryDwarfTriggerMultiplierV1Spec`
//! 13. `optional-committed-death-stat-copy-v1` (oracle `b8ee0dfc...`) -> `OptionalCommittedDeathStatCopyV1Spec`
//! 14. `fixed-self-cast-after-three-own-turns-v7` (oracle `b91b65b3...`) -> `FixedSelfCastAfterThreeOwnTurnsV7Spec`
//! 15. `continuous-attached-fixed-characteristics-v1` (oracle `b9304d88...`) -> `ContinuousAttachedFixedCharacteristicsV1Spec`
//! 16. `entered-this-turn-counters-draw-v1` (oracle `b93915ac...`) -> `EnteredThisTurnCountersDrawV1Spec`
//! 17. `composed-spell-effect-sequence-v1` (oracle `b9b58c3a...`) -> `ComposedSpellEffectSequenceV117Spec`
//! 18. `self-spell-cost-public-reduction-v1` (oracle `b9e4d34a...`) -> `SelfSpellCostPublicReductionV1Spec`
//! 19. `hand-pick-discard-nightsnare-v1` (oracle `b9efd1bd...`) -> `HandPickDiscardNightsnareV1Spec`
//! 20. `activated-mana-restricted-fixed-output-v1` (oracle `b9f3cf9f...`) -> `ActivatedManaRestrictedFixedOutputV1Spec`
//! 21. `temporary-target-player-draw-redirect-v1` (oracle `ba4f9450...`) -> `TemporaryTargetPlayerDrawRedirectV1Spec`
//! 22. `scry-revealed-creature-results-v1` (oracle `ba9cd7bc...`) -> `ScryRevealedCreatureResultsV1Spec`
//! 23. `ordinary-saga-chapter-1-v1` (oracle `bab5e9ce...`) -> `OrdinarySagaChapter1V1Spec`
//! 24. `fixed-controlled-spell-counter-loot-v1` (oracle `baf80db7...`) -> `FixedControlledSpellCounterLootV1Spec`
//! 25. `fixed-effect-clause-sequence-v1` (oracle `bb27bfdf...`) -> `FixedEffectClauseSequenceV1Spec`
//! 26. `etb-return-noncreature-nonland-mv-le-mana-spent-v1` (oracle `bb956492...`) -> `EtbReturnNoncreatureNonlandMvLeManaSpentV1Spec`
//! 27. `linked-nonland-hand-imprint-v1` (oracle `bbd0c406...`) -> `LinkedNonlandHandImprintV1Spec`
//! 28. `live-opponent-attack-requirements-v1-next-turn` (oracle `bc14356c...`) -> `LiveOpponentAttackRequirementsV1NextTurnSpec`
//! 29. `p2-b1-w04-vault-12-chapter-2-v1` (oracle `bc9d75e7...`) -> `P2B1W04Vault12Chapter2V1Spec`
//! 30. `source-power-self-counters-v1` (oracle `bccd722a...`) -> `SourcePowerSelfCountersV1Spec`
//! 31. `place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1` (oracle `be118a2d...`) -> `PlaceFixedCounterSet685f9bcd4e53f520UntargetedV1Spec`
//! 32. `fixed-typed-effect-source-combat-damage-player-trigger-v1` (oracle `be5a65fd...`) -> `FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec`
//! 33. `fixed-typed-effect-step-trigger-v1` (oracle `bea3ff6e...`) -> `FixedTypedEffectStepTriggerV1Spec`
//! 34. `fixed-next-spell-payment-grant-v1` (oracle `bfa20bc7...`) -> `FixedNextSpellPaymentGrantV1Spec`
//! 35. `fixed-typed-effect-public-face-up-trigger-v1` (oracle `c01411e0...`) -> `FixedTypedEffectPublicFaceUpTriggerV1Spec`
//! 36. `equipment-unattach-tap-and-protect-v1` (oracle `c03ae426...`) -> `EquipmentUnattachTapAndProtectV1Spec`
//! 37. `controlled-deathtouch-combat-poison-v1` (oracle `c0b1fba1...`) -> `ControlledDeathtouchCombatPoisonV1Spec`
//! 38. `linked-graveyard-aura-spell-v1` (oracle `c0d8fef4...`) -> `LinkedGraveyardAuraSpellV1Spec`
//! 39. `fixed-typed-effect-step-trigger-v1` (oracle `c12b8e31...`) -> `FixedTypedEffectStepTriggerV139Spec`
//! 40. `fixed-typed-effect-public-block-trigger-v1` (oracle `c152b677...`) -> `FixedTypedEffectPublicBlockTriggerV1Spec`
//! 41. `intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1` (oracle `c2679c32...`) -> `IntrinsicControlledCreatureDiedThisTurnAttackBlockUnSpec`
//! 42. `fixed-typed-effect-source-combat-damage-player-trigger-v1` (oracle `c2bd0c24...`) -> `FixedTypedEffectSourceCombatDamagePlayerTriggerV142Spec`
//! 43. `sudden-reclamation-mill-regrow-v1` (oracle `c34dec60...`) -> `SuddenReclamationMillRegrowV1Spec`
//! 44. `crew-and-saddle-toughness-contribution-v1` (oracle `c4272676...`) -> `CrewAndSaddleToughnessContributionV1Spec`
//! 45. `destroy-creature-or-planeswalker-then-paid-convoke-connive-v1` (oracle `c4660b3c...`) -> `DestroyCreatureOrPlaneswalkerThenPaidConvokeConniveVSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_23;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "composed-spell-effect-sequence-v1#01" => super::w8_bulk_sing_23::parse_composed_spell_effect_sequence_v1_spec(ctx.schema_version, node)
//!      - "create-fixed-creature-token-v2" => super::w8_bulk_sing_23::parse_create_fixed_creature_token_v2_spec(ctx.schema_version, node)
//!      - "printed-keyword-list-v1" => super::w8_bulk_sing_23::parse_printed_keyword_list_v1_spec(ctx.schema_version, node)
//!      - "fixed-hand-warp-grant-v1" => super::w8_bulk_sing_23::parse_fixed_hand_warp_grant_v1_spec(ctx.schema_version, node)
//!      - "source-death-power-basic-land-search-v1" => super::w8_bulk_sing_23::parse_source_death_power_basic_land_search_v1_spec(ctx.schema_version, node)
//!      - "draw-then-depleted-source-pilot-token-batch-v1" => super::w8_bulk_sing_23::parse_draw_then_depleted_source_pilot_token_batch_v1_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-source-attacks-trigger-v1" => super::w8_bulk_sing_23::parse_fixed_typed_effect_source_attacks_trigger_v1_spec(ctx.schema_version, node)
//!      - "loyalty-draw-discard-nonland-reflexive-damage-v1" => super::w8_bulk_sing_23::parse_loyalty_draw_discard_nonland_reflexive_damage_v1_spec(ctx.schema_version, node)
//!      - "intrinsic-defending-player-shared-subtype-block-unless-v1" => super::w8_bulk_sing_23::parse_intrinsic_defending_player_shared_subtype_block_spec(ctx.schema_version, node)
//!      - "revealed-permanent-counter-hand-v1" => super::w8_bulk_sing_23::parse_revealed_permanent_counter_hand_v1_spec(ctx.schema_version, node)
//!      - "fixed-source-characteristics-until-end-of-turn-v1" => super::w8_bulk_sing_23::parse_fixed_source_characteristics_until_end_of_turn_v_spec(ctx.schema_version, node)
//!      - "enduring-story-dwarf-trigger-multiplier-v1" => super::w8_bulk_sing_23::parse_enduring_story_dwarf_trigger_multiplier_v1_spec(ctx.schema_version, node)
//!      - "optional-committed-death-stat-copy-v1" => super::w8_bulk_sing_23::parse_optional_committed_death_stat_copy_v1_spec(ctx.schema_version, node)
//!      - "fixed-self-cast-after-three-own-turns-v7" => super::w8_bulk_sing_23::parse_fixed_self_cast_after_three_own_turns_v7_spec(ctx.schema_version, node)
//!      - "continuous-attached-fixed-characteristics-v1" => super::w8_bulk_sing_23::parse_continuous_attached_fixed_characteristics_v1_spec(ctx.schema_version, node)
//!      - "entered-this-turn-counters-draw-v1" => super::w8_bulk_sing_23::parse_entered_this_turn_counters_draw_v1_spec(ctx.schema_version, node)
//!      - "composed-spell-effect-sequence-v1#17" => super::w8_bulk_sing_23::parse_composed_spell_effect_sequence_v1_17_spec(ctx.schema_version, node)
//!      - "self-spell-cost-public-reduction-v1" => super::w8_bulk_sing_23::parse_self_spell_cost_public_reduction_v1_spec(ctx.schema_version, node)
//!      - "hand-pick-discard-nightsnare-v1" => super::w8_bulk_sing_23::parse_hand_pick_discard_nightsnare_v1_spec(ctx.schema_version, node)
//!      - "activated-mana-restricted-fixed-output-v1" => super::w8_bulk_sing_23::parse_activated_mana_restricted_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "temporary-target-player-draw-redirect-v1" => super::w8_bulk_sing_23::parse_temporary_target_player_draw_redirect_v1_spec(ctx.schema_version, node)
//!      - "scry-revealed-creature-results-v1" => super::w8_bulk_sing_23::parse_scry_revealed_creature_results_v1_spec(ctx.schema_version, node)
//!      - "ordinary-saga-chapter-1-v1" => super::w8_bulk_sing_23::parse_ordinary_saga_chapter_1_v1_spec(ctx.schema_version, node)
//!      - "fixed-controlled-spell-counter-loot-v1" => super::w8_bulk_sing_23::parse_fixed_controlled_spell_counter_loot_v1_spec(ctx.schema_version, node)
//!      - "fixed-effect-clause-sequence-v1" => super::w8_bulk_sing_23::parse_fixed_effect_clause_sequence_v1_spec(ctx.schema_version, node)
//!      - "etb-return-noncreature-nonland-mv-le-mana-spent-v1" => super::w8_bulk_sing_23::parse_etb_return_noncreature_nonland_mv_le_mana_spent_spec(ctx.schema_version, node)
//!      - "linked-nonland-hand-imprint-v1" => super::w8_bulk_sing_23::parse_linked_nonland_hand_imprint_v1_spec(ctx.schema_version, node)
//!      - "live-opponent-attack-requirements-v1-next-turn" => super::w8_bulk_sing_23::parse_live_opponent_attack_requirements_v1_next_turn_spec(ctx.schema_version, node)
//!      - "p2-b1-w04-vault-12-chapter-2-v1" => super::w8_bulk_sing_23::parse_p2_b1_w04_vault_12_chapter_2_v1_spec(ctx.schema_version, node)
//!      - "source-power-self-counters-v1" => super::w8_bulk_sing_23::parse_source_power_self_counters_v1_spec(ctx.schema_version, node)
//!      - "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1" => super::w8_bulk_sing_23::parse_place_fixed_counter_set_685f9bcd4e53f520_untarge_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-source-combat-damage-player-trigger-v1#32" => super::w8_bulk_sing_23::parse_fixed_typed_effect_source_combat_damage_player_t_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-step-trigger-v1#33" => super::w8_bulk_sing_23::parse_fixed_typed_effect_step_trigger_v1_spec(ctx.schema_version, node)
//!      - "fixed-next-spell-payment-grant-v1" => super::w8_bulk_sing_23::parse_fixed_next_spell_payment_grant_v1_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-public-face-up-trigger-v1" => super::w8_bulk_sing_23::parse_fixed_typed_effect_public_face_up_trigger_v1_spec(ctx.schema_version, node)
//!      - "equipment-unattach-tap-and-protect-v1" => super::w8_bulk_sing_23::parse_equipment_unattach_tap_and_protect_v1_spec(ctx.schema_version, node)
//!      - "controlled-deathtouch-combat-poison-v1" => super::w8_bulk_sing_23::parse_controlled_deathtouch_combat_poison_v1_spec(ctx.schema_version, node)
//!      - "linked-graveyard-aura-spell-v1" => super::w8_bulk_sing_23::parse_linked_graveyard_aura_spell_v1_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-step-trigger-v1#39" => super::w8_bulk_sing_23::parse_fixed_typed_effect_step_trigger_v1_39_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-public-block-trigger-v1" => super::w8_bulk_sing_23::parse_fixed_typed_effect_public_block_trigger_v1_spec(ctx.schema_version, node)
//!      - "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1" => super::w8_bulk_sing_23::parse_intrinsic_controlled_creature_died_this_turn_att_spec(ctx.schema_version, node)
//!      - "fixed-typed-effect-source-combat-damage-player-trigger-v1#42" => super::w8_bulk_sing_23::parse_fixed_typed_effect_source_combat_damage_player_t_42_spec(ctx.schema_version, node)
//!      - "sudden-reclamation-mill-regrow-v1" => super::w8_bulk_sing_23::parse_sudden_reclamation_mill_regrow_v1_spec(ctx.schema_version, node)
//!      - "crew-and-saddle-toughness-contribution-v1" => super::w8_bulk_sing_23::parse_crew_and_saddle_toughness_contribution_v1_spec(ctx.schema_version, node)
//!      - "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1" => super::w8_bulk_sing_23::parse_destroy_creature_or_planeswalker_then_paid_convo_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_23_SCHEMA_VERSION: u16 = 6;

const K01_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K02_CREATE_FIXED_CREATURE_TOKEN_V2_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K03_PRINTED_KEYWORD_LIST_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K04_FIXED_HAND_WARP_GRANT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K05_SOURCE_DEATH_POWER_BASIC_LAND_SEARCH_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K06_DRAW_THEN_DEPLETED_SOURCE_PILOT_TOKEN_BATCH_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K07_FIXED_TYPED_EFFECT_SOURCE_ATTACKS_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K08_LOYALTY_DRAW_DISCARD_NONLAND_REFLEXIVE_DAMAGE_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K09_INTRINSIC_DEFENDING_PLAYER_SHARED_SUBTYPE_BLOCK__KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K10_REVEALED_PERMANENT_COUNTER_HAND_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K11_FIXED_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_V_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K12_ENDURING_STORY_DWARF_TRIGGER_MULTIPLIER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K13_OPTIONAL_COMMITTED_DEATH_STAT_COPY_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K14_FIXED_SELF_CAST_AFTER_THREE_OWN_TURNS_V7_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K15_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K16_ENTERED_THIS_TURN_COUNTERS_DRAW_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K17_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K18_SELF_SPELL_COST_PUBLIC_REDUCTION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K19_HAND_PICK_DISCARD_NIGHTSNARE_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K20_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K21_TEMPORARY_TARGET_PLAYER_DRAW_REDIRECT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K22_SCRY_REVEALED_CREATURE_RESULTS_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K23_ORDINARY_SAGA_CHAPTER_1_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K24_FIXED_CONTROLLED_SPELL_COUNTER_LOOT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K25_FIXED_EFFECT_CLAUSE_SEQUENCE_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K26_ETB_RETURN_NONCREATURE_NONLAND_MV_LE_MANA_SPENT__KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K27_LINKED_NONLAND_HAND_IMPRINT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K28_LIVE_OPPONENT_ATTACK_REQUIREMENTS_V1_NEXT_TURN_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K29_P2_B1_W04_VAULT_12_CHAPTER_2_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K30_SOURCE_POWER_SELF_COUNTERS_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K31_PLACE_FIXED_COUNTER_SET_685F9BCD4E53F520_UNTARGE_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K32_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_T_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K33_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K34_FIXED_NEXT_SPELL_PAYMENT_GRANT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K35_FIXED_TYPED_EFFECT_PUBLIC_FACE_UP_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K36_EQUIPMENT_UNATTACH_TAP_AND_PROTECT_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K37_CONTROLLED_DEATHTOUCH_COMBAT_POISON_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K38_LINKED_GRAVEYARD_AURA_SPELL_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K39_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K40_FIXED_TYPED_EFFECT_PUBLIC_BLOCK_TRIGGER_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K41_INTRINSIC_CONTROLLED_CREATURE_DIED_THIS_TURN_ATT_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K42_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_T_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K43_SUDDEN_RECLAMATION_MILL_REGROW_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K44_CREW_AND_SADDLE_TOUGHNESS_CONTRIBUTION_V1_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];
const K45_DESTROY_CREATURE_OR_PLANESWALKER_THEN_PAID_CONVO_KEYS: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateFixedCreatureTokenV2Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordListV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedHandWarpGrantV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceDeathPowerBasicLandSearchV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawThenDepletedSourcePilotTokenBatchV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceAttacksTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyDrawDiscardNonlandReflexiveDamageV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicDefendingPlayerSharedSubtypeBlockUnlessV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealedPermanentCounterHandV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSourceCharacteristicsUntilEndOfTurnV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnduringStoryDwarfTriggerMultiplierV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalCommittedDeathStatCopyV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCastAfterThreeOwnTurnsV7Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAttachedFixedCharacteristicsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnteredThisTurnCountersDrawV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ComposedSpellEffectSequenceV117Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCostPublicReductionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandPickDiscardNightsnareV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedManaRestrictedFixedOutputV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryTargetPlayerDrawRedirectV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScryRevealedCreatureResultsV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrdinarySagaChapter1V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedControlledSpellCounterLootV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedEffectClauseSequenceV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbReturnNoncreatureNonlandMvLeManaSpentV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedNonlandHandImprintV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LiveOpponentAttackRequirementsV1NextTurnSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B1W04Vault12Chapter2V1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourcePowerSelfCountersV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceFixedCounterSet685f9bcd4e53f520UntargetedV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedNextSpellPaymentGrantV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicFaceUpTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquipmentUnattachTapAndProtectV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControlledDeathtouchCombatPoisonV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedGraveyardAuraSpellV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectStepTriggerV139Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectPublicBlockTriggerV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicControlledCreatureDiedThisTurnAttackBlockUnSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceCombatDamagePlayerTriggerV142Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuddenReclamationMillRegrowV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewAndSaddleToughnessContributionV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyCreatureOrPlaneswalkerThenPaidConvokeConniveVSpec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub template_id: String,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_composed_spell_effect_sequence_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ComposedSpellEffectSequenceV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for composed-spell-effect-sequence-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for composed-spell-effect-sequence-v1")
    })?;
    if !has_exact_keys(map, K01_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for composed-spell-effect-sequence-v1",
        ));
    }
    let spec: ComposedSpellEffectSequenceV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid composed-spell-effect-sequence-v1 spec: {err}"))
    })?;
    if spec.handler_id != "composed-spell-effect-sequence-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for composed-spell-effect-sequence-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_create_fixed_creature_token_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateFixedCreatureTokenV2Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create-fixed-creature-token-v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create-fixed-creature-token-v2")
    })?;
    if !has_exact_keys(map, K02_CREATE_FIXED_CREATURE_TOKEN_V2_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create-fixed-creature-token-v2",
        ));
    }
    let spec: CreateFixedCreatureTokenV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create-fixed-creature-token-v2 spec: {err}"))
    })?;
    if spec.handler_id != "create-fixed-creature-token-v2" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for create-fixed-creature-token-v2: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_printed_keyword_list_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PrintedKeywordListV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for printed-keyword-list-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for printed-keyword-list-v1")
    })?;
    if !has_exact_keys(map, K03_PRINTED_KEYWORD_LIST_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for printed-keyword-list-v1",
        ));
    }
    let spec: PrintedKeywordListV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid printed-keyword-list-v1 spec: {err}"))
    })?;
    if spec.handler_id != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for printed-keyword-list-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_hand_warp_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedHandWarpGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-hand-warp-grant-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-hand-warp-grant-v1")
    })?;
    if !has_exact_keys(map, K04_FIXED_HAND_WARP_GRANT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-hand-warp-grant-v1",
        ));
    }
    let spec: FixedHandWarpGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-hand-warp-grant-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-hand-warp-grant-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-hand-warp-grant-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_source_death_power_basic_land_search_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SourceDeathPowerBasicLandSearchV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for source-death-power-basic-land-search-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for source-death-power-basic-land-search-v1")
    })?;
    if !has_exact_keys(map, K05_SOURCE_DEATH_POWER_BASIC_LAND_SEARCH_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for source-death-power-basic-land-search-v1",
        ));
    }
    let spec: SourceDeathPowerBasicLandSearchV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid source-death-power-basic-land-search-v1 spec: {err}"))
    })?;
    if spec.handler_id != "source-death-power-basic-land-search-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for source-death-power-basic-land-search-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_draw_then_depleted_source_pilot_token_batch_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawThenDepletedSourcePilotTokenBatchV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw-then-depleted-source-pilot-token-batch-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw-then-depleted-source-pilot-token-batch-v1")
    })?;
    if !has_exact_keys(map, K06_DRAW_THEN_DEPLETED_SOURCE_PILOT_TOKEN_BATCH_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw-then-depleted-source-pilot-token-batch-v1",
        ));
    }
    let spec: DrawThenDepletedSourcePilotTokenBatchV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw-then-depleted-source-pilot-token-batch-v1 spec: {err}"))
    })?;
    if spec.handler_id != "draw-then-depleted-source-pilot-token-batch-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for draw-then-depleted-source-pilot-token-batch-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_source_attacks_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectSourceAttacksTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-source-attacks-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-source-attacks-trigger-v1")
    })?;
    if !has_exact_keys(map, K07_FIXED_TYPED_EFFECT_SOURCE_ATTACKS_TRIGGER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-source-attacks-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectSourceAttacksTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-source-attacks-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-source-attacks-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-source-attacks-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_loyalty_draw_discard_nonland_reflexive_damage_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LoyaltyDrawDiscardNonlandReflexiveDamageV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for loyalty-draw-discard-nonland-reflexive-damage-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for loyalty-draw-discard-nonland-reflexive-damage-v1")
    })?;
    if !has_exact_keys(map, K08_LOYALTY_DRAW_DISCARD_NONLAND_REFLEXIVE_DAMAGE_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for loyalty-draw-discard-nonland-reflexive-damage-v1",
        ));
    }
    let spec: LoyaltyDrawDiscardNonlandReflexiveDamageV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid loyalty-draw-discard-nonland-reflexive-damage-v1 spec: {err}"))
    })?;
    if spec.handler_id != "loyalty-draw-discard-nonland-reflexive-damage-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for loyalty-draw-discard-nonland-reflexive-damage-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_intrinsic_defending_player_shared_subtype_block_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicDefendingPlayerSharedSubtypeBlockUnlessV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-defending-player-shared-subtype-block-unless-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-defending-player-shared-subtype-block-unless-v1")
    })?;
    if !has_exact_keys(map, K09_INTRINSIC_DEFENDING_PLAYER_SHARED_SUBTYPE_BLOCK__KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-defending-player-shared-subtype-block-unless-v1",
        ));
    }
    let spec: IntrinsicDefendingPlayerSharedSubtypeBlockUnlessV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-defending-player-shared-subtype-block-unless-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-defending-player-shared-subtype-block-unless-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for intrinsic-defending-player-shared-subtype-block-unless-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_revealed_permanent_counter_hand_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealedPermanentCounterHandV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for revealed-permanent-counter-hand-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for revealed-permanent-counter-hand-v1")
    })?;
    if !has_exact_keys(map, K10_REVEALED_PERMANENT_COUNTER_HAND_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for revealed-permanent-counter-hand-v1",
        ));
    }
    let spec: RevealedPermanentCounterHandV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid revealed-permanent-counter-hand-v1 spec: {err}"))
    })?;
    if spec.handler_id != "revealed-permanent-counter-hand-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for revealed-permanent-counter-hand-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_source_characteristics_until_end_of_turn_v_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedSourceCharacteristicsUntilEndOfTurnV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-source-characteristics-until-end-of-turn-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-source-characteristics-until-end-of-turn-v1")
    })?;
    if !has_exact_keys(map, K11_FIXED_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_V_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-source-characteristics-until-end-of-turn-v1",
        ));
    }
    let spec: FixedSourceCharacteristicsUntilEndOfTurnV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-source-characteristics-until-end-of-turn-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-source-characteristics-until-end-of-turn-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-source-characteristics-until-end-of-turn-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_enduring_story_dwarf_trigger_multiplier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EnduringStoryDwarfTriggerMultiplierV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for enduring-story-dwarf-trigger-multiplier-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for enduring-story-dwarf-trigger-multiplier-v1")
    })?;
    if !has_exact_keys(map, K12_ENDURING_STORY_DWARF_TRIGGER_MULTIPLIER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for enduring-story-dwarf-trigger-multiplier-v1",
        ));
    }
    let spec: EnduringStoryDwarfTriggerMultiplierV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid enduring-story-dwarf-trigger-multiplier-v1 spec: {err}"))
    })?;
    if spec.handler_id != "enduring-story-dwarf-trigger-multiplier-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for enduring-story-dwarf-trigger-multiplier-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_optional_committed_death_stat_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalCommittedDeathStatCopyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for optional-committed-death-stat-copy-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional-committed-death-stat-copy-v1")
    })?;
    if !has_exact_keys(map, K13_OPTIONAL_COMMITTED_DEATH_STAT_COPY_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for optional-committed-death-stat-copy-v1",
        ));
    }
    let spec: OptionalCommittedDeathStatCopyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid optional-committed-death-stat-copy-v1 spec: {err}"))
    })?;
    if spec.handler_id != "optional-committed-death-stat-copy-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for optional-committed-death-stat-copy-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_self_cast_after_three_own_turns_v7_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedSelfCastAfterThreeOwnTurnsV7Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-self-cast-after-three-own-turns-v7",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-self-cast-after-three-own-turns-v7")
    })?;
    if !has_exact_keys(map, K14_FIXED_SELF_CAST_AFTER_THREE_OWN_TURNS_V7_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-self-cast-after-three-own-turns-v7",
        ));
    }
    let spec: FixedSelfCastAfterThreeOwnTurnsV7Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-self-cast-after-three-own-turns-v7 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-self-cast-after-three-own-turns-v7" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-self-cast-after-three-own-turns-v7: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_continuous_attached_fixed_characteristics_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAttachedFixedCharacteristicsV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous-attached-fixed-characteristics-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous-attached-fixed-characteristics-v1")
    })?;
    if !has_exact_keys(map, K15_CONTINUOUS_ATTACHED_FIXED_CHARACTERISTICS_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous-attached-fixed-characteristics-v1",
        ));
    }
    let spec: ContinuousAttachedFixedCharacteristicsV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous-attached-fixed-characteristics-v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous-attached-fixed-characteristics-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for continuous-attached-fixed-characteristics-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_entered_this_turn_counters_draw_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EnteredThisTurnCountersDrawV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for entered-this-turn-counters-draw-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for entered-this-turn-counters-draw-v1")
    })?;
    if !has_exact_keys(map, K16_ENTERED_THIS_TURN_COUNTERS_DRAW_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for entered-this-turn-counters-draw-v1",
        ));
    }
    let spec: EnteredThisTurnCountersDrawV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid entered-this-turn-counters-draw-v1 spec: {err}"))
    })?;
    if spec.handler_id != "entered-this-turn-counters-draw-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for entered-this-turn-counters-draw-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_composed_spell_effect_sequence_v1_17_spec(schema_version: u16, node: &Value) -> LoweringResult<ComposedSpellEffectSequenceV117Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for composed-spell-effect-sequence-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for composed-spell-effect-sequence-v1")
    })?;
    if !has_exact_keys(map, K17_COMPOSED_SPELL_EFFECT_SEQUENCE_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for composed-spell-effect-sequence-v1",
        ));
    }
    let spec: ComposedSpellEffectSequenceV117Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid composed-spell-effect-sequence-v1 spec: {err}"))
    })?;
    if spec.handler_id != "composed-spell-effect-sequence-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for composed-spell-effect-sequence-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_self_spell_cost_public_reduction_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfSpellCostPublicReductionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for self-spell-cost-public-reduction-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for self-spell-cost-public-reduction-v1")
    })?;
    if !has_exact_keys(map, K18_SELF_SPELL_COST_PUBLIC_REDUCTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for self-spell-cost-public-reduction-v1",
        ));
    }
    let spec: SelfSpellCostPublicReductionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid self-spell-cost-public-reduction-v1 spec: {err}"))
    })?;
    if spec.handler_id != "self-spell-cost-public-reduction-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for self-spell-cost-public-reduction-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_hand_pick_discard_nightsnare_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<HandPickDiscardNightsnareV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for hand-pick-discard-nightsnare-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for hand-pick-discard-nightsnare-v1")
    })?;
    if !has_exact_keys(map, K19_HAND_PICK_DISCARD_NIGHTSNARE_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for hand-pick-discard-nightsnare-v1",
        ));
    }
    let spec: HandPickDiscardNightsnareV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid hand-pick-discard-nightsnare-v1 spec: {err}"))
    })?;
    if spec.handler_id != "hand-pick-discard-nightsnare-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for hand-pick-discard-nightsnare-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_activated_mana_restricted_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivatedManaRestrictedFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activated-mana-restricted-fixed-output-v1")
    })?;
    if !has_exact_keys(map, K20_ACTIVATED_MANA_RESTRICTED_FIXED_OUTPUT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activated-mana-restricted-fixed-output-v1",
        ));
    }
    let spec: ActivatedManaRestrictedFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activated-mana-restricted-fixed-output-v1 spec: {err}"))
    })?;
    if spec.handler_id != "activated-mana-restricted-fixed-output-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for activated-mana-restricted-fixed-output-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_temporary_target_player_draw_redirect_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TemporaryTargetPlayerDrawRedirectV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for temporary-target-player-draw-redirect-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for temporary-target-player-draw-redirect-v1")
    })?;
    if !has_exact_keys(map, K21_TEMPORARY_TARGET_PLAYER_DRAW_REDIRECT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for temporary-target-player-draw-redirect-v1",
        ));
    }
    let spec: TemporaryTargetPlayerDrawRedirectV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid temporary-target-player-draw-redirect-v1 spec: {err}"))
    })?;
    if spec.handler_id != "temporary-target-player-draw-redirect-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for temporary-target-player-draw-redirect-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_scry_revealed_creature_results_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ScryRevealedCreatureResultsV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for scry-revealed-creature-results-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for scry-revealed-creature-results-v1")
    })?;
    if !has_exact_keys(map, K22_SCRY_REVEALED_CREATURE_RESULTS_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for scry-revealed-creature-results-v1",
        ));
    }
    let spec: ScryRevealedCreatureResultsV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid scry-revealed-creature-results-v1 spec: {err}"))
    })?;
    if spec.handler_id != "scry-revealed-creature-results-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for scry-revealed-creature-results-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_ordinary_saga_chapter_1_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OrdinarySagaChapter1V1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ordinary-saga-chapter-1-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ordinary-saga-chapter-1-v1")
    })?;
    if !has_exact_keys(map, K23_ORDINARY_SAGA_CHAPTER_1_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ordinary-saga-chapter-1-v1",
        ));
    }
    let spec: OrdinarySagaChapter1V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ordinary-saga-chapter-1-v1 spec: {err}"))
    })?;
    if spec.handler_id != "ordinary-saga-chapter-1-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for ordinary-saga-chapter-1-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_controlled_spell_counter_loot_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedControlledSpellCounterLootV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-controlled-spell-counter-loot-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-controlled-spell-counter-loot-v1")
    })?;
    if !has_exact_keys(map, K24_FIXED_CONTROLLED_SPELL_COUNTER_LOOT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-controlled-spell-counter-loot-v1",
        ));
    }
    let spec: FixedControlledSpellCounterLootV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-controlled-spell-counter-loot-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-controlled-spell-counter-loot-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-controlled-spell-counter-loot-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_effect_clause_sequence_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedEffectClauseSequenceV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-effect-clause-sequence-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-effect-clause-sequence-v1")
    })?;
    if !has_exact_keys(map, K25_FIXED_EFFECT_CLAUSE_SEQUENCE_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-effect-clause-sequence-v1",
        ));
    }
    let spec: FixedEffectClauseSequenceV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-effect-clause-sequence-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-effect-clause-sequence-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-effect-clause-sequence-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_etb_return_noncreature_nonland_mv_le_mana_spent_spec(schema_version: u16, node: &Value) -> LoweringResult<EtbReturnNoncreatureNonlandMvLeManaSpentV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for etb-return-noncreature-nonland-mv-le-mana-spent-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for etb-return-noncreature-nonland-mv-le-mana-spent-v1")
    })?;
    if !has_exact_keys(map, K26_ETB_RETURN_NONCREATURE_NONLAND_MV_LE_MANA_SPENT__KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for etb-return-noncreature-nonland-mv-le-mana-spent-v1",
        ));
    }
    let spec: EtbReturnNoncreatureNonlandMvLeManaSpentV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid etb-return-noncreature-nonland-mv-le-mana-spent-v1 spec: {err}"))
    })?;
    if spec.handler_id != "etb-return-noncreature-nonland-mv-le-mana-spent-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for etb-return-noncreature-nonland-mv-le-mana-spent-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_linked_nonland_hand_imprint_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedNonlandHandImprintV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked-nonland-hand-imprint-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked-nonland-hand-imprint-v1")
    })?;
    if !has_exact_keys(map, K27_LINKED_NONLAND_HAND_IMPRINT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked-nonland-hand-imprint-v1",
        ));
    }
    let spec: LinkedNonlandHandImprintV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked-nonland-hand-imprint-v1 spec: {err}"))
    })?;
    if spec.handler_id != "linked-nonland-hand-imprint-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for linked-nonland-hand-imprint-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_live_opponent_attack_requirements_v1_next_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<LiveOpponentAttackRequirementsV1NextTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for live-opponent-attack-requirements-v1-next-turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for live-opponent-attack-requirements-v1-next-turn")
    })?;
    if !has_exact_keys(map, K28_LIVE_OPPONENT_ATTACK_REQUIREMENTS_V1_NEXT_TURN_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for live-opponent-attack-requirements-v1-next-turn",
        ));
    }
    let spec: LiveOpponentAttackRequirementsV1NextTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid live-opponent-attack-requirements-v1-next-turn spec: {err}"))
    })?;
    if spec.handler_id != "live-opponent-attack-requirements-v1-next-turn" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for live-opponent-attack-requirements-v1-next-turn: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_p2_b1_w04_vault_12_chapter_2_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B1W04Vault12Chapter2V1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b1-w04-vault-12-chapter-2-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b1-w04-vault-12-chapter-2-v1")
    })?;
    if !has_exact_keys(map, K29_P2_B1_W04_VAULT_12_CHAPTER_2_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b1-w04-vault-12-chapter-2-v1",
        ));
    }
    let spec: P2B1W04Vault12Chapter2V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid p2-b1-w04-vault-12-chapter-2-v1 spec: {err}"))
    })?;
    if spec.handler_id != "p2-b1-w04-vault-12-chapter-2-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for p2-b1-w04-vault-12-chapter-2-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_source_power_self_counters_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SourcePowerSelfCountersV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for source-power-self-counters-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for source-power-self-counters-v1")
    })?;
    if !has_exact_keys(map, K30_SOURCE_POWER_SELF_COUNTERS_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for source-power-self-counters-v1",
        ));
    }
    let spec: SourcePowerSelfCountersV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid source-power-self-counters-v1 spec: {err}"))
    })?;
    if spec.handler_id != "source-power-self-counters-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for source-power-self-counters-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_place_fixed_counter_set_685f9bcd4e53f520_untarge_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceFixedCounterSet685f9bcd4e53f520UntargetedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1")
    })?;
    if !has_exact_keys(map, K31_PLACE_FIXED_COUNTER_SET_685F9BCD4E53F520_UNTARGE_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1",
        ));
    }
    let spec: PlaceFixedCounterSet685f9bcd4e53f520UntargetedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1 spec: {err}"))
    })?;
    if spec.handler_id != "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_source_combat_damage_player_t_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-source-combat-damage-player-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-source-combat-damage-player-trigger-v1")
    })?;
    if !has_exact_keys(map, K32_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_T_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-source-combat-damage-player-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectSourceCombatDamagePlayerTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-source-combat-damage-player-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-source-combat-damage-player-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-source-combat-damage-player-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_step_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectStepTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-step-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-step-trigger-v1")
    })?;
    if !has_exact_keys(map, K33_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-step-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectStepTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-step-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-step-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-step-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_next_spell_payment_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedNextSpellPaymentGrantV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-next-spell-payment-grant-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-next-spell-payment-grant-v1")
    })?;
    if !has_exact_keys(map, K34_FIXED_NEXT_SPELL_PAYMENT_GRANT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-next-spell-payment-grant-v1",
        ));
    }
    let spec: FixedNextSpellPaymentGrantV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-next-spell-payment-grant-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-next-spell-payment-grant-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-next-spell-payment-grant-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_public_face_up_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectPublicFaceUpTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-public-face-up-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-public-face-up-trigger-v1")
    })?;
    if !has_exact_keys(map, K35_FIXED_TYPED_EFFECT_PUBLIC_FACE_UP_TRIGGER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-public-face-up-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectPublicFaceUpTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-public-face-up-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-public-face-up-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-public-face-up-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_equipment_unattach_tap_and_protect_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EquipmentUnattachTapAndProtectV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for equipment-unattach-tap-and-protect-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for equipment-unattach-tap-and-protect-v1")
    })?;
    if !has_exact_keys(map, K36_EQUIPMENT_UNATTACH_TAP_AND_PROTECT_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for equipment-unattach-tap-and-protect-v1",
        ));
    }
    let spec: EquipmentUnattachTapAndProtectV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid equipment-unattach-tap-and-protect-v1 spec: {err}"))
    })?;
    if spec.handler_id != "equipment-unattach-tap-and-protect-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for equipment-unattach-tap-and-protect-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_controlled_deathtouch_combat_poison_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ControlledDeathtouchCombatPoisonV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for controlled-deathtouch-combat-poison-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for controlled-deathtouch-combat-poison-v1")
    })?;
    if !has_exact_keys(map, K37_CONTROLLED_DEATHTOUCH_COMBAT_POISON_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for controlled-deathtouch-combat-poison-v1",
        ));
    }
    let spec: ControlledDeathtouchCombatPoisonV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid controlled-deathtouch-combat-poison-v1 spec: {err}"))
    })?;
    if spec.handler_id != "controlled-deathtouch-combat-poison-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for controlled-deathtouch-combat-poison-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_linked_graveyard_aura_spell_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedGraveyardAuraSpellV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for linked-graveyard-aura-spell-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked-graveyard-aura-spell-v1")
    })?;
    if !has_exact_keys(map, K38_LINKED_GRAVEYARD_AURA_SPELL_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for linked-graveyard-aura-spell-v1",
        ));
    }
    let spec: LinkedGraveyardAuraSpellV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked-graveyard-aura-spell-v1 spec: {err}"))
    })?;
    if spec.handler_id != "linked-graveyard-aura-spell-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for linked-graveyard-aura-spell-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_step_trigger_v1_39_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectStepTriggerV139Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-step-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-step-trigger-v1")
    })?;
    if !has_exact_keys(map, K39_FIXED_TYPED_EFFECT_STEP_TRIGGER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-step-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectStepTriggerV139Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-step-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-step-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-step-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_public_block_trigger_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectPublicBlockTriggerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-public-block-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-public-block-trigger-v1")
    })?;
    if !has_exact_keys(map, K40_FIXED_TYPED_EFFECT_PUBLIC_BLOCK_TRIGGER_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-public-block-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectPublicBlockTriggerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-public-block-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-public-block-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-public-block-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_intrinsic_controlled_creature_died_this_turn_att_spec(schema_version: u16, node: &Value) -> LoweringResult<IntrinsicControlledCreatureDiedThisTurnAttackBlockUnSpec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1")
    })?;
    if !has_exact_keys(map, K41_INTRINSIC_CONTROLLED_CREATURE_DIED_THIS_TURN_ATT_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1",
        ));
    }
    let spec: IntrinsicControlledCreatureDiedThisTurnAttackBlockUnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1 spec: {err}"))
    })?;
    if spec.handler_id != "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_source_combat_damage_player_t_42_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectSourceCombatDamagePlayerTriggerV142Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-typed-effect-source-combat-damage-player-trigger-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-typed-effect-source-combat-damage-player-trigger-v1")
    })?;
    if !has_exact_keys(map, K42_FIXED_TYPED_EFFECT_SOURCE_COMBAT_DAMAGE_PLAYER_T_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-typed-effect-source-combat-damage-player-trigger-v1",
        ));
    }
    let spec: FixedTypedEffectSourceCombatDamagePlayerTriggerV142Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-typed-effect-source-combat-damage-player-trigger-v1 spec: {err}"))
    })?;
    if spec.handler_id != "fixed-typed-effect-source-combat-damage-player-trigger-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for fixed-typed-effect-source-combat-damage-player-trigger-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_sudden_reclamation_mill_regrow_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SuddenReclamationMillRegrowV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for sudden-reclamation-mill-regrow-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for sudden-reclamation-mill-regrow-v1")
    })?;
    if !has_exact_keys(map, K43_SUDDEN_RECLAMATION_MILL_REGROW_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for sudden-reclamation-mill-regrow-v1",
        ));
    }
    let spec: SuddenReclamationMillRegrowV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid sudden-reclamation-mill-regrow-v1 spec: {err}"))
    })?;
    if spec.handler_id != "sudden-reclamation-mill-regrow-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for sudden-reclamation-mill-regrow-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_crew_and_saddle_toughness_contribution_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CrewAndSaddleToughnessContributionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for crew-and-saddle-toughness-contribution-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for crew-and-saddle-toughness-contribution-v1")
    })?;
    if !has_exact_keys(map, K44_CREW_AND_SADDLE_TOUGHNESS_CONTRIBUTION_V1_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for crew-and-saddle-toughness-contribution-v1",
        ));
    }
    let spec: CrewAndSaddleToughnessContributionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid crew-and-saddle-toughness-contribution-v1 spec: {err}"))
    })?;
    if spec.handler_id != "crew-and-saddle-toughness-contribution-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for crew-and-saddle-toughness-contribution-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

pub fn parse_destroy_creature_or_planeswalker_then_paid_convo_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyCreatureOrPlaneswalkerThenPaidConvokeConniveVSpec> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1")
    })?;
    if !has_exact_keys(map, K45_DESTROY_CREATURE_OR_PLANESWALKER_THEN_PAID_CONVO_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1",
        ));
    }
    let spec: DestroyCreatureOrPlaneswalkerThenPaidConvokeConniveVSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy-creature-or-planeswalker-then-paid-convoke-connive-v1 spec: {err}"))
    })?;
    if spec.handler_id != "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1" {
        return Err(LoweringError::native(format!(
            "unexpected handler_id for destroy-creature-or-planeswalker-then-paid-convoke-connive-v1: {}", spec.handler_id
        )));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified Dispatcher
// ---------------------------------------------------------------------------

pub fn dispatch_w8_bulk_sing_23(schema_version: u16, handler_key: &str, node: &Value) -> LoweringResult<Option<Value>> {
    if schema_version < MIN_W8_BULK_SING_23_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for dispatch_w8_bulk_sing_23",
        ));
    }
    match handler_key {
        "composed-spell-effect-sequence-v1#01" => {
            let spec = parse_composed_spell_effect_sequence_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "create-fixed-creature-token-v2" => {
            let spec = parse_create_fixed_creature_token_v2_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "printed-keyword-list-v1" => {
            let spec = parse_printed_keyword_list_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-hand-warp-grant-v1" => {
            let spec = parse_fixed_hand_warp_grant_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "source-death-power-basic-land-search-v1" => {
            let spec = parse_source_death_power_basic_land_search_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "draw-then-depleted-source-pilot-token-batch-v1" => {
            let spec = parse_draw_then_depleted_source_pilot_token_batch_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-source-attacks-trigger-v1" => {
            let spec = parse_fixed_typed_effect_source_attacks_trigger_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "loyalty-draw-discard-nonland-reflexive-damage-v1" => {
            let spec = parse_loyalty_draw_discard_nonland_reflexive_damage_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "intrinsic-defending-player-shared-subtype-block-unless-v1" => {
            let spec = parse_intrinsic_defending_player_shared_subtype_block_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "revealed-permanent-counter-hand-v1" => {
            let spec = parse_revealed_permanent_counter_hand_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-source-characteristics-until-end-of-turn-v1" => {
            let spec = parse_fixed_source_characteristics_until_end_of_turn_v_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "enduring-story-dwarf-trigger-multiplier-v1" => {
            let spec = parse_enduring_story_dwarf_trigger_multiplier_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "optional-committed-death-stat-copy-v1" => {
            let spec = parse_optional_committed_death_stat_copy_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-self-cast-after-three-own-turns-v7" => {
            let spec = parse_fixed_self_cast_after_three_own_turns_v7_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "continuous-attached-fixed-characteristics-v1" => {
            let spec = parse_continuous_attached_fixed_characteristics_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "entered-this-turn-counters-draw-v1" => {
            let spec = parse_entered_this_turn_counters_draw_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "composed-spell-effect-sequence-v1#17" => {
            let spec = parse_composed_spell_effect_sequence_v1_17_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "self-spell-cost-public-reduction-v1" => {
            let spec = parse_self_spell_cost_public_reduction_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "hand-pick-discard-nightsnare-v1" => {
            let spec = parse_hand_pick_discard_nightsnare_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "activated-mana-restricted-fixed-output-v1" => {
            let spec = parse_activated_mana_restricted_fixed_output_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "temporary-target-player-draw-redirect-v1" => {
            let spec = parse_temporary_target_player_draw_redirect_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "scry-revealed-creature-results-v1" => {
            let spec = parse_scry_revealed_creature_results_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "ordinary-saga-chapter-1-v1" => {
            let spec = parse_ordinary_saga_chapter_1_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-controlled-spell-counter-loot-v1" => {
            let spec = parse_fixed_controlled_spell_counter_loot_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-effect-clause-sequence-v1" => {
            let spec = parse_fixed_effect_clause_sequence_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "etb-return-noncreature-nonland-mv-le-mana-spent-v1" => {
            let spec = parse_etb_return_noncreature_nonland_mv_le_mana_spent_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "linked-nonland-hand-imprint-v1" => {
            let spec = parse_linked_nonland_hand_imprint_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "live-opponent-attack-requirements-v1-next-turn" => {
            let spec = parse_live_opponent_attack_requirements_v1_next_turn_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "p2-b1-w04-vault-12-chapter-2-v1" => {
            let spec = parse_p2_b1_w04_vault_12_chapter_2_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "source-power-self-counters-v1" => {
            let spec = parse_source_power_self_counters_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1" => {
            let spec = parse_place_fixed_counter_set_685f9bcd4e53f520_untarge_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-source-combat-damage-player-trigger-v1#32" => {
            let spec = parse_fixed_typed_effect_source_combat_damage_player_t_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-step-trigger-v1#33" => {
            let spec = parse_fixed_typed_effect_step_trigger_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-next-spell-payment-grant-v1" => {
            let spec = parse_fixed_next_spell_payment_grant_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-public-face-up-trigger-v1" => {
            let spec = parse_fixed_typed_effect_public_face_up_trigger_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "equipment-unattach-tap-and-protect-v1" => {
            let spec = parse_equipment_unattach_tap_and_protect_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "controlled-deathtouch-combat-poison-v1" => {
            let spec = parse_controlled_deathtouch_combat_poison_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "linked-graveyard-aura-spell-v1" => {
            let spec = parse_linked_graveyard_aura_spell_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-step-trigger-v1#39" => {
            let spec = parse_fixed_typed_effect_step_trigger_v1_39_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-public-block-trigger-v1" => {
            let spec = parse_fixed_typed_effect_public_block_trigger_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1" => {
            let spec = parse_intrinsic_controlled_creature_died_this_turn_att_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "fixed-typed-effect-source-combat-damage-player-trigger-v1#42" => {
            let spec = parse_fixed_typed_effect_source_combat_damage_player_t_42_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "sudden-reclamation-mill-regrow-v1" => {
            let spec = parse_sudden_reclamation_mill_regrow_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "crew-and-saddle-toughness-contribution-v1" => {
            let spec = parse_crew_and_saddle_toughness_contribution_v1_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1" => {
            let spec = parse_destroy_creature_or_planeswalker_then_paid_convo_spec(schema_version, node)?;
            serde_json::to_value(spec)
                .map(Some)
                .map_err(|err| LoweringError::native(format!("serialize error: {err}")))
        }
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (Real Corpus Payloads)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_group_01_to_05_and_dispatch() {
        let n01 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "composed-spell-effect-sequence-v1",
            "schema_version": 6,
            "template_id": "composed-spell-effect-sequence-v1"
        });
        let s01 = parse_composed_spell_effect_sequence_v1_spec(6, &n01).expect("composed-spell-effect-sequence-v1");
        assert_eq!(s01.handler_id, "composed-spell-effect-sequence-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "composed-spell-effect-sequence-v1#01", &n01).expect("dispatch").is_some());
        let n02 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "permanent.enter.self",
            "face_id": "front",
            "handler_id": "create-fixed-creature-token-v2",
            "schema_version": 6,
            "template_id": "create-fixed-creature-token-v2"
        });
        let s02 = parse_create_fixed_creature_token_v2_spec(6, &n02).expect("create-fixed-creature-token-v2");
        assert_eq!(s02.handler_id, "create-fixed-creature-token-v2");
        assert!(dispatch_w8_bulk_sing_23(6, "create-fixed-creature-token-v2", &n02).expect("dispatch").is_some());
        let n03 = json!({
            "ability_id": "static:Skin Invasion:n1",
            "active_zone": "battlefield",
            "event": "continuous",
            "face_id": "Skin Invasion",
            "handler_id": "printed-keyword-list-v1",
            "schema_version": 6,
            "template_id": "printed-keyword-list-v1"
        });
        let s03 = parse_printed_keyword_list_v1_spec(6, &n03).expect("printed-keyword-list-v1");
        assert_eq!(s03.handler_id, "printed-keyword-list-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "printed-keyword-list-v1", &n03).expect("dispatch").is_some());
        let n04 = json!({
            "ability_id": "static:front:n2",
            "active_zone": "battlefield",
            "event": "characteristics.evaluate",
            "face_id": "front",
            "handler_id": "fixed-hand-warp-grant-v1",
            "schema_version": 6,
            "template_id": "fixed-hand-warp-grant-v1"
        });
        let s04 = parse_fixed_hand_warp_grant_v1_spec(6, &n04).expect("fixed-hand-warp-grant-v1");
        assert_eq!(s04.handler_id, "fixed-hand-warp-grant-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-hand-warp-grant-v1", &n04).expect("dispatch").is_some());
        let n05 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "creature.dies.self",
            "face_id": "front",
            "handler_id": "source-death-power-basic-land-search-v1",
            "schema_version": 6,
            "template_id": "source-death-power-basic-land-search-v1"
        });
        let s05 = parse_source_death_power_basic_land_search_v1_spec(6, &n05).expect("source-death-power-basic-land-search-v1");
        assert_eq!(s05.handler_id, "source-death-power-basic-land-search-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "source-death-power-basic-land-search-v1", &n05).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_06_to_10_and_dispatch() {
        let n06 = json!({
            "ability_id": "ability:ab2",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "draw-then-depleted-source-pilot-token-batch-v1",
            "schema_version": 6,
            "template_id": "draw-then-depleted-source-pilot-token-batch-v1"
        });
        let s06 = parse_draw_then_depleted_source_pilot_token_batch_v1_spec(6, &n06).expect("draw-then-depleted-source-pilot-token-batch-v1");
        assert_eq!(s06.handler_id, "draw-then-depleted-source-pilot-token-batch-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "draw-then-depleted-source-pilot-token-batch-v1", &n06).expect("dispatch").is_some());
        let n07 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "creature.attacks",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-source-attacks-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-source-attacks-trigger-v1"
        });
        let s07 = parse_fixed_typed_effect_source_attacks_trigger_v1_spec(6, &n07).expect("fixed-typed-effect-source-attacks-trigger-v1");
        assert_eq!(s07.handler_id, "fixed-typed-effect-source-attacks-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-source-attacks-trigger-v1", &n07).expect("dispatch").is_some());
        let n08 = json!({
            "ability_id": "ability:ab2",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "loyalty-draw-discard-nonland-reflexive-damage-v1",
            "schema_version": 6,
            "template_id": "loyalty-draw-discard-nonland-reflexive-damage-v1"
        });
        let s08 = parse_loyalty_draw_discard_nonland_reflexive_damage_v1_spec(6, &n08).expect("loyalty-draw-discard-nonland-reflexive-damage-v1");
        assert_eq!(s08.handler_id, "loyalty-draw-discard-nonland-reflexive-damage-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "loyalty-draw-discard-nonland-reflexive-damage-v1", &n08).expect("dispatch").is_some());
        let n09 = json!({
            "ability_id": "static:front:n1",
            "active_zone": "battlefield",
            "event": "combat.declaration",
            "face_id": "front",
            "handler_id": "intrinsic-defending-player-shared-subtype-block-unless-v1",
            "schema_version": 6,
            "template_id": "intrinsic-defending-player-shared-subtype-block-unless-v1"
        });
        let s09 = parse_intrinsic_defending_player_shared_subtype_block_spec(6, &n09).expect("intrinsic-defending-player-shared-subtype-block-unless-v1");
        assert_eq!(s09.handler_id, "intrinsic-defending-player-shared-subtype-block-unless-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "intrinsic-defending-player-shared-subtype-block-unless-v1", &n09).expect("dispatch").is_some());
        let n10 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "revealed-permanent-counter-hand-v1",
            "schema_version": 6,
            "template_id": "revealed-permanent-counter-hand-v1"
        });
        let s10 = parse_revealed_permanent_counter_hand_v1_spec(6, &n10).expect("revealed-permanent-counter-hand-v1");
        assert_eq!(s10.handler_id, "revealed-permanent-counter-hand-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "revealed-permanent-counter-hand-v1", &n10).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_11_to_15_and_dispatch() {
        let n11 = json!({
            "ability_id": "ability:ab1",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "fixed-source-characteristics-until-end-of-turn-v1",
            "schema_version": 6,
            "template_id": "fixed-source-characteristics-until-end-of-turn-v1"
        });
        let s11 = parse_fixed_source_characteristics_until_end_of_turn_v_spec(6, &n11).expect("fixed-source-characteristics-until-end-of-turn-v1");
        assert_eq!(s11.handler_id, "fixed-source-characteristics-until-end-of-turn-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-source-characteristics-until-end-of-turn-v1", &n11).expect("dispatch").is_some());
        let n12 = json!({
            "ability_id": "static:front:n3",
            "active_zone": "battlefield",
            "event": "characteristics.evaluate",
            "face_id": "front",
            "handler_id": "enduring-story-dwarf-trigger-multiplier-v1",
            "schema_version": 6,
            "template_id": "enduring-story-dwarf-trigger-multiplier-v1"
        });
        let s12 = parse_enduring_story_dwarf_trigger_multiplier_v1_spec(6, &n12).expect("enduring-story-dwarf-trigger-multiplier-v1");
        assert_eq!(s12.handler_id, "enduring-story-dwarf-trigger-multiplier-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "enduring-story-dwarf-trigger-multiplier-v1", &n12).expect("dispatch").is_some());
        let n13 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "creature.dies",
            "face_id": "front",
            "handler_id": "optional-committed-death-stat-copy-v1",
            "schema_version": 6,
            "template_id": "optional-committed-death-stat-copy-v1"
        });
        let s13 = parse_optional_committed_death_stat_copy_v1_spec(6, &n13).expect("optional-committed-death-stat-copy-v1");
        assert_eq!(s13.handler_id, "optional-committed-death-stat-copy-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "optional-committed-death-stat-copy-v1", &n13).expect("dispatch").is_some());
        let n14 = json!({
            "ability_id": "static:front:n1",
            "active_zone": "playable",
            "event": "cast.restriction",
            "face_id": "front",
            "handler_id": "fixed-self-cast-after-three-own-turns-v7",
            "schema_version": 6,
            "template_id": "fixed-self-cast-after-three-own-turns-v7"
        });
        let s14 = parse_fixed_self_cast_after_three_own_turns_v7_spec(6, &n14).expect("fixed-self-cast-after-three-own-turns-v7");
        assert_eq!(s14.handler_id, "fixed-self-cast-after-three-own-turns-v7");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-self-cast-after-three-own-turns-v7", &n14).expect("dispatch").is_some());
        let n15 = json!({
            "ability_id": "static:front:n3",
            "active_zone": "battlefield",
            "event": "characteristics.evaluate",
            "face_id": "front",
            "handler_id": "continuous-attached-fixed-characteristics-v1",
            "schema_version": 6,
            "template_id": "continuous-attached-fixed-characteristics-v1"
        });
        let s15 = parse_continuous_attached_fixed_characteristics_v1_spec(6, &n15).expect("continuous-attached-fixed-characteristics-v1");
        assert_eq!(s15.handler_id, "continuous-attached-fixed-characteristics-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "continuous-attached-fixed-characteristics-v1", &n15).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_16_to_20_and_dispatch() {
        let n16 = json!({
            "ability_id": "ability:ab1",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "entered-this-turn-counters-draw-v1",
            "schema_version": 6,
            "template_id": "entered-this-turn-counters-draw-v1"
        });
        let s16 = parse_entered_this_turn_counters_draw_v1_spec(6, &n16).expect("entered-this-turn-counters-draw-v1");
        assert_eq!(s16.handler_id, "entered-this-turn-counters-draw-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "entered-this-turn-counters-draw-v1", &n16).expect("dispatch").is_some());
        let n17 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "composed-spell-effect-sequence-v1",
            "schema_version": 6,
            "template_id": "composed-spell-effect-sequence-v1"
        });
        let s17 = parse_composed_spell_effect_sequence_v1_17_spec(6, &n17).expect("composed-spell-effect-sequence-v1");
        assert_eq!(s17.handler_id, "composed-spell-effect-sequence-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "composed-spell-effect-sequence-v1#17", &n17).expect("dispatch").is_some());
        let n18 = json!({
            "ability_id": "static:front:n1",
            "active_zone": "all",
            "event": "cast.cost.modify",
            "face_id": "front",
            "handler_id": "self-spell-cost-public-reduction-v1",
            "schema_version": 6,
            "template_id": "self-spell-cost-public-reduction-v1"
        });
        let s18 = parse_self_spell_cost_public_reduction_v1_spec(6, &n18).expect("self-spell-cost-public-reduction-v1");
        assert_eq!(s18.handler_id, "self-spell-cost-public-reduction-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "self-spell-cost-public-reduction-v1", &n18).expect("dispatch").is_some());
        let n19 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "hand-pick-discard-nightsnare-v1",
            "schema_version": 6,
            "template_id": "hand-pick-discard-nightsnare-v1"
        });
        let s19 = parse_hand_pick_discard_nightsnare_v1_spec(6, &n19).expect("hand-pick-discard-nightsnare-v1");
        assert_eq!(s19.handler_id, "hand-pick-discard-nightsnare-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "hand-pick-discard-nightsnare-v1", &n19).expect("dispatch").is_some());
        let n20 = json!({
            "ability_id": "ability:ab2",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "activated-mana-restricted-fixed-output-v1",
            "schema_version": 6,
            "template_id": "activated-mana-restricted-fixed-output-v1"
        });
        let s20 = parse_activated_mana_restricted_fixed_output_v1_spec(6, &n20).expect("activated-mana-restricted-fixed-output-v1");
        assert_eq!(s20.handler_id, "activated-mana-restricted-fixed-output-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "activated-mana-restricted-fixed-output-v1", &n20).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_21_to_25_and_dispatch() {
        let n21 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "temporary-target-player-draw-redirect-v1",
            "schema_version": 6,
            "template_id": "temporary-target-player-draw-redirect-v1"
        });
        let s21 = parse_temporary_target_player_draw_redirect_v1_spec(6, &n21).expect("temporary-target-player-draw-redirect-v1");
        assert_eq!(s21.handler_id, "temporary-target-player-draw-redirect-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "temporary-target-player-draw-redirect-v1", &n21).expect("dispatch").is_some());
        let n22 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "scry-revealed-creature-results-v1",
            "schema_version": 6,
            "template_id": "scry-revealed-creature-results-v1"
        });
        let s22 = parse_scry_revealed_creature_results_v1_spec(6, &n22).expect("scry-revealed-creature-results-v1");
        assert_eq!(s22.handler_id, "scry-revealed-creature-results-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "scry-revealed-creature-results-v1", &n22).expect("dispatch").is_some());
        let n23 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "saga.chapter.1",
            "face_id": "front",
            "handler_id": "ordinary-saga-chapter-1-v1",
            "schema_version": 6,
            "template_id": "ordinary-saga-chapter-1-v1"
        });
        let s23 = parse_ordinary_saga_chapter_1_v1_spec(6, &n23).expect("ordinary-saga-chapter-1-v1");
        assert_eq!(s23.handler_id, "ordinary-saga-chapter-1-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "ordinary-saga-chapter-1-v1", &n23).expect("dispatch").is_some());
        let n24 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "spell.countered_by_effect",
            "face_id": "front",
            "handler_id": "fixed-controlled-spell-counter-loot-v1",
            "schema_version": 6,
            "template_id": "fixed-controlled-spell-counter-loot-v1"
        });
        let s24 = parse_fixed_controlled_spell_counter_loot_v1_spec(6, &n24).expect("fixed-controlled-spell-counter-loot-v1");
        assert_eq!(s24.handler_id, "fixed-controlled-spell-counter-loot-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-controlled-spell-counter-loot-v1", &n24).expect("dispatch").is_some());
        let n25 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "fixed-effect-clause-sequence-v1",
            "schema_version": 6,
            "template_id": "fixed-effect-clause-sequence-v1"
        });
        let s25 = parse_fixed_effect_clause_sequence_v1_spec(6, &n25).expect("fixed-effect-clause-sequence-v1");
        assert_eq!(s25.handler_id, "fixed-effect-clause-sequence-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-effect-clause-sequence-v1", &n25).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_26_to_30_and_dispatch() {
        let n26 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "permanent.enter.self",
            "face_id": "front",
            "handler_id": "etb-return-noncreature-nonland-mv-le-mana-spent-v1",
            "schema_version": 6,
            "template_id": "etb-return-noncreature-nonland-mv-le-mana-spent-v1"
        });
        let s26 = parse_etb_return_noncreature_nonland_mv_le_mana_spent_spec(6, &n26).expect("etb-return-noncreature-nonland-mv-le-mana-spent-v1");
        assert_eq!(s26.handler_id, "etb-return-noncreature-nonland-mv-le-mana-spent-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "etb-return-noncreature-nonland-mv-le-mana-spent-v1", &n26).expect("dispatch").is_some());
        let n27 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "permanent.enter.self",
            "face_id": "front",
            "handler_id": "linked-nonland-hand-imprint-v1",
            "schema_version": 6,
            "template_id": "linked-nonland-hand-imprint-v1"
        });
        let s27 = parse_linked_nonland_hand_imprint_v1_spec(6, &n27).expect("linked-nonland-hand-imprint-v1");
        assert_eq!(s27.handler_id, "linked-nonland-hand-imprint-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "linked-nonland-hand-imprint-v1", &n27).expect("dispatch").is_some());
        let n28 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "permanent.enter.self",
            "face_id": "front",
            "handler_id": "live-opponent-attack-requirements-v1-next-turn",
            "schema_version": 6,
            "template_id": "live-opponent-attack-requirements-v1-next-turn"
        });
        let s28 = parse_live_opponent_attack_requirements_v1_next_turn_spec(6, &n28).expect("live-opponent-attack-requirements-v1-next-turn");
        assert_eq!(s28.handler_id, "live-opponent-attack-requirements-v1-next-turn");
        assert!(dispatch_w8_bulk_sing_23(6, "live-opponent-attack-requirements-v1-next-turn", &n28).expect("dispatch").is_some());
        let n29 = json!({
            "ability_id": "trigger:front:n3",
            "active_zone": "battlefield",
            "event": "saga.chapter.2",
            "face_id": "front",
            "handler_id": "p2-b1-w04-vault-12-chapter-2-v1",
            "schema_version": 6,
            "template_id": "p2-b1-w04-vault-12-chapter-2-v1"
        });
        let s29 = parse_p2_b1_w04_vault_12_chapter_2_v1_spec(6, &n29).expect("p2-b1-w04-vault-12-chapter-2-v1");
        assert_eq!(s29.handler_id, "p2-b1-w04-vault-12-chapter-2-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "p2-b1-w04-vault-12-chapter-2-v1", &n29).expect("dispatch").is_some());
        let n30 = json!({
            "ability_id": "ability:ab2",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "source-power-self-counters-v1",
            "schema_version": 6,
            "template_id": "source-power-self-counters-v1"
        });
        let s30 = parse_source_power_self_counters_v1_spec(6, &n30).expect("source-power-self-counters-v1");
        assert_eq!(s30.handler_id, "source-power-self-counters-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "source-power-self-counters-v1", &n30).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_31_to_35_and_dispatch() {
        let n31 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "permanent.enter.self",
            "face_id": "front",
            "handler_id": "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1",
            "schema_version": 6,
            "template_id": "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1"
        });
        let s31 = parse_place_fixed_counter_set_685f9bcd4e53f520_untarge_spec(6, &n31).expect("place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1");
        assert_eq!(s31.handler_id, "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "place-fixed-counter-set-685f9bcd4e53f520-untargeted-v1", &n31).expect("dispatch").is_some());
        let n32 = json!({
            "ability_id": "trigger:front:n1",
            "active_zone": "battlefield",
            "event": "damage.dealt.self",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1"
        });
        let s32 = parse_fixed_typed_effect_source_combat_damage_player_t_spec(6, &n32).expect("fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert_eq!(s32.handler_id, "fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-source-combat-damage-player-trigger-v1#32", &n32).expect("dispatch").is_some());
        let n33 = json!({
            "ability_id": "trigger:front:n3",
            "active_zone": "battlefield",
            "event": "step.begin",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-step-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-step-trigger-v1"
        });
        let s33 = parse_fixed_typed_effect_step_trigger_v1_spec(6, &n33).expect("fixed-typed-effect-step-trigger-v1");
        assert_eq!(s33.handler_id, "fixed-typed-effect-step-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-step-trigger-v1#33", &n33).expect("dispatch").is_some());
        let n34 = json!({
            "ability_id": "ability:ab3",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "fixed-next-spell-payment-grant-v1",
            "schema_version": 6,
            "template_id": "fixed-next-spell-payment-grant-v1"
        });
        let s34 = parse_fixed_next_spell_payment_grant_v1_spec(6, &n34).expect("fixed-next-spell-payment-grant-v1");
        assert_eq!(s34.handler_id, "fixed-next-spell-payment-grant-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-next-spell-payment-grant-v1", &n34).expect("dispatch").is_some());
        let n35 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "permanent.turned_face_up",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-public-face-up-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-public-face-up-trigger-v1"
        });
        let s35 = parse_fixed_typed_effect_public_face_up_trigger_v1_spec(6, &n35).expect("fixed-typed-effect-public-face-up-trigger-v1");
        assert_eq!(s35.handler_id, "fixed-typed-effect-public-face-up-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-public-face-up-trigger-v1", &n35).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_36_to_40_and_dispatch() {
        let n36 = json!({
            "ability_id": "ability:ab2",
            "active_zone": "battlefield",
            "event": "activate",
            "face_id": "front",
            "handler_id": "equipment-unattach-tap-and-protect-v1",
            "schema_version": 6,
            "template_id": "equipment-unattach-tap-and-protect-v1"
        });
        let s36 = parse_equipment_unattach_tap_and_protect_v1_spec(6, &n36).expect("equipment-unattach-tap-and-protect-v1");
        assert_eq!(s36.handler_id, "equipment-unattach-tap-and-protect-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "equipment-unattach-tap-and-protect-v1", &n36).expect("dispatch").is_some());
        let n37 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "damage.dealt",
            "face_id": "front",
            "handler_id": "controlled-deathtouch-combat-poison-v1",
            "schema_version": 6,
            "template_id": "controlled-deathtouch-combat-poison-v1"
        });
        let s37 = parse_controlled_deathtouch_combat_poison_v1_spec(6, &n37).expect("controlled-deathtouch-combat-poison-v1");
        assert_eq!(s37.handler_id, "controlled-deathtouch-combat-poison-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "controlled-deathtouch-combat-poison-v1", &n37).expect("dispatch").is_some());
        let n38 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "linked-graveyard-aura-spell-v1",
            "schema_version": 6,
            "template_id": "linked-graveyard-aura-spell-v1"
        });
        let s38 = parse_linked_graveyard_aura_spell_v1_spec(6, &n38).expect("linked-graveyard-aura-spell-v1");
        assert_eq!(s38.handler_id, "linked-graveyard-aura-spell-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "linked-graveyard-aura-spell-v1", &n38).expect("dispatch").is_some());
        let n39 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "step.begin",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-step-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-step-trigger-v1"
        });
        let s39 = parse_fixed_typed_effect_step_trigger_v1_39_spec(6, &n39).expect("fixed-typed-effect-step-trigger-v1");
        assert_eq!(s39.handler_id, "fixed-typed-effect-step-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-step-trigger-v1#39", &n39).expect("dispatch").is_some());
        let n40 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "creature.becomes_blocked",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-public-block-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-public-block-trigger-v1"
        });
        let s40 = parse_fixed_typed_effect_public_block_trigger_v1_spec(6, &n40).expect("fixed-typed-effect-public-block-trigger-v1");
        assert_eq!(s40.handler_id, "fixed-typed-effect-public-block-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-public-block-trigger-v1", &n40).expect("dispatch").is_some());
    }

    #[test]
    fn parses_group_41_to_45_and_dispatch() {
        let n41 = json!({
            "ability_id": "static:front:n2",
            "active_zone": "battlefield",
            "event": "combat.declaration",
            "face_id": "front",
            "handler_id": "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1",
            "schema_version": 6,
            "template_id": "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1"
        });
        let s41 = parse_intrinsic_controlled_creature_died_this_turn_att_spec(6, &n41).expect("intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1");
        assert_eq!(s41.handler_id, "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "intrinsic-controlled-creature-died-this-turn-attack-block-unless-v1", &n41).expect("dispatch").is_some());
        let n42 = json!({
            "ability_id": "trigger:front:n2",
            "active_zone": "battlefield",
            "event": "damage.dealt.self",
            "face_id": "front",
            "handler_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1",
            "schema_version": 6,
            "template_id": "fixed-typed-effect-source-combat-damage-player-trigger-v1"
        });
        let s42 = parse_fixed_typed_effect_source_combat_damage_player_t_42_spec(6, &n42).expect("fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert_eq!(s42.handler_id, "fixed-typed-effect-source-combat-damage-player-trigger-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "fixed-typed-effect-source-combat-damage-player-trigger-v1#42", &n42).expect("dispatch").is_some());
        let n43 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "sudden-reclamation-mill-regrow-v1",
            "schema_version": 6,
            "template_id": "sudden-reclamation-mill-regrow-v1"
        });
        let s43 = parse_sudden_reclamation_mill_regrow_v1_spec(6, &n43).expect("sudden-reclamation-mill-regrow-v1");
        assert_eq!(s43.handler_id, "sudden-reclamation-mill-regrow-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "sudden-reclamation-mill-regrow-v1", &n43).expect("dispatch").is_some());
        let n44 = json!({
            "ability_id": "static:front:n1",
            "active_zone": "battlefield",
            "event": "characteristics.evaluate",
            "face_id": "front",
            "handler_id": "crew-and-saddle-toughness-contribution-v1",
            "schema_version": 6,
            "template_id": "crew-and-saddle-toughness-contribution-v1"
        });
        let s44 = parse_crew_and_saddle_toughness_contribution_v1_spec(6, &n44).expect("crew-and-saddle-toughness-contribution-v1");
        assert_eq!(s44.handler_id, "crew-and-saddle-toughness-contribution-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "crew-and-saddle-toughness-contribution-v1", &n44).expect("dispatch").is_some());
        let n45 = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1",
            "schema_version": 6,
            "template_id": "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1"
        });
        let s45 = parse_destroy_creature_or_planeswalker_then_paid_convo_spec(6, &n45).expect("destroy-creature-or-planeswalker-then-paid-convoke-connive-v1");
        assert_eq!(s45.handler_id, "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1");
        assert!(dispatch_w8_bulk_sing_23(6, "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1", &n45).expect("dispatch").is_some());
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({
            "ability_id": "spell:front",
            "active_zone": "stack",
            "event": "resolve",
            "face_id": "front",
            "handler_id": "composed-spell-effect-sequence-v1",
            "schema_version": 6,
            "template_id": "composed-spell-effect-sequence-v1"
        });
        assert!(parse_composed_spell_effect_sequence_v1_spec(5, &valid).is_err());
        assert!(dispatch_w8_bulk_sing_23(5, "unknown", &valid).is_err());
        assert!(dispatch_w8_bulk_sing_23(6, "unknown", &valid).expect("ok").is_none());
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_composed_spell_effect_sequence_v1_spec(6, &extra).is_err());
        let mut bad_tag = valid.clone();
        bad_tag.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_composed_spell_effect_sequence_v1_spec(6, &bad_tag).is_err());
        assert!(parse_composed_spell_effect_sequence_v1_spec(6, &json!([])).is_err());
    }
}
