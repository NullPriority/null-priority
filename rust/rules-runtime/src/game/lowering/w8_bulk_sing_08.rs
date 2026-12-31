//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile mega-batch submodule covering 45 singleton (1-card)
//! `blocked_native` (non-`p2_`) families whose `oracle_id` starts with hex `e` or `f`,
//! mined from `np_project_v6_wave7_final/results.jsonl` (skipping already-covered
//! cards/opcodes in sibling `w8_*.rs` modules and `w8_reports/*.json`),
//! joined against `corpus_enriched_jsonl` (45/45 cards matched; see
//! `w8_reports/w8t_08_bulk_sing_08.json`).
//!
//! Covered singleton families (45 total blocked_native findings across
//! 45 unique cards):
//!  1. `airbend_one_nonland_then_draw_v1` (`AirbendOneNonlandThenDrawV1Spec`, op=`exile_all`) — Airbending Lesson
//!  2. `announced_graveyard_self_copy_with_flying_v2` (`AnnouncedGraveyardSelfCopyWithFlyingV2Spec`, op=`copy_until_end_of_turn`) — Likeness Looter
//!  3. `blight` (`BlightSpec`, op=`blight`) — Sinister Gnarlbark
//!  4. `combat_departure_return_and_hand_v1` (`CombatDepartureReturnAndHandV1Spec`, op=`put_card_from_hand`) — Cauldron Dance
//!  5. `copy_nonlegendary_creature_spell_v1` (`CopyNonlegendaryCreatureSpellV1Spec`, op=`copy_stack_item`) — Double Major
//!  6. `counter_spell_targets_controller_v1` (`CounterSpellTargetsControllerV1Spec`, op=`counter_stack_target`) — Cerulean Drake
//!  7. `counter_spell_targets_player_v1` (`CounterSpellTargetsPlayerV1Spec`, op=`counter_stack_target`) — Outwit
//!  8. `creature_damage_prevention_life_aftermath_v1` (`CreatureDamagePreventionLifeAftermathV1Spec`, op=`create_damage_prevention_shield`) — Chant of Vitu-Ghazi
//!  9. `damage_prevention_current_recipient_set_v1` (`DamagePreventionCurrentRecipientSetV1Spec`, op=`create_damage_prevention_shield`) — Kitsune Palliator
//! 10. `destroy_target_artifact_v2_fixed_exactly_2_target_set_v1` (`DestroyTargetArtifactV2FixedExactly2TargetSetV1Spec`, op=`destroy_targets`) — Rack and Ruin
//! 11. `destroy_target_creature_v2_fixed_up_to_3_target_set_v1` (`DestroyTargetCreatureV2FixedUpTo3TargetSetV1Spec`, op=`destroy_targets`) — Armaggon, Future Shark
//! 12. `divine_deflection_prevent_and_deal` (`DivineDeflectionPreventAndDealSpec`, op=`divine_deflection_prevent_and_deal`) — Divine Deflection
//! 13. `emblem_original_artifact_delayed_return_v1` (`EmblemOriginalArtifactDelayedReturnV1Spec`, op=`schedule_fixed_object_action`) — Daretti, Scrap Savant
//! 14. `exile_target_creature_dealt_damage_to_actor_v2` (`ExileTargetCreatureDealtDamageToActorV2Spec`, op=`exile_permanent`) — Reciprocate
//! 15. `exile_target_nonland_permanent_v2` (`ExileTargetNonlandPermanentV2Spec`, op=`exile_permanent`) — Ayli, Eternal Pilgrim
//! 16. `fixed_combat_then_main_after_attacked_set_v1` (`FixedCombatThenMainAfterAttackedSetV1Spec`, op=`delayed_trigger`) — Overpowering Attack
//! 17. `fixed_counter_marked_creature_retention_v1` (`FixedCounterMarkedCreatureRetentionV1Spec`, op=`choose_cards_apnap`) — Promise of Loyalty
//! 18. `fixed_owner_zone_move_5f7cbf2366d21902_v1` (`FixedOwnerZoneMove5f7cbf2366d21902V1Spec`, op=`move`) — Roil Spout
//! 19. `fixed_typed_effect_opponent_land_entry_current_advantage_v1` (`FixedTypedEffectOpponentLandEntryCurrentAdvantageV1Spec`, op=`put_card_from_hand`) — Archaeomancer's Map
//! 20. `fixed_typed_effect_source_or_enchanted_attack_loss_v1` (`FixedTypedEffectSourceOrEnchantedAttackLossV1Spec`, op=`lose_life`) — Spiteful Returned
//! 21. `gift_card_counter_target_replacement_v1` (`GiftCardCounterTargetReplacementV1Spec`, op=`counter_stack_target`) — Long River's Pull
//! 22. `half_player_life_drain_v1` (`HalfPlayerLifeDrainV1Spec`, op=`lose_life`) — Shard of the Nightbringer
//! 23. `linked_creature_and_remainder_return_v17` (`LinkedCreatureAndRemainderReturnV17Spec`, op=`choose_objects`) — Northampton Farm
//! 24. `loyalty_announced_colored_exile_v1` (`LoyaltyAnnouncedColoredExileV1Spec`, op=`move_public_zone_set`) — Ugin, the Spirit Dragon
//! 25. `move_fixed_public_set_30361acb71a9d1bf_v1` (`MoveFixedPublicSet30361acb71a9d1bfV1Spec`, op=`move_public_zone_set`) — Echoing Truth
//! 26. `move_fixed_public_set_46aa50d666428758_v1` (`MoveFixedPublicSet46aa50d666428758V1Spec`, op=`move_public_zone_set`) — Liliana, Death Wielder
//! 27. `move_fixed_public_set_8fd4d8ddad445344_v1` (`MoveFixedPublicSet8fd4d8ddad445344V1Spec`, op=`move_public_zone_set`) — Twilight Shepherd
//! 28. `next_turn_protected_attack_payment_v1` (`NextTurnProtectedAttackPaymentV1Spec`, op=`temporary_protected_attack_payment`) — Forbidding Spirit
//! 29. `optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2` (`OptionalColoredHandExileCreditV1AnnouncedManaValueTargetV1ExileTargetArtifactOrCreatureOrEnchantmentManaValue0OrLessV2Spec`, op=`exile_permanent`) — March of Otherworldly Light
//! 30. `optional_discard_hand_draw_equal` (`OptionalDiscardHandDrawEqualSpec`, op=`optional_discard_hand_draw_equal`) — U.S.S. Enterprise-C, Time-Tossed
//! 31. `other_controlled_death_owner_hand_next_end_step_v1` (`OtherControlledDeathOwnerHandNextEndStepV1Spec`, op=`schedule_fixed_object_action`) — Liesa, Forgotten Archangel
//! 32. `player_capped_reveal_until_lands_v3` (`PlayerCappedRevealUntilLandsV3Spec`, op=`reveal_until_library_selection`) — Open the Way
//! 33. `put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2` (`PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2Spec`, op=`put_card_from_hand`) — Arms Race
//! 34. `put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1` (`PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1Spec`, op=`put_card_from_hand`) — Didgeridoo
//! 35. `return_target_nonland_permanent_v2_mana_x_target_set_v1` (`ReturnTargetNonlandPermanentV2ManaXTargetSetV1Spec`, op=`return_permanent_targets_to_owner_hand`) — Distorting Wake
//! 36. `same_turn_life_gain_opponent_loss_v1` (`SameTurnLifeGainOpponentLossV1Spec`, op=`delayed_trigger`) — Vizkopa Guildmage
//! 37. `self_cast_counter_kinds_copy_v1` (`SelfCastCounterKindsCopyV1Spec`, op=`choose_objects`) — Storm of Forms
//! 38. `suspect_source_v1` (`SuspectSourceV1Spec`, op=`suspect_permanent`) — Barbed Servitor
//! 39. `tap_target_next_controller_untap_v1_fixed_awaken_result_v1` (`TapTargetNextControllerUntapV1FixedAwakenResultV1Spec`, op=`prohibit_next_untap`) — Rush of Ice
//! 40. `targeted_first_paid_graveyard_cast_v1` (`TargetedFirstPaidGraveyardCastV1Spec`, op=`cast_targeted_graveyard_spell`) — Conduit of Worlds
//! 41. `targeted_fixed_discard_resolving_copy_v1` (`TargetedFixedDiscardResolvingCopyV1Spec`, op=`choose_cards_apnap`) — Chain of Smog
//! 42. `temporary_additional_land_play_v1` (`TemporaryAdditionalLandPlayV1Spec`, op=`grant_cast_permission`) — Summer Bloom
//! 43. `terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1` (`TerminalSpellSelfExileV1AirbendExceptOptionalCreatureNextTurnCastRuleV1Spec`, op=`exile_all`) — Avatar's Wrath
//! 44. `variable_kicker_entry_counters` (`VariableKickerEntryCountersSpec`, op=`variable_kicker_entry_counters`) — Emblazoned Golem
//! 45. `verse_counter_sac_look_hand_discard_up_to_v1` (`VerseCounterSacLookHandDiscardUpToV1Spec`, op=`verse_counter_sacrifice_resolve`) — Discordant Dirge
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder panics, zero card-name dispatch, zero dropped clauses,
//! strict `#[serde(deny_unknown_fields)]` on every typed spec (including nested),
//! exact-key checks via local 2-arg `has_exact_keys`, and explicit
//! `schema_version >= 6` gating on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_08;` alongside sibling `w8_*` modules.
//! 2. In `instructions.rs` opcode dispatch when `ctx.schema_version >= 6`,
//!    route each family above to its corresponding
//!    `super::w8_bulk_sing_08::parse_<family>_spec(ctx.schema_version, node)`.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_08_SCHEMA_VERSION: u16 = 6;

const K01_AIRBENDONENONLANDTHENDRAWV1SPEC_KEYS: &[&str] = &["airbend_selected_permanents", "cards", "op"];
const K02_ANNOUNCEDGRAVEYARDSELFCOPYWITHFLYINGV2SPEC_KEYS: &[&str] = &["announced_graveyard_copy_version", "op", "source", "target"];
const K03_BLIGHTSPEC_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K04_COMBATDEPARTURERETURNANDHANDV1SPEC_KEYS: &[&str] = &["followup", "op", "player", "query", "schema_version", "tapped"];
const K04_COMBATDEPARTURERETURNANDHANDV1SPECFOLLOWUP_KEYS: &[&str] = &["departure", "end_step", "haste_duration", "power_boost"];
const K04_COMBATDEPARTURERETURNANDHANDV1SPECQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K05_COPYNONLEGENDARYCREATURESPELLV1SPEC_KEYS: &[&str] = &["op", "permanent_spell_copy", "retain_targets_only", "stack"];
const K05_COPYNONLEGENDARYCREATURESPELLV1SPECPERMANENTSPELLCOPY_KEYS: &[&str] = &["kind", "schema_version"];
const K06_COUNTERSPELLTARGETSCONTROLLERV1SPEC_KEYS: &[&str] = &["op", "stack"];
const K07_COUNTERSPELLTARGETSPLAYERV1SPEC_KEYS: &[&str] = &["op", "stack"];
const K08_CREATUREDAMAGEPREVENTIONLIFEAFTERMATHV1SPEC_KEYS: &[&str] = &["aftermath", "damage_kind", "duration", "mode", "op", "scope", "source", "subject"];
const K08_CREATUREDAMAGEPREVENTIONLIFEAFTERMATHV1SPECAFTERMATHITEM_KEYS: &[&str] = &["fixed_amount", "kind", "per_prevented", "player"];
const K08_CREATUREDAMAGEPREVENTIONLIFEAFTERMATHV1SPECSCOPE_KEYS: &[&str] = &["excluded_source_ref", "excluded_target_ref", "source_characteristics_all", "source_characteristics_any", "source_characteristics_none", "source_colors_any", "source_colors_none", "source_controller_relation", "source_ref", "target_characteristics_all", "target_characteristics_any", "target_characteristics_none", "target_controller_relation", "target_kinds", "target_ref"];
const K09_DAMAGEPREVENTIONCURRENTRECIPIENTSETV1SPEC_KEYS: &[&str] = &["amount", "duration", "mode", "op", "selector", "source", "subject"];
const K09_DAMAGEPREVENTIONCURRENTRECIPIENTSETV1SPECSELECTOR_KEYS: &[&str] = &["kind", "schema_version"];
const K10_DESTROYTARGETARTIFACTV2FIXEDEXACTLY2TARGETSETV1SPEC_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K11_DESTROYTARGETCREATUREV2FIXEDUPTO3TARGETSETV1SPEC_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K12_DIVINEDEFLECTIONPREVENTANDDEALSPEC_KEYS: &[&str] = &["op", "player", "version"];
const K13_EMBLEMORIGINALARTIFACTDELAYEDRETURNV1SPEC_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K14_EXILETARGETCREATUREDEALTDAMAGETOACTORV2SPEC_KEYS: &[&str] = &["card", "op"];
const K15_EXILETARGETNONLANDPERMANENTV2SPEC_KEYS: &[&str] = &["card", "op"];
const K16_FIXEDCOMBATTHENMAINAFTERATTACKEDSETV1SPEC_KEYS: &[&str] = &["fixed_combats_after_main", "op"];
const K17_FIXEDCOUNTERMARKEDCREATURERETENTIONV1SPEC_KEYS: &[&str] = &["actor", "count", "keep_creature_with_counter", "op", "players", "predicate", "prompt", "then", "zone"];
const K17_FIXEDCOUNTERMARKEDCREATURERETENTIONV1SPECPREDICATE_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K18_FIXEDOWNERZONEMOVE5F7CBF2366D21902V1SPEC_KEYS: &[&str] = &["card", "destination", "op", "position"];
const K19_FIXEDTYPEDEFFECTOPPONENTLANDENTRYCURRENTADVANTAGEV1SPEC_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const K19_FIXEDTYPEDEFFECTOPPONENTLANDENTRYCURRENTADVANTAGEV1SPECQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K20_FIXEDTYPEDEFFECTSOURCEORENCHANTEDATTACKLOSSV1SPEC_KEYS: &[&str] = &["amount", "op", "player"];
const K21_GIFTCARDCOUNTERTARGETREPLACEMENTV1SPEC_KEYS: &[&str] = &["op", "stack"];
const K22_HALFPLAYERLIFEDRAINV1SPEC_KEYS: &[&str] = &["amount", "half_life_drain", "op", "player"];
const K22_HALFPLAYERLIFEDRAINV1SPECAMOUNT_KEYS: &[&str] = &["divisor", "kind", "rounding", "schema_version"];
const K22_HALFPLAYERLIFEDRAINV1SPECHALFLIFEDRAIN_KEYS: &[&str] = &["schema_version"];
const K23_LINKEDCREATUREANDREMAINDERRETURNV17SPEC_KEYS: &[&str] = &["binding_id", "linked_creature_settlement", "op", "schema_version"];
const K24_LOYALTYANNOUNCEDCOLOREDEXILEV1SPEC_KEYS: &[&str] = &["op", "set", "source"];
const K24_LOYALTYANNOUNCEDCOLOREDEXILEV1SPECSET_KEYS: &[&str] = &["announced_mana_value_max", "destination", "exclude_source", "origin", "query", "relation_axis", "schema_version", "seat_relation", "target_seat"];
const K24_LOYALTYANNOUNCEDCOLOREDEXILEV1SPECSETANNOUNCEDMANAVALUEMAX_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const K24_LOYALTYANNOUNCEDCOLOREDEXILEV1SPECSETQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K25_MOVEFIXEDPUBLICSET30361ACB71A9D1BFV1SPEC_KEYS: &[&str] = &["op", "set", "source"];
const K25_MOVEFIXEDPUBLICSET30361ACB71A9D1BFV1SPECSET_KEYS: &[&str] = &["destination", "exclude_source", "origin", "query", "relation_axis", "same_name_target", "schema_version", "seat_relation", "target_seat"];
const K25_MOVEFIXEDPUBLICSET30361ACB71A9D1BFV1SPECSETQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K26_MOVEFIXEDPUBLICSET46AA50D666428758V1SPEC_KEYS: &[&str] = &["op", "set", "source"];
const K26_MOVEFIXEDPUBLICSET46AA50D666428758V1SPECSET_KEYS: &[&str] = &["battlefield_controller", "battlefield_tapped", "destination", "exclude_source", "origin", "query", "relation_axis", "schema_version", "seat_relation", "target_seat"];
const K26_MOVEFIXEDPUBLICSET46AA50D666428758V1SPECSETQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K27_MOVEFIXEDPUBLICSET8FD4D8DDAD445344V1SPEC_KEYS: &[&str] = &["op", "set", "source"];
const K27_MOVEFIXEDPUBLICSET8FD4D8DDAD445344V1SPECSET_KEYS: &[&str] = &["battlefield_controller", "battlefield_tapped", "destination", "exclude_source", "origin", "query", "relation_axis", "schema_version", "seat_relation", "target_seat"];
const K27_MOVEFIXEDPUBLICSET8FD4D8DDAD445344V1SPECSETQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K28_NEXTTURNPROTECTEDATTACKPAYMENTV1SPEC_KEYS: &[&str] = &["cost", "op", "schema_version"];
const K28_NEXTTURNPROTECTEDATTACKPAYMENTV1SPECCOST_KEYS: &[&str] = &["declarations", "includes_planeswalkers", "mana", "printed_cost", "scope", "source_condition", "template_id"];
const K28_NEXTTURNPROTECTEDATTACKPAYMENTV1SPECCOSTMANA_KEYS: &[&str] = &["GENERIC"];
const K29_OPTIONALCOLOREDHANDEXILECREDITV1ANNOUNCEDMANAVALUETARGETV1EXILETARGETARTIFACTORCREATUREORENCHANTMENTMANAVALUE0ORLESSV2SPEC_KEYS: &[&str] = &["card", "op"];
const K30_OPTIONALDISCARDHANDDRAWEQUALSPEC_KEYS: &[&str] = &["op", "player"];
const K31_OTHERCONTROLLEDDEATHOWNERHANDNEXTENDSTEPV1SPEC_KEYS: &[&str] = &["action", "object", "op", "schema_version", "timing"];
const K32_PLAYERCAPPEDREVEALUNTILLANDSV3SPEC_KEYS: &[&str] = &["entry_tapped", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];
const K33_PUTPRIVATEHANDCARDONTOBATTLEFIELD0B71A5C456006ED1ZONEOBJECTSACRIFICEV2SPEC_KEYS: &[&str] = &["followup", "op", "player", "query", "schema_version", "tapped"];
const K33_PUTPRIVATEHANDCARDONTOBATTLEFIELD0B71A5C456006ED1ZONEOBJECTSACRIFICEV2SPECFOLLOWUP_KEYS: &[&str] = &["departure", "end_step", "haste_duration", "power_boost"];
const K33_PUTPRIVATEHANDCARDONTOBATTLEFIELD0B71A5C456006ED1ZONEOBJECTSACRIFICEV2SPECQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K34_PUTPRIVATEHANDCARDONTOBATTLEFIELDAFDC280FB8F0E545V1SPEC_KEYS: &[&str] = &["op", "player", "query", "tapped"];
const K34_PUTPRIVATEHANDCARDONTOBATTLEFIELDAFDC280FB8F0E545V1SPECQUERY_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K35_RETURNTARGETNONLANDPERMANENTV2MANAXTARGETSETV1SPEC_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op"];
const K35_RETURNTARGETNONLANDPERMANENTV2MANAXTARGETSETV1SPECMAXIMUMTARGETS_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const K36_SAMETURNLIFEGAINOPPONENTLOSSV1SPEC_KEYS: &[&str] = &["controller", "op", "same_turn_life_gain_opponent_loss"];
const K37_SELFCASTCOUNTERKINDSCOPYV1SPEC_KEYS: &[&str] = &["copy_source", "counter_kinds_cast_copy", "op", "player", "stack"];
const K37_SELFCASTCOUNTERKINDSCOPYV1SPECCOUNTERKINDSCASTCOPY_KEYS: &[&str] = &["schema_version"];
const K38_SUSPECTSOURCEV1SPEC_KEYS: &[&str] = &["card", "op"];
const K39_TAPTARGETNEXTCONTROLLERUNTAPV1FIXEDAWAKENRESULTV1SPEC_KEYS: &[&str] = &["card", "op"];
const K40_TARGETEDFIRSTPAIDGRAVEYARDCASTV1SPEC_KEYS: &[&str] = &["card", "exile_on_graveyard", "first_paid_cast_version", "op", "owner_relation", "player"];
const K41_TARGETEDFIXEDDISCARDRESOLVINGCOPYV1SPEC_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const K41_TARGETEDFIXEDDISCARDRESOLVINGCOPYV1SPECPREDICATE_KEYS: &[&str] = &["colors_all", "colors_any", "controller", "exclude_ref", "excluded_types", "include_phased_out", "keywords_all", "known_to_actor", "owner", "subtypes_all", "supertypes_all", "tapped", "token", "types_all", "types_any", "zones"];
const K42_TEMPORARYADDITIONALLANDPLAYV1SPEC_KEYS: &[&str] = &["additional_land_plays", "op", "player", "schema_version"];
const K43_TERMINALSPELLSELFEXILEV1AIRBENDEXCEPTOPTIONALCREATURENEXTTURNCASTRULEV1SPEC_KEYS: &[&str] = &["airbend_other_creatures", "op"];
const K44_VARIABLEKICKERENTRYCOUNTERSSPEC_KEYS: &[&str] = &["op", "variable_kicker_effect", "variable_kicker_effects_version"];
const K44_VARIABLEKICKERENTRYCOUNTERSSPECVARIABLEKICKEREFFECT_KEYS: &[&str] = &["counter_name", "kind"];
const K45_VERSECOUNTERSACLOOKHANDDISCARDUPTOV1SPEC_KEYS: &[&str] = &["op", "verse_counter_sacrifice_spec", "verse_counter_sacrifice_version"];
const K45_VERSECOUNTERSACLOOKHANDDISCARDUPTOV1SPECVERSECOUNTERSACRIFICESPEC_KEYS: &[&str] = &["counter_kind", "mana_cost", "mode", "requires_sacrifice"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AirbendOneNonlandThenDrawV1Spec {
    pub airbend_selected_permanents: i64,
    pub cards: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedGraveyardSelfCopyWithFlyingV2Spec {
    pub announced_graveyard_copy_version: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BlightSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDepartureReturnAndHandV1SpecFollowup {
    pub departure: String,
    pub end_step: String,
    pub haste_duration: String,
    pub power_boost: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDepartureReturnAndHandV1SpecQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDepartureReturnAndHandV1Spec {
    pub followup: CombatDepartureReturnAndHandV1SpecFollowup,
    pub op: String,
    pub player: String,
    pub query: CombatDepartureReturnAndHandV1SpecQuery,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyNonlegendaryCreatureSpellV1SpecPermanentSpellCopy {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyNonlegendaryCreatureSpellV1Spec {
    pub op: String,
    pub permanent_spell_copy: CopyNonlegendaryCreatureSpellV1SpecPermanentSpellCopy,
    pub retain_targets_only: bool,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterSpellTargetsControllerV1Spec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterSpellTargetsPlayerV1Spec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureDamagePreventionLifeAftermathV1SpecAftermathItem {
    pub fixed_amount: i64,
    pub kind: String,
    pub per_prevented: i64,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureDamagePreventionLifeAftermathV1SpecScope {
    pub excluded_source_ref: Option<Value>,
    pub excluded_target_ref: Option<Value>,
    pub source_characteristics_all: Vec<String>,
    pub source_characteristics_any: Vec<Value>,
    pub source_characteristics_none: Vec<Value>,
    pub source_colors_any: Vec<Value>,
    pub source_colors_none: Vec<Value>,
    pub source_controller_relation: String,
    pub source_ref: Option<Value>,
    pub target_characteristics_all: Vec<Value>,
    pub target_characteristics_any: Vec<Value>,
    pub target_characteristics_none: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<Value>,
    pub target_ref: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreatureDamagePreventionLifeAftermathV1Spec {
    pub aftermath: Vec<CreatureDamagePreventionLifeAftermathV1SpecAftermathItem>,
    pub damage_kind: String,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub scope: CreatureDamagePreventionLifeAftermathV1SpecScope,
    pub source: String,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionCurrentRecipientSetV1SpecSelector {
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionCurrentRecipientSetV1Spec {
    pub amount: i64,
    pub duration: String,
    pub mode: String,
    pub op: String,
    pub selector: DamagePreventionCurrentRecipientSetV1SpecSelector,
    pub source: String,
    pub subject: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetArtifactV2FixedExactly2TargetSetV1Spec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetCreatureV2FixedUpTo3TargetSetV1Spec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DivineDeflectionPreventAndDealSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemOriginalArtifactDelayedReturnV1Spec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTargetCreatureDealtDamageToActorV2Spec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTargetNonlandPermanentV2Spec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedCombatThenMainAfterAttackedSetV1Spec {
    pub fixed_combats_after_main: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedCounterMarkedCreatureRetentionV1SpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedCounterMarkedCreatureRetentionV1Spec {
    pub actor: String,
    pub count: i64,
    pub keep_creature_with_counter: i64,
    pub op: String,
    pub players: String,
    pub predicate: FixedCounterMarkedCreatureRetentionV1SpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedOwnerZoneMove5f7cbf2366d21902V1Spec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectOpponentLandEntryCurrentAdvantageV1SpecQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectOpponentLandEntryCurrentAdvantageV1Spec {
    pub op: String,
    pub player: String,
    pub query: FixedTypedEffectOpponentLandEntryCurrentAdvantageV1SpecQuery,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedTypedEffectSourceOrEnchantedAttackLossV1Spec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GiftCardCounterTargetReplacementV1Spec {
    pub op: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HalfPlayerLifeDrainV1SpecAmount {
    pub divisor: i64,
    pub kind: String,
    pub rounding: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HalfPlayerLifeDrainV1SpecHalfLifeDrain {
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HalfPlayerLifeDrainV1Spec {
    pub amount: HalfPlayerLifeDrainV1SpecAmount,
    pub half_life_drain: HalfPlayerLifeDrainV1SpecHalfLifeDrain,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedCreatureAndRemainderReturnV17Spec {
    pub binding_id: String,
    pub linked_creature_settlement: String,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyAnnouncedColoredExileV1SpecSetAnnouncedManaValueMax {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyAnnouncedColoredExileV1SpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<String>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyAnnouncedColoredExileV1SpecSet {
    pub announced_mana_value_max: LoyaltyAnnouncedColoredExileV1SpecSetAnnouncedManaValueMax,
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: LoyaltyAnnouncedColoredExileV1SpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoyaltyAnnouncedColoredExileV1Spec {
    pub op: String,
    pub set: LoyaltyAnnouncedColoredExileV1SpecSet,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet30361acb71a9d1bfV1SpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet30361acb71a9d1bfV1SpecSet {
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MoveFixedPublicSet30361acb71a9d1bfV1SpecSetQuery,
    pub relation_axis: String,
    pub same_name_target: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet30361acb71a9d1bfV1Spec {
    pub op: String,
    pub set: MoveFixedPublicSet30361acb71a9d1bfV1SpecSet,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet46aa50d666428758V1SpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet46aa50d666428758V1SpecSet {
    pub battlefield_controller: String,
    pub battlefield_tapped: bool,
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MoveFixedPublicSet46aa50d666428758V1SpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet46aa50d666428758V1Spec {
    pub op: String,
    pub set: MoveFixedPublicSet46aa50d666428758V1SpecSet,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet8fd4d8ddad445344V1SpecSetQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: bool,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet8fd4d8ddad445344V1SpecSet {
    pub battlefield_controller: Option<Value>,
    pub battlefield_tapped: bool,
    pub destination: String,
    pub exclude_source: bool,
    pub origin: String,
    pub query: MoveFixedPublicSet8fd4d8ddad445344V1SpecSetQuery,
    pub relation_axis: String,
    pub schema_version: i64,
    pub seat_relation: String,
    pub target_seat: Option<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedPublicSet8fd4d8ddad445344V1Spec {
    pub op: String,
    pub set: MoveFixedPublicSet8fd4d8ddad445344V1SpecSet,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NextTurnProtectedAttackPaymentV1SpecCostMana {
    #[serde(rename = "GENERIC")]
    pub generic: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NextTurnProtectedAttackPaymentV1SpecCost {
    pub declarations: Vec<String>,
    pub includes_planeswalkers: bool,
    pub mana: NextTurnProtectedAttackPaymentV1SpecCostMana,
    pub printed_cost: String,
    pub scope: String,
    pub source_condition: Option<Value>,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NextTurnProtectedAttackPaymentV1Spec {
    pub cost: NextTurnProtectedAttackPaymentV1SpecCost,
    pub op: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalColoredHandExileCreditV1AnnouncedManaValueTargetV1ExileTargetArtifactOrCreatureOrEnchantmentManaValue0OrLessV2Spec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalDiscardHandDrawEqualSpec {
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OtherControlledDeathOwnerHandNextEndStepV1Spec {
    pub action: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub timing: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerCappedRevealUntilLandsV3Spec {
    pub entry_tapped: bool,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: i64,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2SpecFollowup {
    pub departure: String,
    pub end_step: String,
    pub haste_duration: String,
    pub power_boost: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2SpecQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<String>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2Spec {
    pub followup: PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2SpecFollowup,
    pub op: String,
    pub player: String,
    pub query: PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2SpecQuery,
    pub schema_version: i64,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1SpecQuery {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1Spec {
    pub op: String,
    pub player: String,
    pub query: PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1SpecQuery,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnTargetNonlandPermanentV2ManaXTargetSetV1SpecMaximumTargets {
    pub coefficient: i64,
    pub kind: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnTargetNonlandPermanentV2ManaXTargetSetV1Spec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: ReturnTargetNonlandPermanentV2ManaXTargetSetV1SpecMaximumTargets,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SameTurnLifeGainOpponentLossV1Spec {
    pub controller: String,
    pub op: String,
    pub same_turn_life_gain_opponent_loss: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfCastCounterKindsCopyV1SpecCounterKindsCastCopy {
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfCastCounterKindsCopyV1Spec {
    pub copy_source: String,
    pub counter_kinds_cast_copy: SelfCastCounterKindsCopyV1SpecCounterKindsCastCopy,
    pub op: String,
    pub player: String,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SuspectSourceV1Spec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetNextControllerUntapV1FixedAwakenResultV1Spec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedFirstPaidGraveyardCastV1Spec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub first_paid_cast_version: i64,
    pub op: String,
    pub owner_relation: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedFixedDiscardResolvingCopyV1SpecPredicate {
    pub colors_all: Vec<Value>,
    pub colors_any: Vec<Value>,
    pub controller: Option<Value>,
    pub exclude_ref: Option<Value>,
    pub excluded_types: Vec<Value>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<Value>,
    pub known_to_actor: Option<Value>,
    pub owner: Option<Value>,
    pub subtypes_all: Vec<Value>,
    pub supertypes_all: Vec<Value>,
    pub tapped: Option<Value>,
    pub token: Option<Value>,
    pub types_all: Vec<Value>,
    pub types_any: Vec<Value>,
    pub zones: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedFixedDiscardResolvingCopyV1Spec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: TargetedFixedDiscardResolvingCopyV1SpecPredicate,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemporaryAdditionalLandPlayV1Spec {
    pub additional_land_plays: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TerminalSpellSelfExileV1AirbendExceptOptionalCreatureNextTurnCastRuleV1Spec {
    pub airbend_other_creatures: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEntryCountersSpecVariableKickerEffect {
    pub counter_name: String,
    pub kind: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableKickerEntryCountersSpec {
    pub op: String,
    pub variable_kicker_effect: VariableKickerEntryCountersSpecVariableKickerEffect,
    pub variable_kicker_effects_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VerseCounterSacLookHandDiscardUpToV1SpecVerseCounterSacrificeSpec {
    pub counter_kind: String,
    pub mana_cost: String,
    pub mode: String,
    pub requires_sacrifice: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VerseCounterSacLookHandDiscardUpToV1Spec {
    pub op: String,
    pub verse_counter_sacrifice_spec: VerseCounterSacLookHandDiscardUpToV1SpecVerseCounterSacrificeSpec,
    pub verse_counter_sacrifice_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_airbend_one_nonland_then_draw_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AirbendOneNonlandThenDrawV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for airbend_one_nonland_then_draw_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for airbend_one_nonland_then_draw_v1")
    })?;
    if !has_exact_keys(map, K01_AIRBENDONENONLANDTHENDRAWV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for airbend_one_nonland_then_draw_v1"));
    }
    let spec: AirbendOneNonlandThenDrawV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid airbend_one_nonland_then_draw_v1 spec: {err}"))
    })?;
    if spec.op != "exile_all" {
        return Err(LoweringError::native(format!("unexpected op for airbend_one_nonland_then_draw_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_announced_graveyard_self_copy_with_flying_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<AnnouncedGraveyardSelfCopyWithFlyingV2Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for announced_graveyard_self_copy_with_flying_v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for announced_graveyard_self_copy_with_flying_v2")
    })?;
    if !has_exact_keys(map, K02_ANNOUNCEDGRAVEYARDSELFCOPYWITHFLYINGV2SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for announced_graveyard_self_copy_with_flying_v2"));
    }
    let spec: AnnouncedGraveyardSelfCopyWithFlyingV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid announced_graveyard_self_copy_with_flying_v2 spec: {err}"))
    })?;
    if spec.op != "copy_until_end_of_turn" {
        return Err(LoweringError::native(format!("unexpected op for announced_graveyard_self_copy_with_flying_v2: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_blight_spec(schema_version: u16, node: &Value) -> LoweringResult<BlightSpec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for blight"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for blight")
    })?;
    if !has_exact_keys(map, K03_BLIGHTSPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for blight"));
    }
    let spec: BlightSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid blight spec: {err}"))
    })?;
    if spec.op != "blight" {
        return Err(LoweringError::native(format!("unexpected op for blight: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_combat_departure_return_and_hand_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CombatDepartureReturnAndHandV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for combat_departure_return_and_hand_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for combat_departure_return_and_hand_v1")
    })?;
    if !has_exact_keys(map, K04_COMBATDEPARTURERETURNANDHANDV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for combat_departure_return_and_hand_v1"));
    }
    let spec: CombatDepartureReturnAndHandV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid combat_departure_return_and_hand_v1 spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(format!("unexpected op for combat_departure_return_and_hand_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_copy_nonlegendary_creature_spell_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CopyNonlegendaryCreatureSpellV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for copy_nonlegendary_creature_spell_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for copy_nonlegendary_creature_spell_v1")
    })?;
    if !has_exact_keys(map, K05_COPYNONLEGENDARYCREATURESPELLV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for copy_nonlegendary_creature_spell_v1"));
    }
    let spec: CopyNonlegendaryCreatureSpellV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid copy_nonlegendary_creature_spell_v1 spec: {err}"))
    })?;
    if spec.op != "copy_stack_item" {
        return Err(LoweringError::native(format!("unexpected op for copy_nonlegendary_creature_spell_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_counter_spell_targets_controller_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterSpellTargetsControllerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for counter_spell_targets_controller_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter_spell_targets_controller_v1")
    })?;
    if !has_exact_keys(map, K06_COUNTERSPELLTARGETSCONTROLLERV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for counter_spell_targets_controller_v1"));
    }
    let spec: CounterSpellTargetsControllerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid counter_spell_targets_controller_v1 spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("unexpected op for counter_spell_targets_controller_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_counter_spell_targets_player_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CounterSpellTargetsPlayerV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for counter_spell_targets_player_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for counter_spell_targets_player_v1")
    })?;
    if !has_exact_keys(map, K07_COUNTERSPELLTARGETSPLAYERV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for counter_spell_targets_player_v1"));
    }
    let spec: CounterSpellTargetsPlayerV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid counter_spell_targets_player_v1 spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("unexpected op for counter_spell_targets_player_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_creature_damage_prevention_life_aftermath_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<CreatureDamagePreventionLifeAftermathV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for creature_damage_prevention_life_aftermath_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for creature_damage_prevention_life_aftermath_v1")
    })?;
    if !has_exact_keys(map, K08_CREATUREDAMAGEPREVENTIONLIFEAFTERMATHV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for creature_damage_prevention_life_aftermath_v1"));
    }
    let spec: CreatureDamagePreventionLifeAftermathV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid creature_damage_prevention_life_aftermath_v1 spec: {err}"))
    })?;
    if spec.op != "create_damage_prevention_shield" {
        return Err(LoweringError::native(format!("unexpected op for creature_damage_prevention_life_aftermath_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_damage_prevention_current_recipient_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DamagePreventionCurrentRecipientSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for damage_prevention_current_recipient_set_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage_prevention_current_recipient_set_v1")
    })?;
    if !has_exact_keys(map, K09_DAMAGEPREVENTIONCURRENTRECIPIENTSETV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for damage_prevention_current_recipient_set_v1"));
    }
    let spec: DamagePreventionCurrentRecipientSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage_prevention_current_recipient_set_v1 spec: {err}"))
    })?;
    if spec.op != "create_damage_prevention_shield" {
        return Err(LoweringError::native(format!("unexpected op for damage_prevention_current_recipient_set_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_destroy_target_artifact_v2_fixed_exactly_2_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetArtifactV2FixedExactly2TargetSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for destroy_target_artifact_v2_fixed_exactly_2_target_set_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy_target_artifact_v2_fixed_exactly_2_target_set_v1")
    })?;
    if !has_exact_keys(map, K10_DESTROYTARGETARTIFACTV2FIXEDEXACTLY2TARGETSETV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for destroy_target_artifact_v2_fixed_exactly_2_target_set_v1"));
    }
    let spec: DestroyTargetArtifactV2FixedExactly2TargetSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy_target_artifact_v2_fixed_exactly_2_target_set_v1 spec: {err}"))
    })?;
    if spec.op != "destroy_targets" {
        return Err(LoweringError::native(format!("unexpected op for destroy_target_artifact_v2_fixed_exactly_2_target_set_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_destroy_target_creature_v2_fixed_up_to_3_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetCreatureV2FixedUpTo3TargetSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for destroy_target_creature_v2_fixed_up_to_3_target_set_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy_target_creature_v2_fixed_up_to_3_target_set_v1")
    })?;
    if !has_exact_keys(map, K11_DESTROYTARGETCREATUREV2FIXEDUPTO3TARGETSETV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for destroy_target_creature_v2_fixed_up_to_3_target_set_v1"));
    }
    let spec: DestroyTargetCreatureV2FixedUpTo3TargetSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy_target_creature_v2_fixed_up_to_3_target_set_v1 spec: {err}"))
    })?;
    if spec.op != "destroy_targets" {
        return Err(LoweringError::native(format!("unexpected op for destroy_target_creature_v2_fixed_up_to_3_target_set_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_divine_deflection_prevent_and_deal_spec(schema_version: u16, node: &Value) -> LoweringResult<DivineDeflectionPreventAndDealSpec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for divine_deflection_prevent_and_deal"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for divine_deflection_prevent_and_deal")
    })?;
    if !has_exact_keys(map, K12_DIVINEDEFLECTIONPREVENTANDDEALSPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for divine_deflection_prevent_and_deal"));
    }
    let spec: DivineDeflectionPreventAndDealSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid divine_deflection_prevent_and_deal spec: {err}"))
    })?;
    if spec.op != "divine_deflection_prevent_and_deal" {
        return Err(LoweringError::native(format!("unexpected op for divine_deflection_prevent_and_deal: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_emblem_original_artifact_delayed_return_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<EmblemOriginalArtifactDelayedReturnV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for emblem_original_artifact_delayed_return_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for emblem_original_artifact_delayed_return_v1")
    })?;
    if !has_exact_keys(map, K13_EMBLEMORIGINALARTIFACTDELAYEDRETURNV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for emblem_original_artifact_delayed_return_v1"));
    }
    let spec: EmblemOriginalArtifactDelayedReturnV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid emblem_original_artifact_delayed_return_v1 spec: {err}"))
    })?;
    if spec.op != "schedule_fixed_object_action" {
        return Err(LoweringError::native(format!("unexpected op for emblem_original_artifact_delayed_return_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_exile_target_creature_dealt_damage_to_actor_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileTargetCreatureDealtDamageToActorV2Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for exile_target_creature_dealt_damage_to_actor_v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_target_creature_dealt_damage_to_actor_v2")
    })?;
    if !has_exact_keys(map, K14_EXILETARGETCREATUREDEALTDAMAGETOACTORV2SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for exile_target_creature_dealt_damage_to_actor_v2"));
    }
    let spec: ExileTargetCreatureDealtDamageToActorV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_target_creature_dealt_damage_to_actor_v2 spec: {err}"))
    })?;
    if spec.op != "exile_permanent" {
        return Err(LoweringError::native(format!("unexpected op for exile_target_creature_dealt_damage_to_actor_v2: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_exile_target_nonland_permanent_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileTargetNonlandPermanentV2Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for exile_target_nonland_permanent_v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_target_nonland_permanent_v2")
    })?;
    if !has_exact_keys(map, K15_EXILETARGETNONLANDPERMANENTV2SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for exile_target_nonland_permanent_v2"));
    }
    let spec: ExileTargetNonlandPermanentV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_target_nonland_permanent_v2 spec: {err}"))
    })?;
    if spec.op != "exile_permanent" {
        return Err(LoweringError::native(format!("unexpected op for exile_target_nonland_permanent_v2: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_combat_then_main_after_attacked_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedCombatThenMainAfterAttackedSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_combat_then_main_after_attacked_set_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_combat_then_main_after_attacked_set_v1")
    })?;
    if !has_exact_keys(map, K16_FIXEDCOMBATTHENMAINAFTERATTACKEDSETV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_combat_then_main_after_attacked_set_v1"));
    }
    let spec: FixedCombatThenMainAfterAttackedSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_combat_then_main_after_attacked_set_v1 spec: {err}"))
    })?;
    if spec.op != "delayed_trigger" {
        return Err(LoweringError::native(format!("unexpected op for fixed_combat_then_main_after_attacked_set_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_counter_marked_creature_retention_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedCounterMarkedCreatureRetentionV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_counter_marked_creature_retention_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_counter_marked_creature_retention_v1")
    })?;
    if !has_exact_keys(map, K17_FIXEDCOUNTERMARKEDCREATURERETENTIONV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_counter_marked_creature_retention_v1"));
    }
    let spec: FixedCounterMarkedCreatureRetentionV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_counter_marked_creature_retention_v1 spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("unexpected op for fixed_counter_marked_creature_retention_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_owner_zone_move_5f7cbf2366d21902_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedOwnerZoneMove5f7cbf2366d21902V1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_owner_zone_move_5f7cbf2366d21902_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_owner_zone_move_5f7cbf2366d21902_v1")
    })?;
    if !has_exact_keys(map, K18_FIXEDOWNERZONEMOVE5F7CBF2366D21902V1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_owner_zone_move_5f7cbf2366d21902_v1"));
    }
    let spec: FixedOwnerZoneMove5f7cbf2366d21902V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_owner_zone_move_5f7cbf2366d21902_v1 spec: {err}"))
    })?;
    if spec.op != "move" {
        return Err(LoweringError::native(format!("unexpected op for fixed_owner_zone_move_5f7cbf2366d21902_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_opponent_land_entry_current_advantage_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectOpponentLandEntryCurrentAdvantageV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_typed_effect_opponent_land_entry_current_advantage_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_typed_effect_opponent_land_entry_current_advantage_v1")
    })?;
    if !has_exact_keys(map, K19_FIXEDTYPEDEFFECTOPPONENTLANDENTRYCURRENTADVANTAGEV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_typed_effect_opponent_land_entry_current_advantage_v1"));
    }
    let spec: FixedTypedEffectOpponentLandEntryCurrentAdvantageV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_typed_effect_opponent_land_entry_current_advantage_v1 spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(format!("unexpected op for fixed_typed_effect_opponent_land_entry_current_advantage_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_fixed_typed_effect_source_or_enchanted_attack_loss_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedTypedEffectSourceOrEnchantedAttackLossV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for fixed_typed_effect_source_or_enchanted_attack_loss_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_typed_effect_source_or_enchanted_attack_loss_v1")
    })?;
    if !has_exact_keys(map, K20_FIXEDTYPEDEFFECTSOURCEORENCHANTEDATTACKLOSSV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for fixed_typed_effect_source_or_enchanted_attack_loss_v1"));
    }
    let spec: FixedTypedEffectSourceOrEnchantedAttackLossV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_typed_effect_source_or_enchanted_attack_loss_v1 spec: {err}"))
    })?;
    if spec.op != "lose_life" {
        return Err(LoweringError::native(format!("unexpected op for fixed_typed_effect_source_or_enchanted_attack_loss_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_gift_card_counter_target_replacement_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<GiftCardCounterTargetReplacementV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for gift_card_counter_target_replacement_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for gift_card_counter_target_replacement_v1")
    })?;
    if !has_exact_keys(map, K21_GIFTCARDCOUNTERTARGETREPLACEMENTV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for gift_card_counter_target_replacement_v1"));
    }
    let spec: GiftCardCounterTargetReplacementV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid gift_card_counter_target_replacement_v1 spec: {err}"))
    })?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!("unexpected op for gift_card_counter_target_replacement_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_half_player_life_drain_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<HalfPlayerLifeDrainV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for half_player_life_drain_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for half_player_life_drain_v1")
    })?;
    if !has_exact_keys(map, K22_HALFPLAYERLIFEDRAINV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for half_player_life_drain_v1"));
    }
    let spec: HalfPlayerLifeDrainV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid half_player_life_drain_v1 spec: {err}"))
    })?;
    if spec.op != "lose_life" {
        return Err(LoweringError::native(format!("unexpected op for half_player_life_drain_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_linked_creature_and_remainder_return_v17_spec(schema_version: u16, node: &Value) -> LoweringResult<LinkedCreatureAndRemainderReturnV17Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for linked_creature_and_remainder_return_v17"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for linked_creature_and_remainder_return_v17")
    })?;
    if !has_exact_keys(map, K23_LINKEDCREATUREANDREMAINDERRETURNV17SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for linked_creature_and_remainder_return_v17"));
    }
    let spec: LinkedCreatureAndRemainderReturnV17Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid linked_creature_and_remainder_return_v17 spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(format!("unexpected op for linked_creature_and_remainder_return_v17: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_loyalty_announced_colored_exile_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LoyaltyAnnouncedColoredExileV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for loyalty_announced_colored_exile_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for loyalty_announced_colored_exile_v1")
    })?;
    if !has_exact_keys(map, K24_LOYALTYANNOUNCEDCOLOREDEXILEV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for loyalty_announced_colored_exile_v1"));
    }
    let spec: LoyaltyAnnouncedColoredExileV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid loyalty_announced_colored_exile_v1 spec: {err}"))
    })?;
    if spec.op != "move_public_zone_set" {
        return Err(LoweringError::native(format!("unexpected op for loyalty_announced_colored_exile_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_move_fixed_public_set_30361acb71a9d1bf_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<MoveFixedPublicSet30361acb71a9d1bfV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for move_fixed_public_set_30361acb71a9d1bf_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for move_fixed_public_set_30361acb71a9d1bf_v1")
    })?;
    if !has_exact_keys(map, K25_MOVEFIXEDPUBLICSET30361ACB71A9D1BFV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for move_fixed_public_set_30361acb71a9d1bf_v1"));
    }
    let spec: MoveFixedPublicSet30361acb71a9d1bfV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid move_fixed_public_set_30361acb71a9d1bf_v1 spec: {err}"))
    })?;
    if spec.op != "move_public_zone_set" {
        return Err(LoweringError::native(format!("unexpected op for move_fixed_public_set_30361acb71a9d1bf_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_move_fixed_public_set_46aa50d666428758_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<MoveFixedPublicSet46aa50d666428758V1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for move_fixed_public_set_46aa50d666428758_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for move_fixed_public_set_46aa50d666428758_v1")
    })?;
    if !has_exact_keys(map, K26_MOVEFIXEDPUBLICSET46AA50D666428758V1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for move_fixed_public_set_46aa50d666428758_v1"));
    }
    let spec: MoveFixedPublicSet46aa50d666428758V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid move_fixed_public_set_46aa50d666428758_v1 spec: {err}"))
    })?;
    if spec.op != "move_public_zone_set" {
        return Err(LoweringError::native(format!("unexpected op for move_fixed_public_set_46aa50d666428758_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_move_fixed_public_set_8fd4d8ddad445344_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<MoveFixedPublicSet8fd4d8ddad445344V1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for move_fixed_public_set_8fd4d8ddad445344_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for move_fixed_public_set_8fd4d8ddad445344_v1")
    })?;
    if !has_exact_keys(map, K27_MOVEFIXEDPUBLICSET8FD4D8DDAD445344V1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for move_fixed_public_set_8fd4d8ddad445344_v1"));
    }
    let spec: MoveFixedPublicSet8fd4d8ddad445344V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid move_fixed_public_set_8fd4d8ddad445344_v1 spec: {err}"))
    })?;
    if spec.op != "move_public_zone_set" {
        return Err(LoweringError::native(format!("unexpected op for move_fixed_public_set_8fd4d8ddad445344_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_next_turn_protected_attack_payment_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<NextTurnProtectedAttackPaymentV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for next_turn_protected_attack_payment_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for next_turn_protected_attack_payment_v1")
    })?;
    if !has_exact_keys(map, K28_NEXTTURNPROTECTEDATTACKPAYMENTV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for next_turn_protected_attack_payment_v1"));
    }
    let spec: NextTurnProtectedAttackPaymentV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid next_turn_protected_attack_payment_v1 spec: {err}"))
    })?;
    if spec.op != "temporary_protected_attack_payment" {
        return Err(LoweringError::native(format!("unexpected op for next_turn_protected_attack_payment_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalColoredHandExileCreditV1AnnouncedManaValueTargetV1ExileTargetArtifactOrCreatureOrEnchantmentManaValue0OrLessV2Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2")
    })?;
    if !has_exact_keys(map, K29_OPTIONALCOLOREDHANDEXILECREDITV1ANNOUNCEDMANAVALUETARGETV1EXILETARGETARTIFACTORCREATUREORENCHANTMENTMANAVALUE0ORLESSV2SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2"));
    }
    let spec: OptionalColoredHandExileCreditV1AnnouncedManaValueTargetV1ExileTargetArtifactOrCreatureOrEnchantmentManaValue0OrLessV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2 spec: {err}"))
    })?;
    if spec.op != "exile_permanent" {
        return Err(LoweringError::native(format!("unexpected op for optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_optional_discard_hand_draw_equal_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalDiscardHandDrawEqualSpec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for optional_discard_hand_draw_equal"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for optional_discard_hand_draw_equal")
    })?;
    if !has_exact_keys(map, K30_OPTIONALDISCARDHANDDRAWEQUALSPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for optional_discard_hand_draw_equal"));
    }
    let spec: OptionalDiscardHandDrawEqualSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid optional_discard_hand_draw_equal spec: {err}"))
    })?;
    if spec.op != "optional_discard_hand_draw_equal" {
        return Err(LoweringError::native(format!("unexpected op for optional_discard_hand_draw_equal: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_other_controlled_death_owner_hand_next_end_step_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OtherControlledDeathOwnerHandNextEndStepV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for other_controlled_death_owner_hand_next_end_step_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for other_controlled_death_owner_hand_next_end_step_v1")
    })?;
    if !has_exact_keys(map, K31_OTHERCONTROLLEDDEATHOWNERHANDNEXTENDSTEPV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for other_controlled_death_owner_hand_next_end_step_v1"));
    }
    let spec: OtherControlledDeathOwnerHandNextEndStepV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid other_controlled_death_owner_hand_next_end_step_v1 spec: {err}"))
    })?;
    if spec.op != "schedule_fixed_object_action" {
        return Err(LoweringError::native(format!("unexpected op for other_controlled_death_owner_hand_next_end_step_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_player_capped_reveal_until_lands_v3_spec(schema_version: u16, node: &Value) -> LoweringResult<PlayerCappedRevealUntilLandsV3Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for player_capped_reveal_until_lands_v3"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for player_capped_reveal_until_lands_v3")
    })?;
    if !has_exact_keys(map, K32_PLAYERCAPPEDREVEALUNTILLANDSV3SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for player_capped_reveal_until_lands_v3"));
    }
    let spec: PlayerCappedRevealUntilLandsV3Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid player_capped_reveal_until_lands_v3 spec: {err}"))
    })?;
    if spec.op != "reveal_until_library_selection" {
        return Err(LoweringError::native(format!("unexpected op for player_capped_reveal_until_lands_v3: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2")
    })?;
    if !has_exact_keys(map, K33_PUTPRIVATEHANDCARDONTOBATTLEFIELD0B71A5C456006ED1ZONEOBJECTSACRIFICEV2SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2"));
    }
    let spec: PutPrivateHandCardOntoBattlefield0b71a5c456006ed1ZoneObjectSacrificeV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2 spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(format!("unexpected op for put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1")
    })?;
    if !has_exact_keys(map, K34_PUTPRIVATEHANDCARDONTOBATTLEFIELDAFDC280FB8F0E545V1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1"));
    }
    let spec: PutPrivateHandCardOntoBattlefieldAfdc280fb8f0e545V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1 spec: {err}"))
    })?;
    if spec.op != "put_card_from_hand" {
        return Err(LoweringError::native(format!("unexpected op for put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_return_target_nonland_permanent_v2_mana_x_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnTargetNonlandPermanentV2ManaXTargetSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for return_target_nonland_permanent_v2_mana_x_target_set_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return_target_nonland_permanent_v2_mana_x_target_set_v1")
    })?;
    if !has_exact_keys(map, K35_RETURNTARGETNONLANDPERMANENTV2MANAXTARGETSETV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for return_target_nonland_permanent_v2_mana_x_target_set_v1"));
    }
    let spec: ReturnTargetNonlandPermanentV2ManaXTargetSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid return_target_nonland_permanent_v2_mana_x_target_set_v1 spec: {err}"))
    })?;
    if spec.op != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(format!("unexpected op for return_target_nonland_permanent_v2_mana_x_target_set_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_same_turn_life_gain_opponent_loss_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SameTurnLifeGainOpponentLossV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for same_turn_life_gain_opponent_loss_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for same_turn_life_gain_opponent_loss_v1")
    })?;
    if !has_exact_keys(map, K36_SAMETURNLIFEGAINOPPONENTLOSSV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for same_turn_life_gain_opponent_loss_v1"));
    }
    let spec: SameTurnLifeGainOpponentLossV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid same_turn_life_gain_opponent_loss_v1 spec: {err}"))
    })?;
    if spec.op != "delayed_trigger" {
        return Err(LoweringError::native(format!("unexpected op for same_turn_life_gain_opponent_loss_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_self_cast_counter_kinds_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SelfCastCounterKindsCopyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for self_cast_counter_kinds_copy_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for self_cast_counter_kinds_copy_v1")
    })?;
    if !has_exact_keys(map, K37_SELFCASTCOUNTERKINDSCOPYV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for self_cast_counter_kinds_copy_v1"));
    }
    let spec: SelfCastCounterKindsCopyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid self_cast_counter_kinds_copy_v1 spec: {err}"))
    })?;
    if spec.op != "choose_objects" {
        return Err(LoweringError::native(format!("unexpected op for self_cast_counter_kinds_copy_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_suspect_source_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<SuspectSourceV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for suspect_source_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for suspect_source_v1")
    })?;
    if !has_exact_keys(map, K38_SUSPECTSOURCEV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for suspect_source_v1"));
    }
    let spec: SuspectSourceV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid suspect_source_v1 spec: {err}"))
    })?;
    if spec.op != "suspect_permanent" {
        return Err(LoweringError::native(format!("unexpected op for suspect_source_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_tap_target_next_controller_untap_v1_fixed_awaken_result_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TapTargetNextControllerUntapV1FixedAwakenResultV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for tap_target_next_controller_untap_v1_fixed_awaken_result_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for tap_target_next_controller_untap_v1_fixed_awaken_result_v1")
    })?;
    if !has_exact_keys(map, K39_TAPTARGETNEXTCONTROLLERUNTAPV1FIXEDAWAKENRESULTV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for tap_target_next_controller_untap_v1_fixed_awaken_result_v1"));
    }
    let spec: TapTargetNextControllerUntapV1FixedAwakenResultV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid tap_target_next_controller_untap_v1_fixed_awaken_result_v1 spec: {err}"))
    })?;
    if spec.op != "prohibit_next_untap" {
        return Err(LoweringError::native(format!("unexpected op for tap_target_next_controller_untap_v1_fixed_awaken_result_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_targeted_first_paid_graveyard_cast_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TargetedFirstPaidGraveyardCastV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for targeted_first_paid_graveyard_cast_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for targeted_first_paid_graveyard_cast_v1")
    })?;
    if !has_exact_keys(map, K40_TARGETEDFIRSTPAIDGRAVEYARDCASTV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for targeted_first_paid_graveyard_cast_v1"));
    }
    let spec: TargetedFirstPaidGraveyardCastV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid targeted_first_paid_graveyard_cast_v1 spec: {err}"))
    })?;
    if spec.op != "cast_targeted_graveyard_spell" {
        return Err(LoweringError::native(format!("unexpected op for targeted_first_paid_graveyard_cast_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_targeted_fixed_discard_resolving_copy_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TargetedFixedDiscardResolvingCopyV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for targeted_fixed_discard_resolving_copy_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for targeted_fixed_discard_resolving_copy_v1")
    })?;
    if !has_exact_keys(map, K41_TARGETEDFIXEDDISCARDRESOLVINGCOPYV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for targeted_fixed_discard_resolving_copy_v1"));
    }
    let spec: TargetedFixedDiscardResolvingCopyV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid targeted_fixed_discard_resolving_copy_v1 spec: {err}"))
    })?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!("unexpected op for targeted_fixed_discard_resolving_copy_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_temporary_additional_land_play_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TemporaryAdditionalLandPlayV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for temporary_additional_land_play_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for temporary_additional_land_play_v1")
    })?;
    if !has_exact_keys(map, K42_TEMPORARYADDITIONALLANDPLAYV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for temporary_additional_land_play_v1"));
    }
    let spec: TemporaryAdditionalLandPlayV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid temporary_additional_land_play_v1 spec: {err}"))
    })?;
    if spec.op != "grant_cast_permission" {
        return Err(LoweringError::native(format!("unexpected op for temporary_additional_land_play_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<TerminalSpellSelfExileV1AirbendExceptOptionalCreatureNextTurnCastRuleV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1")
    })?;
    if !has_exact_keys(map, K43_TERMINALSPELLSELFEXILEV1AIRBENDEXCEPTOPTIONALCREATURENEXTTURNCASTRULEV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1"));
    }
    let spec: TerminalSpellSelfExileV1AirbendExceptOptionalCreatureNextTurnCastRuleV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1 spec: {err}"))
    })?;
    if spec.op != "exile_all" {
        return Err(LoweringError::native(format!("unexpected op for terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_variable_kicker_entry_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<VariableKickerEntryCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for variable_kicker_entry_counters"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for variable_kicker_entry_counters")
    })?;
    if !has_exact_keys(map, K44_VARIABLEKICKERENTRYCOUNTERSSPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for variable_kicker_entry_counters"));
    }
    let spec: VariableKickerEntryCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid variable_kicker_entry_counters spec: {err}"))
    })?;
    if spec.op != "variable_kicker_entry_counters" {
        return Err(LoweringError::native(format!("unexpected op for variable_kicker_entry_counters: {}", spec.op)));
    }
    Ok(spec)
}

pub fn parse_verse_counter_sac_look_hand_discard_up_to_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<VerseCounterSacLookHandDiscardUpToV1Spec> {
    if schema_version < MIN_W8_BULK_SING_08_SCHEMA_VERSION {
        return Err(LoweringError::native("schema_version must be >= 6 for verse_counter_sac_look_hand_discard_up_to_v1"));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for verse_counter_sac_look_hand_discard_up_to_v1")
    })?;
    if !has_exact_keys(map, K45_VERSECOUNTERSACLOOKHANDDISCARDUPTOV1SPEC_KEYS) {
        return Err(LoweringError::native("exact key mismatch for verse_counter_sac_look_hand_discard_up_to_v1"));
    }
    let spec: VerseCounterSacLookHandDiscardUpToV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid verse_counter_sac_look_hand_discard_up_to_v1 spec: {err}"))
    })?;
    if spec.op != "verse_counter_sacrifice_resolve" {
        return Err(LoweringError::native(format!("unexpected op for verse_counter_sac_look_hand_discard_up_to_v1: {}", spec.op)));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let node = json!({
        "airbend_selected_permanents": 4,
        "cards": "$targets",
        "op": "exile_all"
});
        assert!(parse_airbend_one_nonland_then_draw_v1_spec(5, &node).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let node = json!({
        "__unexpected_extra_key__": true,
        "airbend_selected_permanents": 4,
        "cards": "$targets",
        "op": "exile_all"
});
        assert!(parse_airbend_one_nonland_then_draw_v1_spec(6, &node).is_err());
    }

    #[test]
    fn parses_group_1_to_6() {
        let n1 = json!({
        "airbend_selected_permanents": 4,
        "cards": "$targets",
        "op": "exile_all"
});
        let s1 = parse_airbend_one_nonland_then_draw_v1_spec(6, &n1).expect("airbend_one_nonland_then_draw_v1");
        assert_eq!(s1.op, "exile_all");
        let n2 = json!({
        "announced_graveyard_copy_version": 2,
        "op": "copy_until_end_of_turn",
        "source": "$source.zone_object",
        "target": "$target.0"
});
        let s2 = parse_announced_graveyard_self_copy_with_flying_v2_spec(6, &n2).expect("announced_graveyard_self_copy_with_flying_v2");
        assert_eq!(s2.op, "copy_until_end_of_turn");
        let n3 = json!({
        "amount": 1,
        "op": "blight",
        "player": "$controller",
        "schema_version": 1
});
        let s3 = parse_blight_spec(6, &n3).expect("blight");
        assert_eq!(s3.op, "blight");
        let n4 = json!({
        "followup": {
                "departure": "sacrifice",
                "end_step": "next",
                "haste_duration": "zone_object",
                "power_boost": 0
        },
        "op": "put_card_from_hand",
        "player": "$controller",
        "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "creature"
                ],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "schema_version": 2,
        "tapped": false
});
        let s4 = parse_combat_departure_return_and_hand_v1_spec(6, &n4).expect("combat_departure_return_and_hand_v1");
        assert_eq!(s4.op, "put_card_from_hand");
        let n5 = json!({
        "op": "copy_stack_item",
        "permanent_spell_copy": {
                "kind": "nonlegendary",
                "schema_version": 1
        },
        "retain_targets_only": true,
        "stack": "$target.0"
});
        let s5 = parse_copy_nonlegendary_creature_spell_v1_spec(6, &n5).expect("copy_nonlegendary_creature_spell_v1");
        assert_eq!(s5.op, "copy_stack_item");
        let n6 = json!({
        "op": "counter_stack_target",
        "stack": "$target.0"
});
        let s6 = parse_counter_spell_targets_controller_v1_spec(6, &n6).expect("counter_spell_targets_controller_v1");
        assert_eq!(s6.op, "counter_stack_target");
    }

    #[test]
    fn parses_group_7_to_12() {
        let n7 = json!({
        "op": "counter_stack_target",
        "stack": "$target.0"
});
        let s7 = parse_counter_spell_targets_player_v1_spec(6, &n7).expect("counter_spell_targets_player_v1");
        assert_eq!(s7.op, "counter_stack_target");
        let n8 = json!({
        "aftermath": [
                {
                        "fixed_amount": 0,
                        "kind": "gain_life",
                        "per_prevented": 1,
                        "player": "$controller"
                }
        ],
        "damage_kind": "any",
        "duration": "until_end_of_turn",
        "mode": "all",
        "op": "create_damage_prevention_shield",
        "scope": {
                "excluded_source_ref": null,
                "excluded_target_ref": null,
                "source_characteristics_all": [
                        "creature"
                ],
                "source_characteristics_any": [],
                "source_characteristics_none": [],
                "source_colors_any": [],
                "source_colors_none": [],
                "source_controller_relation": "any",
                "source_ref": null,
                "target_characteristics_all": [],
                "target_characteristics_any": [],
                "target_characteristics_none": [],
                "target_controller_relation": "any",
                "target_kinds": [],
                "target_ref": null
        },
        "source": "$source",
        "subject": "*"
});
        let s8 = parse_creature_damage_prevention_life_aftermath_v1_spec(6, &n8).expect("creature_damage_prevention_life_aftermath_v1");
        assert_eq!(s8.op, "create_damage_prevention_shield");
        let n9 = json!({
        "amount": 1,
        "duration": "until_end_of_turn",
        "mode": "amount",
        "op": "create_damage_prevention_shield",
        "selector": {
                "kind": "current_creatures_and_players",
                "schema_version": 1
        },
        "source": "$source",
        "subject": "*"
});
        let s9 = parse_damage_prevention_current_recipient_set_v1_spec(6, &n9).expect("damage_prevention_current_recipient_set_v1");
        assert_eq!(s9.op, "create_damage_prevention_shield");
        let n10 = json!({
        "cards": "$targets",
        "maximum_targets": 2,
        "op": "destroy_targets"
});
        let s10 = parse_destroy_target_artifact_v2_fixed_exactly_2_target_set_v1_spec(6, &n10).expect("destroy_target_artifact_v2_fixed_exactly_2_target_set_v1");
        assert_eq!(s10.op, "destroy_targets");
        let n11 = json!({
        "cards": "$targets",
        "maximum_targets": 3,
        "op": "destroy_targets"
});
        let s11 = parse_destroy_target_creature_v2_fixed_up_to_3_target_set_v1_spec(6, &n11).expect("destroy_target_creature_v2_fixed_up_to_3_target_set_v1");
        assert_eq!(s11.op, "destroy_targets");
        let n12 = json!({
        "op": "divine_deflection_prevent_and_deal",
        "player": "$controller",
        "version": 1
});
        let s12 = parse_divine_deflection_prevent_and_deal_spec(6, &n12).expect("divine_deflection_prevent_and_deal");
        assert_eq!(s12.op, "divine_deflection_prevent_and_deal");
    }

    #[test]
    fn parses_group_13_to_18() {
        let n13 = json!({
        "action": "return_artifact_graveyard_occurrence",
        "object": "$context.card",
        "op": "schedule_fixed_object_action",
        "schema_version": 11,
        "timing": "next_end_step"
});
        let s13 = parse_emblem_original_artifact_delayed_return_v1_spec(6, &n13).expect("emblem_original_artifact_delayed_return_v1");
        assert_eq!(s13.op, "schedule_fixed_object_action");
        let n14 = json!({
        "card": "$target.0",
        "op": "exile_permanent"
});
        let s14 = parse_exile_target_creature_dealt_damage_to_actor_v2_spec(6, &n14).expect("exile_target_creature_dealt_damage_to_actor_v2");
        assert_eq!(s14.op, "exile_permanent");
        let n15 = json!({
        "card": "$target.0",
        "op": "exile_permanent"
});
        let s15 = parse_exile_target_nonland_permanent_v2_spec(6, &n15).expect("exile_target_nonland_permanent_v2");
        assert_eq!(s15.op, "exile_permanent");
        let n16 = json!({
        "fixed_combats_after_main": 3,
        "op": "delayed_trigger"
});
        let s16 = parse_fixed_combat_then_main_after_attacked_set_v1_spec(6, &n16).expect("fixed_combat_then_main_after_attacked_set_v1");
        assert_eq!(s16.op, "delayed_trigger");
        let n17 = json!({
        "actor": "$controller",
        "count": 1,
        "keep_creature_with_counter": 1,
        "op": "choose_cards_apnap",
        "players": "all",
        "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "creature"
                ],
                "types_any": [],
                "zones": [
                        "battlefield"
                ]
        },
        "prompt": "Choose a creature you control to receive a vow counter and keep.",
        "then": "sacrifice",
        "zone": "battlefield"
});
        let s17 = parse_fixed_counter_marked_creature_retention_v1_spec(6, &n17).expect("fixed_counter_marked_creature_retention_v1");
        assert_eq!(s17.op, "choose_cards_apnap");
        let n18 = json!({
        "card": "$target.0",
        "destination": "library",
        "op": "move",
        "position": "top"
});
        let s18 = parse_fixed_owner_zone_move_5f7cbf2366d21902_v1_spec(6, &n18).expect("fixed_owner_zone_move_5f7cbf2366d21902_v1");
        assert_eq!(s18.op, "move");
    }

    #[test]
    fn parses_group_19_to_24() {
        let n19 = json!({
        "op": "put_card_from_hand",
        "player": "$controller",
        "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "land"
                ],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "tapped": false
});
        let s19 = parse_fixed_typed_effect_opponent_land_entry_current_advantage_v1_spec(6, &n19).expect("fixed_typed_effect_opponent_land_entry_current_advantage_v1");
        assert_eq!(s19.op, "put_card_from_hand");
        let n20 = json!({
        "amount": 2,
        "op": "lose_life",
        "player": "$context.defending_player"
});
        let s20 = parse_fixed_typed_effect_source_or_enchanted_attack_loss_v1_spec(6, &n20).expect("fixed_typed_effect_source_or_enchanted_attack_loss_v1");
        assert_eq!(s20.op, "lose_life");
        let n21 = json!({
        "op": "counter_stack_target",
        "stack": "$target.0"
});
        let s21 = parse_gift_card_counter_target_replacement_v1_spec(6, &n21).expect("gift_card_counter_target_replacement_v1");
        assert_eq!(s21.op, "counter_stack_target");
        let n22 = json!({
        "amount": {
                "divisor": 2,
                "kind": "half_quantity",
                "rounding": "up",
                "schema_version": 1
        },
        "half_life_drain": {
                "schema_version": 1
        },
        "op": "lose_life",
        "player": "$target.0"
});
        let s22 = parse_half_player_life_drain_v1_spec(6, &n22).expect("half_player_life_drain_v1");
        assert_eq!(s22.op, "lose_life");
        let n23 = json!({
        "binding_id": "ability-exile:6bf29efcbb41c9b10d35b92f",
        "linked_creature_settlement": "choose",
        "op": "choose_objects",
        "schema_version": 17
});
        let s23 = parse_linked_creature_and_remainder_return_v17_spec(6, &n23).expect("linked_creature_and_remainder_return_v17");
        assert_eq!(s23.op, "choose_objects");
        let n24 = json!({
        "op": "move_public_zone_set",
        "set": {
                "announced_mana_value_max": {
                        "coefficient": 1,
                        "kind": "cast_x_effect_amount",
                        "schema_version": 1
                },
                "destination": "exile",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
                        "colors_all": [],
                        "colors_any": [
                                "B",
                                "G",
                                "R",
                                "U",
                                "W"
                        ],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": [
                                "battlefield"
                        ]
                },
                "relation_axis": "controller",
                "schema_version": 13,
                "seat_relation": "any",
                "target_seat": null
        },
        "source": "$source"
});
        let s24 = parse_loyalty_announced_colored_exile_v1_spec(6, &n24).expect("loyalty_announced_colored_exile_v1");
        assert_eq!(s24.op, "move_public_zone_set");
    }

    #[test]
    fn parses_group_25_to_30() {
        let n25 = json!({
        "op": "move_public_zone_set",
        "set": {
                "destination": "hand",
                "exclude_source": false,
                "origin": "battlefield",
                "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [],
                        "types_any": [],
                        "zones": [
                                "battlefield"
                        ]
                },
                "relation_axis": "controller",
                "same_name_target": "$target.0",
                "schema_version": 6,
                "seat_relation": "any",
                "target_seat": null
        },
        "source": "$source"
});
        let s25 = parse_move_fixed_public_set_30361acb71a9d1bf_v1_spec(6, &n25).expect("move_fixed_public_set_30361acb71a9d1bf_v1");
        assert_eq!(s25.op, "move_public_zone_set");
        let n26 = json!({
        "op": "move_public_zone_set",
        "set": {
                "battlefield_controller": "owner",
                "battlefield_tapped": false,
                "destination": "battlefield",
                "exclude_source": false,
                "origin": "graveyard",
                "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [
                                "creature"
                        ],
                        "types_any": [],
                        "zones": [
                                "graveyard"
                        ]
                },
                "relation_axis": "owner",
                "schema_version": 3,
                "seat_relation": "actor",
                "target_seat": null
        },
        "source": "$source"
});
        let s26 = parse_move_fixed_public_set_46aa50d666428758_v1_spec(6, &n26).expect("move_fixed_public_set_46aa50d666428758_v1");
        assert_eq!(s26.op, "move_public_zone_set");
        let n27 = json!({
        "op": "move_public_zone_set",
        "set": {
                "battlefield_controller": null,
                "battlefield_tapped": false,
                "destination": "hand",
                "exclude_source": false,
                "origin": "graveyard",
                "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": false,
                        "types_all": [],
                        "types_any": [],
                        "zones": [
                                "graveyard"
                        ]
                },
                "relation_axis": "owner",
                "schema_version": 17,
                "seat_relation": "actor",
                "target_seat": null
        },
        "source": "$source"
});
        let s27 = parse_move_fixed_public_set_8fd4d8ddad445344_v1_spec(6, &n27).expect("move_fixed_public_set_8fd4d8ddad445344_v1");
        assert_eq!(s27.op, "move_public_zone_set");
        let n28 = json!({
        "cost": {
                "declarations": [
                        "attack"
                ],
                "includes_planeswalkers": true,
                "mana": {
                        "GENERIC": 2
                },
                "printed_cost": "{2}",
                "scope": "source_controller",
                "source_condition": null,
                "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1"
        },
        "op": "temporary_protected_attack_payment",
        "schema_version": 1
});
        let s28 = parse_next_turn_protected_attack_payment_v1_spec(6, &n28).expect("next_turn_protected_attack_payment_v1");
        assert_eq!(s28.op, "temporary_protected_attack_payment");
        let n29 = json!({
        "card": "$target.0",
        "op": "exile_permanent"
});
        let s29 = parse_optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2_spec(6, &n29).expect("optional_colored_hand_exile_credit_v1_announced_mana_value_target_v1_exile_target_artifact_or_creature_or_enchantment_mana_value_0_or_less_v2");
        assert_eq!(s29.op, "exile_permanent");
        let n30 = json!({
        "op": "optional_discard_hand_draw_equal",
        "player": "$controller"
});
        let s30 = parse_optional_discard_hand_draw_equal_spec(6, &n30).expect("optional_discard_hand_draw_equal");
        assert_eq!(s30.op, "optional_discard_hand_draw_equal");
    }

    #[test]
    fn parses_group_31_to_35() {
        let n31 = json!({
        "action": "return_source_death_to_owner_hand",
        "object": "$context.death_battlefield_arrivals",
        "op": "schedule_fixed_object_action",
        "schema_version": 12,
        "timing": "next_end_step"
});
        let s31 = parse_other_controlled_death_owner_hand_next_end_step_v1_spec(6, &n31).expect("other_controlled_death_owner_hand_next_end_step_v1");
        assert_eq!(s31.op, "schedule_fixed_object_action");
        let n32 = json!({
        "entry_tapped": true,
        "op": "reveal_until_library_selection",
        "player": "$controller",
        "predicate_groups": [
                [
                        {
                                "colors_all": [],
                                "colors_any": [],
                                "controller": null,
                                "exclude_ref": null,
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "known_to_actor": null,
                                "owner": null,
                                "subtypes_all": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": [],
                                "types_any": [
                                        "land"
                                ],
                                "zones": [
                                        "library"
                                ]
                        }
                ]
        ],
        "remainder_destination": "library_bottom",
        "remainder_order": "random",
        "schema_version": 3,
        "selected_destination": "battlefield",
        "selection": "matching",
        "stop_count": "$x"
});
        let s32 = parse_player_capped_reveal_until_lands_v3_spec(6, &n32).expect("player_capped_reveal_until_lands_v3");
        assert_eq!(s32.op, "reveal_until_library_selection");
        let n33 = json!({
        "followup": {
                "departure": "sacrifice",
                "end_step": "next",
                "haste_duration": "zone_object",
                "power_boost": 0
        },
        "op": "put_card_from_hand",
        "player": "$controller",
        "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                        "artifact"
                ],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "schema_version": 2,
        "tapped": false
});
        let s33 = parse_put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2_spec(6, &n33).expect("put_private_hand_card_onto_battlefield_0b71a5c456006ed1_zone_object_sacrifice_v2");
        assert_eq!(s33.op, "put_card_from_hand");
        let n34 = json!({
        "op": "put_card_from_hand",
        "player": "$controller",
        "query": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [
                        "minotaur"
                ],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [
                        "artifact",
                        "battle",
                        "creature",
                        "enchantment",
                        "land",
                        "planeswalker"
                ],
                "zones": [
                        "hand"
                ]
        },
        "tapped": false
});
        let s34 = parse_put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1_spec(6, &n34).expect("put_private_hand_card_onto_battlefield_afdc280fb8f0e545_v1");
        assert_eq!(s34.op, "put_card_from_hand");
        let n35 = json!({
        "announced_target_count": true,
        "cards": "$targets",
        "maximum_targets": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
        },
        "op": "return_permanent_targets_to_owner_hand"
});
        let s35 = parse_return_target_nonland_permanent_v2_mana_x_target_set_v1_spec(6, &n35).expect("return_target_nonland_permanent_v2_mana_x_target_set_v1");
        assert_eq!(s35.op, "return_permanent_targets_to_owner_hand");
    }

    #[test]
    fn parses_group_36_to_40() {
        let n36 = json!({
        "controller": "$controller",
        "op": "delayed_trigger",
        "same_turn_life_gain_opponent_loss": 1
});
        let s36 = parse_same_turn_life_gain_opponent_loss_v1_spec(6, &n36).expect("same_turn_life_gain_opponent_loss_v1");
        assert_eq!(s36.op, "delayed_trigger");
        let n37 = json!({
        "copy_source": "$context.event_spell_copy_source",
        "counter_kinds_cast_copy": {
                "schema_version": 1
        },
        "op": "choose_objects",
        "player": "$controller",
        "stack": "$context.stack"
});
        let s37 = parse_self_cast_counter_kinds_copy_v1_spec(6, &n37).expect("self_cast_counter_kinds_copy_v1");
        assert_eq!(s37.op, "choose_objects");
        let n38 = json!({
        "card": "$source.zone_object",
        "op": "suspect_permanent"
});
        let s38 = parse_suspect_source_v1_spec(6, &n38).expect("suspect_source_v1");
        assert_eq!(s38.op, "suspect_permanent");
        let n39 = json!({
        "card": "$target.0",
        "op": "prohibit_next_untap"
});
        let s39 = parse_tap_target_next_controller_untap_v1_fixed_awaken_result_v1_spec(6, &n39).expect("tap_target_next_controller_untap_v1_fixed_awaken_result_v1");
        assert_eq!(s39.op, "prohibit_next_untap");
        let n40 = json!({
        "card": "$target.0",
        "exile_on_graveyard": false,
        "first_paid_cast_version": 1,
        "op": "cast_targeted_graveyard_spell",
        "owner_relation": "you",
        "player": "$controller"
});
        let s40 = parse_targeted_first_paid_graveyard_cast_v1_spec(6, &n40).expect("targeted_first_paid_graveyard_cast_v1");
        assert_eq!(s40.op, "cast_targeted_graveyard_spell");
    }

    #[test]
    fn parses_group_41_to_45() {
        let n41 = json!({
        "actor": "$controller",
        "count": 2,
        "hidden": true,
        "op": "choose_cards_apnap",
        "players": [
                "$target.0"
        ],
        "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": [
                        "hand"
                ]
        },
        "prompt": "Choose the required card(s) to discard.",
        "target": "$target.0",
        "then": "discard",
        "zone": "hand"
});
        let s41 = parse_targeted_fixed_discard_resolving_copy_v1_spec(6, &n41).expect("targeted_fixed_discard_resolving_copy_v1");
        assert_eq!(s41.op, "choose_cards_apnap");
        let n42 = json!({
        "additional_land_plays": 3,
        "op": "grant_cast_permission",
        "player": "$controller",
        "schema_version": 1
});
        let s42 = parse_temporary_additional_land_play_v1_spec(6, &n42).expect("temporary_additional_land_play_v1");
        assert_eq!(s42.op, "grant_cast_permission");
        let n43 = json!({
        "airbend_other_creatures": 1,
        "op": "exile_all"
});
        let s43 = parse_terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1_spec(6, &n43).expect("terminal_spell_self_exile_v1_airbend_except_optional_creature_next_turn_cast_rule_v1");
        assert_eq!(s43.op, "exile_all");
        let n44 = json!({
        "op": "variable_kicker_entry_counters",
        "variable_kicker_effect": {
                "counter_name": "+1/+1",
                "kind": "counter"
        },
        "variable_kicker_effects_version": 1
});
        let s44 = parse_variable_kicker_entry_counters_spec(6, &n44).expect("variable_kicker_entry_counters");
        assert_eq!(s44.op, "variable_kicker_entry_counters");
        let n45 = json!({
        "op": "verse_counter_sacrifice_resolve",
        "verse_counter_sacrifice_spec": {
                "counter_kind": "verse",
                "mana_cost": "{B}",
                "mode": "look_hand_discard_up_to",
                "requires_sacrifice": true
        },
        "verse_counter_sacrifice_version": 1
});
        let s45 = parse_verse_counter_sac_look_hand_discard_up_to_v1_spec(6, &n45).expect("verse_counter_sac_look_hand_discard_up_to_v1");
        assert_eq!(s45.op, "verse_counter_sacrifice_resolve");
    }
}
